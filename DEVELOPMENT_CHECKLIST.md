# Development checklist

## Repository audit

- [x] Inspect existing EHR app, pipeline, PHI detector, synthetic generator, DP module, CKKS module, researcher CLI, compatibility scripts, README, requirements/artifact inventory.
- [x] Keep the EHR project in `EHR_MODULE/utils/`; leave the separate `APPFL/` checkout untouched.
- [x] Add structured pipeline and CSV input validation.
- [x] Remove shell execution and output parsing from the Streamlit workflow.
- [x] Remove hard-coded demo credentials and avoid PHI values in reports/errors.
- [x] Record existing tracked `.full` secret-context exposure in README.

## Functional work

- [x] Pattern and column-name PHI detection, value-free summaries, text redaction, column removal, stable run pseudonyms.
- [x] Optional date shifting and age bands.
- [x] Reproducible marginal synthetic data, generated IDs, missingness and constant-column handling.
- [x] Bounded-mean Laplace mechanism with an epsilon ledger and public-bound requirement.
- [x] TenSEAL CKKS public/secret context split, ciphertext mean, researcher decryption checks.
- [x] Redesigned 11-page Streamlit navigation with active-state buttons, dashboard feature cards, workflow status, and explicit next-step actions.
- [x] Added button-triggered dataset validation and PHI scans; replaced checkbox-style anonymization toggles with select controls.
- [x] Split CKKS context generation, encryption, encrypted aggregation, and password-gated aggregate decryption into separate actions.
- [x] Synthetic marginal comparison table/chart and plaintext synthetic researcher summaries, labeled separately from HE.
- [x] Persistent SQLite DP release accounting retained across reloads, uploads, pipeline reruns, and server restarts; configured total can only stay the same or decrease.
- [x] Dependency manifest, Windows instructions, security notes.

## Verification

- [x] Run `python -m unittest discover -s EHR_MODULE/utils/tests -v` using synthetic fixtures and TenSEAL 0.3.16: 15 passed, 0 failed, 0 skipped (rerun 2026-12-19).
- [x] Existing pipeline end-to-end unit path and PHI categories tested using synthetic fixtures.
- [x] Persistent DP budget reopen, composition, exhaustion, and no-increase behavior tested using a temporary synthetic ledger.
- [x] Parse all 10 EHR Python source/test files with `ast.parse` after latest UI edits; `git diff --check` is clean.
- [x] Import all 8 backend/CLI modules without Streamlit.
- [x] Create cleanup inventory; preserve uncertain user/generated artifacts and sample dataset.
- [x] Remove five tracked generated `.pyc` cache files from disk and Git index.
- [ ] Remove local `.venv`; Windows denied deletion of locked `.pyd` files, so cleanup stopped and the runtime folder was retained.
- [x] Install project requirements in a disposable Python 3.12 environment and run the Streamlit dashboard locally.
- [x] Run TenSEAL context separation, numeric encryption, ciphertext mean, decryption tolerance, invalid key/context, and invalid input checks.
- [x] Browser-test all 11 page sections, the sample-data workflow through CKKS aggregation, wrong/correct researcher password gates, authorized decryption, reports and settings; after Streamlit restart the dashboard loaded again and a fresh process reopened the active key. The DP ledger was exhausted, so this pass verified the release block rather than making another release. The existing fictional dataset was already loaded; no new file-picker selection was made.
- [x] Stage removal of the 14 legacy `.full` paths from the Git index. The paths are absent from the working tree; historical Git blobs remain. No `.full` files were deleted during this final verification pass.
- [ ] Rotate the legacy keys and purge them from reachable Git history before publishing. No history rewrite or push was performed.
