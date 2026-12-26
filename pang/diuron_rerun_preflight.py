"""Stage 11B: resolve original Galaxy inputs required for topology-faithful rerun."""
import json
from pathlib import Path
from pang.diuron_trajectory import BASE,HID,key,get_json
from pang.diuron_adsorption import RUNS

OUT=Path("results/diuron_rerun_preflight")
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    contents=get_json(BASE+"/api/histories/"+HID+"/contents",key)
    datasets=[d for d in contents if not d.get("deleted") and not d.get("purged") and d.get("history_content_type","dataset")=="dataset"]
    byhid={d["hid"]:d for d in datasets}
    byid={d["id"]:d for d in datasets}
    inventory=[{k:d.get(k) for k in ("hid","id","name","extension","state")} for d in datasets]
    (OUT/"history_inventory.json").write_text(json.dumps(inventory,indent=2))
    jobs=get_json(BASE+"/api/jobs?history_id="+HID,key)
    rows=[]
    def resolve(v):
        if isinstance(v,dict):
            return {k:resolve(x) for k,x in v.items() if not any(t in k.lower() for t in ("key","token","password","secret"))}
        if isinstance(v,list): return [resolve(x) for x in v]
        if isinstance(v,str) and v in byid:
            d=byid[v]
            return {k:d.get(k) for k in ("hid","id","name","extension","state")}
        return v
    for label,xhid,thid in RUNS:
        row={"model":label,"xtc_hid":xhid,"tpr_hid":thid,"status":"REVIEW"}
        try:
            t=byhid[thid]
            detail=get_json(BASE+"/api/histories/"+HID+"/contents/"+t["id"],key)
            jobid=detail.get("creating_job") or detail.get("job_id")
            if not isinstance(jobid,str):
                for job in jobs:
                    outputs=job.get("outputs",{})
                    if t["id"] in json.dumps(outputs):
                        jobid=job["id"];break
            if not isinstance(jobid,str):
                row["dataset_detail_keys"]=list(detail)
                raise ValueError("Creating job not resolved")
            job=get_json(BASE+"/api/jobs/"+jobid+"?full=true",key)
            row["job_id"]=jobid
            row["tool_id"]=job.get("tool_id")
            row["inputs"]=resolve(job.get("inputs",{}))
            row["outputs"]=resolve(job.get("outputs",{}))
            row["params"]=resolve(job.get("params",{}))
            row["status"]="INPUTS_IDENTIFIED" if row["inputs"] else "REVIEW"
        except Exception as exc:
            row["error"]=str(exc) if isinstance(exc,ValueError) else type(exc).__name__
        rows.append(row)
        print(json.dumps({k:v for k,v in row.items() if k not in ("params","outputs")}),flush=True)
    (OUT/"production_inputs.json").write_text(json.dumps(rows,indent=2))
    print("RELEVANT_TOPOLOGY_DATASETS")
    for d in inventory:
        if d["extension"] in ("top","itp","gro","mdp","ndx","zip","tar","tgz","gz","pdb") or any(x in d["name"].lower() for x in ("topology","forcefield","force field")):
            print(json.dumps(d),flush=True)
    print("INPUTS_IDENTIFIED",sum(r["status"]=="INPUTS_IDENTIFIED" for r in rows),"/",len(rows))
    return int(any(r["status"]!="INPUTS_IDENTIFIED" for r in rows))
if __name__=="__main__": raise SystemExit(main())
