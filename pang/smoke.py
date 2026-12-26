"""Submit a tiny synthetic Galaxy job and verify exact output."""
import json
import os
import sys
from pathlib import Path
from bioblend.galaxy import GalaxyInstance
from pang.connectivity import SERVERS

INPUT = "alpha\nbeta\ngamma\n"
EXPECTED = "alpha\nbeta\n"

def main():
    profile = sys.argv[1] if len(sys.argv) > 1 else "GU"
    if profile not in SERVERS:
        raise SystemExit("Invalid profile")
    out = Path("results/smoke")
    out.mkdir(parents=True, exist_ok=True)
    report = {"profile": profile, "server": SERVERS[profile], "status": "FAIL",
              "tool_id": "Show beginning1", "expected_lines": 2, "stage": "authentication"}
    def save():
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    try:
        key = os.environ.get(profile + "_API_KEY")
        if not key:
            raise ValueError("Missing credential")
        gi = GalaxyInstance(url=SERVERS[profile], key=key)
        report["stage"] = "history_creation"
        label = f"panG_STAGE06_SMOKE_{profile}_{os.environ.get('GITHUB_RUN_ID', 'local')}"
        history = gi.histories.create_history(name=label)
        hid = history["id"]
        report.update(history_id=hid, history_name=label, stage="upload")
        save()
        (out / "input.txt").write_text(INPUT)
        uploaded = gi.tools.paste_content(INPUT, hid, file_type="txt")
        ds = uploaded["outputs"][0]["id"]
        report["input_dataset_id"] = ds
        report["upload_job_ids"] = [j["id"] for j in uploaded.get("jobs", [])]
        save()
        gi.datasets.wait_for_dataset(ds, maxwait=240, interval=5)
        report["stage"] = "submit_tool"
        save()
        result = gi.tools.run_tool(history_id=hid, tool_id="Show beginning1",
                  tool_inputs={"input": {"src": "hda", "id": ds}, "lineNum": 2, "header": False})
        job_ids = [j["id"] for j in result.get("jobs", [])]
        output_id = result["outputs"][0]["id"]
        report.update(stage="wait_for_result", job_ids=job_ids, output_dataset_id=output_id)
        save()
        print("Submitted Galaxy job:", ", ".join(job_ids), flush=True)
        state = gi.datasets.wait_for_dataset(output_id, maxwait=420, interval=5)
        report["output_state"] = state["state"]
        report["job_states"] = [gi.jobs.show_job(j).get("state") for j in job_ids]
        report["stage"] = "download_and_validate"
        save()
        raw = gi.datasets.download_dataset(output_id, maxwait=60)
        (out / "output.txt").write_bytes(raw)
        actual = raw.decode("utf-8").replace("\r\n", "\n")
        report["observed_lines"] = len(actual.splitlines())
        report["exact_output_match"] = actual == EXPECTED
        if not job_ids or any(s != "ok" for s in report["job_states"]) or state["state"] != "ok" or actual != EXPECTED:
            raise ValueError("Output or job state validation failed")
        report.update(status="PASS", stage="complete")
    except Exception as exc:
        report["error_type"] = type(exc).__name__
        # Do not print raw API errors, which might contain credential-bearing URLs.
    finally:
        save()
        print(json.dumps(report, indent=2))
    return int(report["status"] != "PASS")

if __name__ == "__main__":
    raise SystemExit(main())
