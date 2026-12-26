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

This release tests connectivity only; resource allocation and job submission are future stages.
