"""Stage 11C: CPU short-range interaction energy rerun."""
import csv, json, re, statistics, subprocess, tempfile, hashlib
from pathlib import Path
from pang.diuron_trajectory import BASE,HID,key,get_json,download,xvg_data
from pang.diuron_adsorption import RUNS,groups
OUT=Path("results/diuron_stage11d").resolve()
def gmx(args,log,stdin=None):
    p=subprocess.run(["gmx",*map(str,args)],input=stdin,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=7200)
    log.write_text(p.stdout)
    if p.returncode:
        print(p.stdout,flush=True)
        raise ValueError("Failed: "+args[0])
    return p.stdout
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    by={d["hid"]:d for d in get_json(BASE+"/api/histories/"+HID+"/contents",key) if not d.get("deleted") and not d.get("purged")}
    rows=[]
    for i,(label,xhid,thid) in enumerate(RUNS):
        dest=OUT/label;dest.mkdir(exist_ok=True)
        row={"model":label,"status":"FAIL"}
        try:
            with tempfile.TemporaryDirectory() as tmp:
                w=Path(tmp)
                files={}
                for typ,hid in dict(xtc=xhid,tpr=thid,top=195+i,mdp=315+7*i,gro=316+7*i).items():
                    meta=by[hid]
                    if meta["state"]!="ok" or meta["extension"]!=typ: raise ValueError("Invalid "+typ)
                    p=w/("input."+typ);download(meta,p);files[typ]=p
                    with p.open("rb") as f: row[typ+"_sha256"]=hashlib.file_digest(f,"sha256").hexdigest()
                    row[typ+"_hid"]=hid
                if by[xhid]["name"].split(" on dataset",1)[-1]!=by[thid]["name"].split(" on dataset",1)[-1]: raise ValueError("Trajectory provenance mismatch")
                ndx=w/"groups.ndx"
                for field in ("resname",):
                    try:
                        gmx(["select","-s",files["tpr"],"-select",f'"CAR" {field} CAR; "LIG" {field} LIG; "REST" not ({field} CAR or {field} LIG)',"-on",ndx],dest/("select_"+field+".log"))
                        gr=groups(ndx)
                        if all(gr.get(k) for k in ("CAR","LIG","REST")): break
                    except ValueError: continue
                else: raise ValueError("Cannot resolve energy groups")
                atoms=gr["CAR"]+gr["LIG"]+gr["REST"]
                n=int(files["gro"].read_text().splitlines()[1])
                if sorted(atoms)!=list(range(1,n+1)): raise ValueError("Index coverage mismatch")
                # Recover original atom names and order from TPR for comparison.
                original=w/"original.gro"
                gmx(["editconf","-f",files["tpr"],"-o",original],dest/"original_gro.log")
                def signature(p):
                    lines=p.read_text().splitlines()
                    return [s[:15] for s in lines[2:2+int(lines[1])]]
                if signature(original)!=signature(files["gro"]): raise ValueError("Original TPR/GRO atom order mismatch")
                mdp=files["mdp"].read_text()
                # Rerun evaluates stored coordinates; thermostat/barostat and COM removal are not needed.
                # Preserve force-field and nonbonded settings.
                
                updates={"energygrps":"CAR LIG REST","nstenergy":"1","nstcalcenergy":"1","gen-vel":"no","continuation":"yes","tcoupl":"no","pcoupl":"no","comm-mode":"none","tc-grps":"","tau-t":"","ref-t":"","comm-grps":"","annealing":"no","annealing-npoints":"","annealing-time":"","annealing-temp":""}
                # Preserve production settings; replace only rerun-specific keys.
                for k,v in updates.items():
                    pattern=r"(?im)^\s*"+k+r"\s*=.*$"
                    mdp=re.sub(pattern,k+" = "+v,mdp) if re.search(pattern,mdp) else mdp+"\n"+k+" = "+v
                m=w/"rerun.mdp";m.write_text(mdp+"\n")
                t=w/"rerun.tpr"
                gmx(["grompp","-f",m,"-c",files["gro"],"-p",files["top"],"-n",ndx,"-o",t,"-po",dest/"processed.mdp"],dest/"grompp.log")
                rebuilt=w/"rebuilt.gro"
                gmx(["editconf","-f",t,"-o",rebuilt],dest/"rebuilt_gro.log")
                if signature(rebuilt)!=signature(original): raise ValueError("Rebuilt TPR atom order mismatch")
                # Compare original and rebuilt molecular topology and nonbonded input settings.
                dumps=[]
                for tag,fp in (("original",files["tpr"]),("rebuilt",t)):
                    raw=gmx(["dump","-s",fp],dest/(tag+"_dump.log"))
                    dumps.append(raw)
                def topology(raw):
                    start=re.search(r"(?m)^\s*topology:\s*$",raw)
                    end=re.search(r"(?m)^\s*x\s*\(",raw[start.end():]) if start else None
                    if not start or not end: raise ValueError("Cannot isolate topology dump")
                    return raw[start.end():start.end()+end.start()]
                def settings(raw):
                    keys=("cutoff-scheme","coulombtype","coulomb-modifier","rcoulomb","vdwtype","vdw-modifier","rvdw","rvdw-switch","rcoulomb-switch","epsilon-r","epsilon-rf","fourierspacing","pme-order","ewald-rtol","ewald-rtol-lj","DispCorr","rlist")
                    return {k:m.group(1).strip() for k in keys if (m:=re.search(r"(?im)^\s*"+re.escape(k)+r"\s*=\s*(.+)$",raw))}
                a,b=map(settings,dumps)
                row["nonbonded_settings_match"]=bool(a) and a==b
                row["nonbonded_original"]=a;row["nonbonded_rebuilt"]=b
                try: row["topology_dump_exact_match"]=topology(dumps[0])==topology(dumps[1])
                except ValueError: row["topology_dump_exact_match"]=None
                gmx(["check","-f",files["xtc"]],dest/"trajectory_check.log")
                gmx(["mdrun","-s",t,"-rerun",files["xtc"],"-deffnm",w/"rerun","-ntmpi","1","-ntomp","2","-nb","cpu","-pme","cpu"],dest/"rerun.log")
                xvg=dest/"pair.xvg"
                gmx(["energy","-f",w/"rerun.edr","-o",xvg],dest/"energy.log","Coul-SR:CAR-LIG\nLJ-SR:CAR-LIG\n0\n")
                data=xvg_data(xvg)
                legends=re.findall(r'(?m)^\s*@\s+s(\d+)\s+legend\s+"([^"]+)"',xvg.read_text())
                if len(data)<2 or any(len(d)!=3 for d in data) or len(legends)!=2: raise ValueError("Invalid energy series")
                for j,name in legends:
                    vals=[d[int(j)+1] for d in data]
                    if name not in ("Coul-SR:CAR-LIG","LJ-SR:CAR-LIG"): raise ValueError("Unexpected energy term")
                    row[name+"_mean"]=statistics.fmean(vals);row[name+"_sd"]=statistics.stdev(vals)
                vals=[d[1]+d[2] for d in data]
                import math
                # Fixed contiguous blocks; report sensitivity to block length.
                blocks={}
                for size in (25,50,100,200):
                    means=[statistics.fmean(vals[j:j+size]) for j in range(0,len(vals)-size+1,size)]
                    blocks[str(size)]={"n_blocks":len(means),"block_mean":statistics.fmean(means),"sem":statistics.stdev(means)/math.sqrt(len(means))}
                row["block_statistics"]=blocks
                row["first_half_mean"]=statistics.fmean(vals[:len(vals)//2])
                row["second_half_mean"]=statistics.fmean(vals[len(vals)//2:])
                row["last_quarter_mean"]=statistics.fmean(vals[3*len(vals)//4:])
                row.update(frames=len(data),mean_pair_sr_kj_mol=statistics.fmean(vals),sd_pair_sr_kj_mol=statistics.stdev(vals),status="PASS")
        except Exception as e: row["error"]=str(e) if isinstance(e,ValueError) else type(e).__name__
        rows.append(row);print(json.dumps(row),flush=True)
    with (OUT/"summary.csv").open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)));writer.writeheader();writer.writerows(rows)
    (OUT/"summary.json").write_text(json.dumps(rows,indent=2))
    print("PAIR_ENERGY_RERUN",sum(r["status"]=="PASS" for r in rows),"/",len(rows))
    return int(any(r["status"]!="PASS" for r in rows))
if __name__=="__main__": raise SystemExit(main())
