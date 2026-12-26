"""Stage 11: audit and extract existing carbon–diuron interaction energy terms."""
import csv
import json
import re
import statistics
import tempfile
from pathlib import Path
from pang.diuron_trajectory import BASE,HID,key,get_json,download,run_gmx,xvg_data

RUNS=[("M01",319),("M02",326),("M03",333),("M04",340),("M05",347),("M06",354)]
OUT=Path("results/diuron_interaction_energy")

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    contents=get_json(BASE+"/api/histories/"+HID+"/contents",key)
    by_hid={x["hid"]:x for x in contents if not x.get("deleted") and not x.get("purged")}
    rows=[]
    for label,hid in RUNS:
        row={"model":label,"edr_hid":hid,"status":"FAIL"}
        dest=OUT/label
        dest.mkdir(exist_ok=True)
        try:
            meta=by_hid[hid]
            if meta.get("extension")!="edr" or meta.get("state")!="ok":
                raise ValueError("Invalid energy dataset")
            row["edr_id"]=meta["id"]
            with tempfile.TemporaryDirectory() as work:
                edr=Path(work)/"energy.edr"
                row["edr_bytes"]=download(meta,edr)
                rc,log=run_gmx(["energy","-f",str(edr),"-o",str(dest/"probe.xvg")],"0\n")
                (dest/"energy_menu.log").write_text(log)
                # Menu may return nonzero because no term was selected.
                if not re.search(r"\b\d+\s+Potential\b",log):
                    raise ValueError("Could not verify energy term menu")
                pairs={}
                for i,term in re.findall(r"(?<!\S)(\d+)\s+((?:Coul-SR|LJ-SR):(?:CAR-LIG|LIG-CAR))(?=\s|$)",log,re.I):
                    pairs[term.split(":")[0].lower()]=(i,term)
                row["energy_terms_found"]=[v[1] for v in pairs.values()]
                if not {"coul-sr","lj-sr"}<=set(pairs):
                    row["status"]="PAIR_TERMS_NOT_STORED"
                else:
                    ids=[pairs[k][0] for k in ("coul-sr","lj-sr")]
                    path=dest/"interaction_energy.xvg"
                    rc,log=run_gmx(["energy","-f",str(edr),"-o",str(path)],"\n".join(ids+["0"])+"\n")
                    (dest/"extraction.log").write_text(log)
                    if rc or not path.exists():
                        raise ValueError("Pair energy extraction failed")
                    data=xvg_data(path)
                    if not data or any(len(d)!=3 for d in data):
                        raise ValueError("Invalid pair energy series")
                    legends=dict((int(i),s) for i,s in re.findall(r'(?m)^\s*@\s+s(\d+)\s+legend\s+"([^"]+)"',path.read_text()))
                    if set(legends)!= {0,1}:
                        raise ValueError("Missing energy legends")
                    for j,name in legends.items():
                        series=[d[j+1] for d in data]
                        if name.lower().startswith("coul-sr:"):
                            row["mean_coul_sr_kj_mol"]=statistics.fmean(series)
                        elif name.lower().startswith("lj-sr:"):
                            row["mean_lj_sr_kj_mol"]=statistics.fmean(series)
                    if not {"mean_coul_sr_kj_mol","mean_lj_sr_kj_mol"}<=row.keys():
                        raise ValueError("Unexpected energy term labels")
                    row["mean_pair_sr_sum_kj_mol"]=row["mean_coul_sr_kj_mol"]+row["mean_lj_sr_kj_mol"]
                    row["frames"]=len(data)
                    row["status"]="PASS"
        except Exception as exc:
            row["error"]=str(exc) if isinstance(exc,ValueError) else type(exc).__name__
        rows.append(row)
        print(json.dumps(row),flush=True)
    (OUT/"summary.json").write_text(json.dumps(rows,indent=2)+"\n")
    with (OUT/"summary.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader();w.writerows(rows)
    (OUT/"README.txt").write_text("Only exact CAR-LIG or LIG-CAR short-range pair terms are extracted. Missing terms require a topology-compatible energy-group rerun; total system energy is not a substitute. Short-range pair energies exclude reciprocal PME contributions and are not adsorption free energies.\n")
    print("ENERGY_AUDIT",sum(r["status"]!="FAIL" for r in rows),"/",len(rows))
    print("PAIR_ENERGY_EXTRACTION",sum(r["status"]=="PASS" for r in rows),"/",len(rows))
    return int(any(r["status"]=="FAIL" for r in rows))

if __name__=="__main__":
    raise SystemExit(main())
