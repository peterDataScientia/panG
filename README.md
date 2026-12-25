# panG v0.0.1
GitHub Actions–Galaxy connectivity for Galaxy USA (https://usegalaxy.org) and Europe (https://usegalaxy.eu).

## Setup
Add repository Actions secrets GU_API_KEY and GE_API_KEY in Settings → Secrets and variables → Actions. Never commit API keys.
Run Actions → Galaxy connectivity → Run workflow and select GU, GE or both. Download the connectivity-report artifact. The check reads server version and authenticated histories without creating jobs or modifying data.

Local: Python 3.11+, set the corresponding environment variables and run `python -m pang.connectivity both`.

This release tests connectivity only; resource allocation and job submission are future stages.
