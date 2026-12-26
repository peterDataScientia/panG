"""Read-only production log audit of GU DIURON_ACTIVATED_CARBON_MD."""
import os, json, re, csv, urllib.request
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from pang.connectivity import SERVERS, get_json

BASE=SERVERS["GU"]
HID="bbd44e69cb8906b5496af3ce7f3c1c84"
RUNS=[("M01",315,321),("M02",322,328),("M03",329,335),("M04",336,342),("M05",343,349),("M06",350,356),
      ("TIP4PEW_R01",360,368),("TIP4PEW_R02",395,401),("TIP4PEW_R03",402,408),
      ("DW_R01",458,466),("DW_R02",459,472),("DW_R03",460,478")]
LIMIT=12*1024*1024
key=os.environ["GU_API_KEY"]
out=Path("results/diuron_audit")
out.mkdir(parents=True,exist_ok=True)
def download(dsid):
    req=urllib.request.Request(BASE+"/api/datasets/"+dsid+"/display",headers={"x-api-key":key})
    with urllib.request.urlopen(req,timeout=60) as response: raw=response.read(LIMIT+1)
    if len(raw)>LIMIT: raise ValueError("Log exceeds audit size limit")
    return raw.decode("utf-8",errors="replace")
def main():
    contents=get_json(BASE+"/api/histories/"+HID+"/contents",key)
    by_hid={x["hid"]:x for x in contents if not x.get("deleted") and not x.get("purged")}
    def audit(spec):
        label,mhid,lhid=spec
        row={"run":label,"mdp_hid":mhid,"log_hid":lhid,"status":"UNVERIFIED"}
        try:
            md=by_hid[mhid]; lg=by_hid[lhid]
            row.update(mdp_name=md["name"],log_name=lg["name"],log_dataset_id=lg["id"],log_state=lg.get("state"))
            mdp=download(md["id"]); log=download(lg["id"])
            config={}
            for line in mdp.splitlines():
                clean=line.split(";",1)[0].strip()
                if "=" in clean:
                    k,v=clean.split("=",1);config[k.strip().lower()]=v.strip()
            row["integrator"]=config.get("integrator")
            row["dt_ps"]=float(config["dt"])
            row["planned_nsteps"]=int(config["nsteps"])
            row["planned_duration_ns"]=row["dt_ps"]*row["planned_nsteps"]/1000
            row["init_step"]=int(config.get("init-step","0"))
            row["tinit_ps"]=float(config.get("tinit","0"))
            # A file can include the final step more than once; use the maximum reported step.
            pts=[(int(s),float(t)) for s,t in re.findall(r"(?m)^\s*Step\s+Time(?:\s+[^\n]*)?\n\s*(-?\d+)\s+([-+\d.eE]+)",log)]
            if pts:
                step,time=max(pts,key=lambda z:z[0])
                row.update(last_logged_step=step,last_logged_time_ps=time,actual_duration_ns=(step-row["init_step"])*row["dt_ps"]/1000)
                row["reached_planned_step"]=step>=row["init_step"]+row["planned_nsteps"]
            row["finished_mdrun"]=bool(re.search(r"Finished mdrun|Finished MD run",log,re.I))
            row["performance_line"]=next((x.strip()[:160] for x in reversed(log.splitlines()) if re.match(r"\s*Performance\s*:",x)),None)
            row["lincs_warnings"]=len(re.findall(r"LINCS WARNING",log,re.I))
            row["fatal_error_present"]=bool(re.search(r"Fatal error|Segmentation fault|NaN detected",log,re.I))
            row["status"]="PASS" if row.get("reached_planned_step") and row["finished_mdrun"] and not row["fatal_error_present"] and row["lincs_warnings"]==0 else "REVIEW"
            (out/(label+".mdp")).write_text(mdp)
            (out/(label+".log")).write_text(log)
        except Exception as exc: row["error_type"]=type(exc).__name__
        return row
    with ThreadPoolExecutor(max_workers=3) as p: reports=list(p.map(audit,RUNS))
    jobs=get_json(BASE+"/api/jobs?history_id="+HID,key)
    errors=[]
    for job in jobs:
        if job.get("state")!="error": continue
        row={k:job.get(k) for k in ("id","tool_id","state","create_time","update_time")}
        try:
            detail=get_json(BASE+"/api/jobs/"+job["id"]+"?full=true",key)
            row["exit_code"]=detail.get("exit_code")
            row["diagnostic_lines"]=[]
            for k in ("stderr","tool_stderr","job_stderr"):
                s=detail.get(k)
                if not isinstance(s,str): continue
                lines=s.splitlines()
                for i,line in enumerate(lines):
                    if re.search(r"fatal error|error:|not found|invalid|inconsistent|cannot|failed|LINCS",line,re.I):
                        chunk=" ".join(lines[i:i+3])[:300]
                        chunk=re.sub(r"https?://\S+","[URL]",chunk)
                        if chunk not in row["diagnostic_lines"]: row["diagnostic_lines"].append(chunk)
                row["diagnostic_lines"]=row["diagnostic_lines"][:8]
        except Exception as exc: row["error_type"]=type(exc).__name__
        errors.append(row)
    summary={"history_id":HID,"production_runs":reports,"historical_failed_jobs":errors,
             "limitation":"Log/MDP audit only; not trajectory integrity, thermodynamic convergence or adsorption analysis."}
    (out/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    cols=["run","status","planned_duration_ns","actual_duration_ns","last_logged_step","finished_mdrun","lincs_warnings","fatal_error_present","performance_line"]
    with (out/"production_summary.csv").open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=cols,extrasaction="ignore");writer.writeheader();writer.writerows(reports)
    print(json.dumps(summary,indent=2))
if __name__=="__main__": main()
