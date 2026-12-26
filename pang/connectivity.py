import json
import os
import sys
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

SERVERS = {"GU": "https://usegalaxy.org", "GE": "https://usegalaxy.eu", "GE2": "https://usegalaxy.eu"}

def get_json(url, key=None):
    headers = {"Accept": "application/json"}
    if key:
        headers["x-api-key"] = key
    with urlopen(Request(url, headers=headers), timeout=30) as response:
        return json.load(response)

def check(name):
    url = SERVERS[name]
    result = {"server": name, "url": url, "status": "FAIL"}
    key = os.environ.get(name + "_API_KEY")
    if not key:
        result["reason"] = "Missing API key"
        return result
    try:
        version = get_json(url + "/api/version")
        user = get_json(url + "/api/users/current", key)
        if not isinstance(user, dict) or not user.get("id") or user.get("is_anonymous"):
            raise ValueError("Authentication not confirmed")
        histories = get_json(url + "/api/histories", key)
        if not isinstance(histories, list):
            raise ValueError("Unexpected histories response")
        result.update(status="PASS", version=version.get("version_major", "unknown"), authenticated=True, history_count=len(histories))
    except HTTPError as exc:
        result["reason"] = f"HTTP {exc.code}"
    except (URLError, TimeoutError, ValueError, OSError) as exc:
        result["reason"] = type(exc).__name__
    return result

def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "both"
    if target not in (*SERVERS, "both", "all"):
        raise SystemExit("Choose GU, GE, GE2, both or all")
    targets = list(SERVERS) if target == "all" else (["GU", "GE"] if target == "both" else [target])
    results = [check(name) for name in targets]
    report = json.dumps(results, indent=2)
    Path("results").mkdir(exist_ok=True)
    Path("results/connectivity.json").write_text(report + "\n")
    print(report)
    return int(any(r["status"] != "PASS" for r in results))

if __name__ == "__main__":
    sys.exit(main())
