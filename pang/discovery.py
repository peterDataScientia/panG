"""Read-only Galaxy resource inventory. Does not allocate compute."""
import json
import os
import re
from pathlib import Path
from urllib.parse import quote
from urllib.error import HTTPError
from concurrent.futures import ThreadPoolExecutor
from pang.connectivity import SERVERS, get_json

GROUPS = {
    "jupyter": r"jupyter|jupytool",
    "docking": r"autodock|\bvina\b|smina|gnina|docking",
    "molecular_dynamics": r"gromacs|openmm|ambertools|molecular dynamics|\bn amd\b|\bnamd\b|lammps",
    "cheminformatics": r"rdkit|openbabel|open babel|chemoinformatics|cheminformatics",
    "machine_learning": r"scikit.learn|xgboost|machine learning|tensorflow|pytorch",
    "single_cell": r"scanpy|seurat|single.cell|anndata"
}
QUOTA_FIELDS = ("quota_source_label", "total_disk_usage", "quota_percent", "quota", "quota_bytes")

def collect(profile):
    url = SERVERS[profile]
    key = os.environ.get(profile + "_API_KEY")
    report = {"profile": profile, "url": url, "status": "FAIL", "errors": {},
              "compute_allocation": {"cpu": "NOT_TESTED", "ram": "NOT_TESTED", "gpu": "NOT_TESTED"}}
    def query(label, route, kind):
        try:
            obj = get_json(url + route, key)
            if not isinstance(obj, kind):
                raise ValueError("Unexpected response")
            return obj
        except HTTPError as exc:
            report["errors"][label] = f"HTTP {exc.code}"
        except Exception as exc:
            report["errors"][label] = type(exc).__name__
        return None
    if not key:
        report["errors"]["authentication"] = "Missing credential"
        return report
    user = query("authentication", "/api/users/current", dict)
    if not user or not user.get("id") or user.get("is_anonymous"):
        report["errors"]["authentication"] = "Not confirmed"
        return report
    report["authenticated"] = True
    version = query("version", "/api/version", dict)
    if version is not None:
        report["version"] = version.get("version_major")
    quotas = query("quota", "/api/users/" + quote(str(user["id"]), safe="") + "/usage", list)
    if quotas is not None:
        report["quota"] = [{k: q.get(k) for k in QUOTA_FIELDS} for q in quotas if isinstance(q, dict)]
    workflows = query("workflows", "/api/workflows", list)
    if workflows is not None:
        report["workflow_count"] = len(workflows)
    tools = query("tools", "/api/tools?in_panel=false", list)
    if tools is not None:
        inventory = [{"id": t["id"], "name": t.get("name", ""), "version": t.get("version", "")}
                     for t in tools if isinstance(t, dict) and isinstance(t.get("id"), str)]
        report["tool_count"] = len(inventory)
        report["matches"] = {group: [t for t in inventory if re.search(pattern, " ".join(str(t.get(k, "")) for k in ("id", "name")), re.I)]
                             for group, pattern in GROUPS.items()}
        report["inventory"] = inventory
        if not inventory:
            report["errors"]["tools"] = "Empty tool inventory"
    report["status"] = "PARTIAL" if report["errors"] else "PASS"
    return report

def main():
    with ThreadPoolExecutor(max_workers=3) as pool:
        reports = list(pool.map(collect, SERVERS))
    out = Path("results/discovery")
    out.mkdir(parents=True, exist_ok=True)
    summary = []
    for r in reports:
        (out / (r["profile"] + ".json")).write_text(json.dumps(r, indent=2) + "\n")
        s = {k: v for k, v in r.items() if k not in ("inventory", "matches")}
        s["category_counts"] = {k: len(v) for k, v in r.get("matches", {}).items()}
        s["category_examples"] = {k: sorted(set(str(t["name"]) for t in v))[:10] for k, v in r.get("matches", {}).items()}
        summary.append(s)
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return int(any(r["status"] != "PASS" for r in reports))

if __name__ == "__main__":
    raise SystemExit(main())
