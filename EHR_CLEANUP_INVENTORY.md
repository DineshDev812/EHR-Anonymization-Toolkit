# EHR project cleanup inventory

Scope: `EHR_MODULE/utils/` only. The separate `APPFL/` tree was not inspected for cleanup or changed.

## Current workflow files retained

- `ehr_app.py`, `privacy_pipeline.py`, `phi_detector.py`, `synthetic_generator.py`, `adaptive_dp.py`, `homomorphic_encryption.py`, and `researcher_tool.py` are imported or are the active app/pipeline modules.
- `ehr_anonymizer_toolkit.py` is a compatibility CLI entry point importing `privacy_pipeline.main`; retained.
- `fix_encryptor.py` is a compatibility/repair script. No clear evidence established that it is safe to remove, so retained.
- `tests/test_pipeline.py` contains synthetic-fixture coverage; retained.
- `ckks_key_store.py` manages versioned CKKS contexts outside the repository; key ACLs are checked with `icacls` and PowerShell `Get-Acl`.
- `requirements.txt`, root `README.md`, and `DEVELOPMENT_CHECKLIST.md` are active project docs/config; retained.
- `sample_patient_data.csv` is a sample data file; retained because the user said not to remove sample datasets without confirmation.

## Local artifacts retained pending provenance review

- Fourteen dated `he_encrypted_*` folders and `he_encrypted_data/` contain encrypted record artifacts. Their ownership/use is uncertain; not deleted.
- Dated `synthetic_*.csv` and metadata files, `analysis_*.txt`, and `phi_report_*.txt` appear generated, but their provenance and value are unknown; not deleted.
- Dated `.public` contexts are not secret-key files, but could be coupled to retained encrypted data; not deleted.
- The 14 `.full` context paths are absent from the current working tree and their Git index deletions are staged. TenSEAL 0.3.16 returned `RuntimeError: incompatible version` when parsing the historical contexts; no contents were printed and their secret-key presence could not be independently parsed. Their Git blobs remain in history.
- The active CKKS key store is `%LOCALAPPDATA%\EHR-Anonymization-Toolkit\keys`, outside OneDrive and the repository. `icacls` and PowerShell `Get-Acl` verified the parent/store and active key paths grant Full Control only to `DINESHKUMAR\DINESH`, SYSTEM, and Administrators. Public and secret contexts are separate: the app/researcher flow uses the public context for encryption and aggregation; the local backend loads the secret context only after the app's password gate. Startup does not generate keys.
- Rotation creates a unique version without overwriting existing versions, validates encryption/aggregation/decryption, and activates only when explicitly requested. `--activate-existing KEY_ID` recovers a retained version. Failed rotation cleans only its incomplete newly created version and leaves the active pointer/prior versions unchanged.
- The old verification-only rotation `.private/rotations/20261218T091732Z/` remains in OneDrive with inherited broad ACLs; it is not the active key. Its five files have a SHA-256-matching backup at `%LOCALAPPDATA%\EHR-Anonymization-Toolkit\keys\legacy-incompatible-20261218T091732Z`. ACLs on all seven backup paths were verified. The OneDrive source was not deleted or moved. After explicit authorization, stop the app, recheck hashes and ACLs, then remove or move the OneDrive source so OneDrive can propagate the removal; retain the protected backup. Do not use “Free up space” as a substitute, because the cloud copy remains.

## Cache/runtime directories

- Five tracked `.pyc` files under `__pycache__/` were removed from disk and the Git index as generated cache artifacts.
- The pre-existing `EHR_MODULE/utils/.venv/` and root `.venv-verification/` remain. Both are ignored by Git.

## History cleanup still required

- Commit `8050d5c` added the fourteen `.full` blobs; fetched `origin/master` descends from it. Treat those keys as exposed. Index removal does not purge reachable history; history cleanup requires separate approval and coordination.
- The fetched remote README commit contains an obsolete hard-coded demo login. Current application code does not accept that login; it remains in history. The reconciled README keeps the remote project's purpose, layout, dependency/APPFL notes, quick-start, adaptive-DP, and license guidance while replacing obsolete secret-context and hard-coded-login instructions with current behavior.
- Removing paths from the index does not remove historical blobs. Any repository history rewrite, remote force update, or coordination with clones/forks requires separate approval. No history rewrite, commit, merge, push, or change to `APPFL/` was performed.

No ambiguous user files were deleted. No history rewrite, commit, push, or change to `APPFL/` was performed.
