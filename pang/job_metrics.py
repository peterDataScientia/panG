"""Collect only safe per-job metrics exposed to the authorized account."""
import json
import os
import re
import sys
from pathlib import Path
from bioblend.galaxy import GalaxyInstance
from pang.connectivity import SERVERS

SAFE = re.compile(r"^(runtime_seconds|runtime|walltime|wall_time|cpu_time|cpu_seconds|slots|galaxy_slots|galaxy_memory_mb|memory_mb|memory_limit|memory_usage|max_rss|maxrss|peak_memory|memory\.max_usage_in_bytes|memory\.usage_in_bytes|cpuacct\.usage|cpuacct\.usage_percpu|cpu\.usage|cpu\.usage_usec|memory\.peak)$", re.I)
def main():
    profile = sys.argv[1]
    out = Path("results/smoke")
    out.mkdir(parents=True, exist_ok=True)
    if len(sys.argv) > 2:
        ids = [sys.argv[2]]
    else:
        ids = json.loads((out / "report.json").read_text()).get("job_ids", [])
    gi = GalaxyInstance(url=SERVERS[profile], key=os.environ[profile + "_API_KEY"])
    report = {"profile": profile, "jobs": [], "gpu_allocation": "NOT_TESTED",
              "interpretation": "Job-specific metrics only; not a benchmark or general allocation guarantee."}
    for jid in ids:
        entry = {"job_id": jid}
        try:
            job = gi.jobs.show_job(jid)
            entry.update({k: job[k] for k in ("state", "exit_code", "create_time", "update_time") if k in job})
            metrics = gi.jobs.get_metrics(jid)
            entry["returned_metric_count"] = len(metrics)
            entry["metrics"] = []
            for metric in metrics:
                name = str(metric.get("name", ""))
                value = metric.get("raw_value", metric.get("value"))
                if SAFE.fullmatch(name) and (isinstance(value, (int, float)) or isinstance(value, str) and re.fullmatch(r"[\d., +\-:a-zA-Z%]+", value) and len(value)<80):
                    entry["metrics"].append({"name": name, "value": value, "plugin": metric.get("plugin")})
            entry["metric_status"] = "AVAILABLE" if entry["metrics"] else "NO_SUPPORTED_METRICS"
        except Exception as exc:
            entry["metric_status"] = "UNAVAILABLE"
            entry["error_type"] = type(exc).__name__
        report["jobs"].append(entry)
    (out / "metrics.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps(report, indent=2))
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
