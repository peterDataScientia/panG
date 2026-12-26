"""Stage 09: descriptive diuron–carbon contacts from existing GU trajectories."""
import csv
import hashlib
import json
import math
import os
import re
import statistics
import subprocess
import tempfile
from pathlib import Path
from pang.diuron_trajectory import BASE, HID, download, key, xvg_data, get_json

RUNS = [("M01",317,320),("M02",324,327),("M03",331,334),
        ("M04",338,341),("M05",345,348),("M06",352,355)]
OUT = Path("results/diuron_adsorption")
CUTOFFS = (0.35, 0.40, 0.45, 0.50)

def gmx(args, logfile, stdin=None):
    p = subprocess.run(["gmx", *args], input=stdin, text=True,
                       capture_output=True, timeout=600)
    logfile.write_text(p.stdout + "\n" + p.stderr)
    if p.returncode:
        raise ValueError("GROMACS command failed: " + args[0])

def groups(path):
    result = {}
    for line in path.read_text().splitlines():
        m = re.fullmatch(r"\s*\[\s*(.*?)\s*\]\s*", line)
        if m:
            name = m.group(1)
            result[name] = []
        elif line.strip():
            result[name].extend(map(int, line.split()))
    return result

def select(tpr, ndx, dest):
    for field in ("moltype", "resname"):
        try:
            if ndx.exists():
                ndx.unlink()
            selection = f'"CAR_heavy" {field} CAR and mass > 2; "LIG_heavy" {field} LIG and mass > 2'
            gmx(["select","-s",str(tpr),"-select",selection,"-on",str(ndx)],
                dest / f"select_{field}.log")
            g = groups(ndx)
            if set(g) != {"CAR_heavy","LIG_heavy"}:
                raise ValueError("Unexpected index groups")
            c,l = g["CAR_heavy"],g["LIG_heavy"]
            if not c or not l or set(c) & set(l):
                raise ValueError("Empty or overlapping index groups")
            if len(c)!=len(set(c)) or len(l)!=len(set(l)):
                raise ValueError("Duplicate atoms in index")
            return field, len(c), len(l)
        except (ValueError, OSError):
            continue
    raise ValueError("Could not identify distinct CAR and LIG heavy atoms")

def episodes(times, values, cutoff):
    starts = []
    spans = []
    start = None
    for i, v in enumerate(values):
        if v <= cutoff:
            if start is None:
                start = i
                starts.append(i)
        elif start is not None:
            spans.append(times[i-1]-times[start])
            start = None
    if start is not None:
        spans.append(times[-1]-times[start])
    return len(starts), max(spans, default=0)

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    contents = get_json(BASE+"/api/histories/"+HID+"/contents",key)
    by_hid = {x["hid"]:x for x in contents if not x.get("deleted") and not x.get("purged")}
    rows = []
    for label, xhid, thid in RUNS:
        row = {"model":label,"xtc_hid":xhid,"tpr_hid":thid,"status":"FAIL"}
        dest = OUT / label
        dest.mkdir(exist_ok=True)
        try:
            x,t = by_hid[xhid],by_hid[thid]
            if x.get("extension")!="xtc" or t.get("extension")!="tpr" or x.get("state")!="ok" or t.get("state")!="ok":
                raise ValueError("Unavailable or incorrect dataset")
            if x["name"].split(" on dataset",1)[-1] != t["name"].split(" on dataset",1)[-1]:
                raise ValueError("TPR/XTC output provenance mismatch")
            row.update(xtc_id=x["id"],tpr_id=t["id"],xtc_name=x["name"],tpr_name=t["name"])
            with tempfile.TemporaryDirectory() as work:
                xtc,tpr = Path(work)/"traj.xtc",Path(work)/"run.tpr"
                for meta,path,typ in ((x,xtc,"xtc"),(t,tpr,"tpr")):
                    row[typ+"_bytes"] = download(meta,path)
                    with path.open("rb") as f:
                        row[typ+"_sha256"] = hashlib.file_digest(f,"sha256").hexdigest()
                ndx = dest/"heavy_atoms.ndx"
                row["selection_field"],row["carbon_heavy_atoms"],row["diuron_heavy_atoms"] = select(tpr,ndx,dest)
                distance,contacts = dest/"min_distance.xvg",dest/"contacts_045.xvg"
                gmx(["mindist","-f",str(xtc),"-s",str(tpr),"-n",str(ndx),
                     "-od",str(distance),"-on",str(contacts),"-d","0.45",
                     "-ng","1","-pbc","-xvg","none"],dest/"mindist.log","0\n1\n")
                d,c = xvg_data(distance),xvg_data(contacts)
                if len(d)<2 or len(d)!=len(c) or any(len(a)!=2 for a in d+c):
                    raise ValueError("Invalid output dimensions")
                times = [a[0] for a in d]
                vals = [a[1] for a in d]
                counts = [a[1] for a in c]
                if any(not math.isfinite(v) for a in d+c for v in a):
                    raise ValueError("Nonfinite output")
                if any(v<0 for v in vals+counts):
                    raise ValueError("Negative distance/contact count")
                if any(abs(a[0]-b[0])>0.01 for a,b in zip(d,c)) or any(b<=a for a,b in zip(times,times[1:])):
                    raise ValueError("Time series mismatch")
                if abs(times[-1]-times[0]-10000)>20:
                    raise ValueError("Unexpected production duration")
                row.update(frames=len(d),first_time_ps=times[0],last_time_ps=times[-1],
                           min_distance_nm=min(vals),mean_min_distance_nm=statistics.fmean(vals),
                           median_min_distance_nm=statistics.median(vals),
                           mean_contact_pairs_045=statistics.fmean(counts),
                           median_contact_pairs_045=statistics.median(counts),
                           max_contact_pairs_045=max(counts))
                half=[v for t,v in zip(times,vals) if t >= (times[0]+times[-1])/2]
                for cutoff in CUTOFFS:
                    tag=str(round(cutoff*100))
                    row["occupancy_pct_"+tag]=100*sum(v<=cutoff for v in vals)/len(vals)
                    row["second_half_occupancy_pct_"+tag]=100*sum(v<=cutoff for v in half)/len(half)
                row["sampled_episodes_045"],row["longest_sampled_span_ps_045"]=episodes(times,vals,0.45)
                row["status"]="PASS"
        except Exception as exc:
            row["error"] = str(exc) if isinstance(exc,ValueError) else type(exc).__name__
        rows.append(row)
        print(json.dumps(row),flush=True)
    (OUT/"summary.json").write_text(json.dumps(rows,indent=2)+"\n")
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with (OUT/"summary.csv").open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    (OUT/"README.txt").write_text(
        "Six 10 ns production trajectories. Minimum CAR–LIG heavy-atom distance with PBC. "
        "Contact pairs at 0.45 nm; frame occupancy at 0.35, 0.40, 0.45 and 0.50 nm, "
        "including second-half sensitivity. Episode spans refer only to sampled frames, not kinetic residence times. "
        "Single trajectory per model; descriptive analysis, not adsorption free energy or capacity.\n")
    print("ADSORPTION_CONTACT_ANALYSIS",sum(r["status"]=="PASS" for r in rows),"/",len(rows))
    return int(any(r["status"]!="PASS" for r in rows))

if __name__=="__main__":
    raise SystemExit(main())
