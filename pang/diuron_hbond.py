"""Stage 10: carbon–diuron direct hydrogen bonds in existing GU trajectories."""
import csv
import hashlib
import json
import math
import statistics
import tempfile
from pathlib import Path
from pang.diuron_trajectory import BASE, HID, download, key, xvg_data, get_json
from pang.diuron_adsorption import RUNS, gmx, groups

OUT=Path("results/diuron_hbond")

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    contents=get_json(BASE+"/api/histories/"+HID+"/contents",key)
    by_hid={x["hid"]:x for x in contents if not x.get("deleted") and not x.get("purged")}
    rows=[]
    for label,xhid,thid in RUNS:
        row={"model":label,"xtc_hid":xhid,"tpr_hid":thid,"status":"FAIL"}
        dest=OUT/label
        dest.mkdir(exist_ok=True)
        try:
            x,t=by_hid[xhid],by_hid[thid]
            if x.get("extension")!="xtc" or t.get("extension")!="tpr" or x.get("state")!="ok" or t.get("state")!="ok":
                raise ValueError("Incorrect or unavailable input")
            if x["name"].split(" on dataset",1)[-1]!=t["name"].split(" on dataset",1)[-1]:
                raise ValueError("TPR/XTC provenance mismatch")
            row.update(xtc_id=x["id"],tpr_id=t["id"])
            with tempfile.TemporaryDirectory() as work:
                xtc,tpr=Path(work)/"traj.xtc",Path(work)/"topol.tpr"
                for meta,path,typ in ((x,xtc,"xtc"),(t,tpr,"tpr")):
                    row[typ+"_bytes"]=download(meta,path)
                    with path.open("rb") as f:
                        row[typ+"_sha256"]=hashlib.file_digest(f,"sha256").hexdigest()
                ndx=dest/"groups.ndx"
                gmx(["select","-s",str(tpr),"-select",'"CAR" resname CAR; "LIG" resname LIG',"-on",str(ndx)],dest/"selection.log")
                g=groups(ndx)
                if set(g)!={"CAR","LIG"} or not g["CAR"] or not g["LIG"] or set(g["CAR"])&set(g["LIG"]):
                    raise ValueError("Invalid carbon/diuron selections")
                row.update(carbon_atoms=len(g["CAR"]),diuron_atoms=len(g["LIG"]))
                num=dest/"hbnum.xvg"
                # Legacy engine uses atom names and bonded hydrogens; oxygen-only acceptors.
                try:
                    gmx(["hbond-legacy","-f",str(xtc),"-s",str(tpr),"-n",str(ndx),
                         "-r","0.35","-a","30","-da","-nonitacc",
                         "-num",str(num),"-hbn",str(dest/"hbond.ndx")],
                        dest/"hbond.log","0\n1\n")
                except ValueError:
                    print(label, (dest/"hbond.log").read_text()[-6000:],flush=True)
                    raise
                row["engine"]="hbond-legacy"
                data=xvg_data(num)
                if len(data)!=1001 or any(len(a) not in (2,3) for a in data):
                    raise ValueError("Unexpected hydrogen-bond series dimensions")
                times=[a[0] for a in data]
                vals=[a[1] for a in data]
                if any(not math.isfinite(v) or v<0 for a in data for v in a) or any(v!=int(v) for v in vals):
                    raise ValueError("Invalid hydrogen-bond counts")
                if abs(times[-1]-times[0]-10000)>20 or any(b<=a for a,b in zip(times,times[1:])):
                    raise ValueError("Incorrect trajectory times")
                half=[v for t,v in zip(times,vals) if t >= (times[0]+times[-1])/2]
                row.update(frames=len(vals),duration_ns=(times[-1]-times[0])/1000,
                           mean_hbonds=statistics.fmean(vals),max_hbonds=int(max(vals)),
                           median_hbonds=statistics.median(vals),
                           occupancy_pct=100*sum(v>0 for v in vals)/len(vals),
                           second_half_mean_hbonds=statistics.fmean(half),
                           second_half_occupancy_pct=100*sum(v>0 for v in half)/len(half),
                           frames_with_hbonds=sum(v>0 for v in vals),status="PASS")
            # Index retains donor/hydrogen/acceptor IDs for subsequent atom-specific audit.
        except Exception as exc:
            row["error"]=str(exc) if isinstance(exc,ValueError) else type(exc).__name__
        rows.append(row)
        print(json.dumps(row),flush=True)
    (OUT/"summary.json").write_text(json.dumps(rows,indent=2)+"\n")
    with (OUT/"summary.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader()
        w.writerows(rows)
    (OUT/"README.txt").write_text(
        "Direct carbon–diuron hydrogen bonds using GROMACS hbond-legacy; oxygen acceptors only (urea nitrogen excluded), "
        "N/O donors with topology-bonded hydrogens; donor–acceptor cutoff 0.35 nm, "
        "A-D-H angle <=30 degrees, periodic boundaries. "
        "Occupancy is fraction of sampled frames with at least one direct hydrogen bond. "
        "No water bridges or binding free energies inferred. Single trajectory per model.\n")
    print("HBOND_ANALYSIS",sum(r["status"]=="PASS" for r in rows),"/",len(rows))
    return int(any(r["status"]!="PASS" for r in rows))

if __name__=="__main__":
    raise SystemExit(main())
