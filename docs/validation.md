# Validation and packaging

## Reproduce locally

Start with a clean checkout and a fresh virtual environment. Use Python 3.14. From the root, with that environment activated, run

```sh
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pytest -q -rs
python -m scripts.check_release
```

The browser checks use installed Microsoft Edge on Windows. On Linux or macOS install Chromium first with `python -m playwright install chromium`. The [CI workflow](../.github/workflows/test.yml) includes Linux browser dependencies. It runs tests without deploying. No credentials or personal statements are needed.

Two optional PDF tests skip on a clean clone because their external fixtures are ignored. The generated PDF, encrypted PDF, invalid page, mapping and balance tests run without those files. Frozen ML score sets are excluded from routine reruns.

## Evidence and scope

- **Third-party synthetic PDF study.** The supplied [AyonPal parser examples](https://github.com/AyonPal/bank-statement-pdf-parser) paired statements with CSV answers. Independent extraction agreed with all three keys. The original importer rejected both development PDFs. After generic header detection, Astra matched 10/10 and Meridian matched 20/20. The frozen parser matched 24/24 Northstar rows in one held-out run. Date, description, amount, direction and balance had to match. Debit and credit differences were each zero on all three. The held-out pair is excluded from automated tests.
- **Synthetic browser checks.** Separate browser contexts exercise overlapping statements, a search for another session's marker, clear and reset, cash undo, malformed JSON, a rejected PDF, encrypted PDF import, restored subscription decisions, budgets and dismissed observations. The runner binds servers to loopback. It inspects captured output and server-side temporary and cache directories for known synthetic markers after each workflow and at shutdown. It does not persist the server logs.
- **Privacy boundaries.** The two shared Streamlit caches contain only the trained classifier and generated demo data. Tests check the model, another session, exported fields and temporary files for markers. These are targeted checks. They cannot prove secure erasure, catch every transient file or control a user's browser history and downloads. Never use a real statement for these tests.

## Repository and hosting checklist

The local pre-publication review found author and committer email metadata, a [licensed synthetic training CSV](../data/README.md), three fictional example CSVs and aggregate benchmark reports. The private sample directories, external benchmark files and session downloads are excluded. Review history again if commits change before publishing. Author metadata travels with Git history.

For an approved private Streamlit Community Cloud demo, the intended entry point is `cloud_demo.py` on `main` with root `requirements.txt`. Keep access private, leave local mode unset and supply no bank credentials, samples or secrets. The entry point forces the synthetic interface even if local mode is set. Statement and JSON upload widgets and personal cash entry are absent. Preview with `python -m scripts.check_release --demo-only`. After any approved deployment, verify access restrictions and both import screens again. This project has no automatic deployment step.
