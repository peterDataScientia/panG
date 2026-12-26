# panG v0.0.2
GitHub Actions–Galaxy connectivity with independently authenticated profiles.

| Profile | Server | Actions secret |
|---|---|---|
| GU | https://usegalaxy.org | GU_API_KEY |
| GE | https://usegalaxy.eu | GE_API_KEY |
| GE2 | https://usegalaxy.eu | GE2_API_KEY |

## Setup
Add the appropriate repository Actions secrets in Settings → Secrets and variables → Actions. Never commit API keys. Use only authorized accounts according to each server's usage policies; do not use multiple profiles to circumvent quotas or limits.

Run Actions → Galaxy connectivity → Run workflow. Select a single profile, `both` (GU and GE, retained for backwards compatibility), or `all` (GU, GE, GE2). Download the connectivity-report artifact. The check reads version and authenticated histories without creating jobs or modifying data.

Local: Python 3.11+, set the corresponding environment variables and run `python -m pang.connectivity all`.

## Stage 05 — Resource discovery
Run Actions → Galaxy resource discovery or push changes to its Python module/workflow. It produces a read-only JSON inventory per profile and a summary artifact. Tool keyword matches are candidates, not verified execution capability. CPU, RAM and GPU allocations require separate authorized tests. No jobs are submitted by discovery.

## Stage 06 — Remote job smoke test
The `Galaxy remote job smoke test` workflow uses BioBlend 1.10.0 to create a dedicated synthetic test history, upload three text lines, run the Galaxy `Select first` tool (`Show beginning1`), wait for the output, and download/validate the expected first two lines. An initial workflow-path push triggers GU; manual runs allow a single authorized profile. The test history is retained for audit. The `galaxy-smoke-report` artifact records input, output, job IDs and validation status. No GPU requests or automatic account switching are performed.
