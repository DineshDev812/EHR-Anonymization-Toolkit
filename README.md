# EHR Anonymization Toolkit

An educational, local prototype for screening EHR CSVs for likely identifiers, de-identifying selected fields, generating marginal synthetic records, releasing bounded differentially private means, and demonstrating CKKS homomorphic encryption.

> **Prototype only.** This software is not a medical system and is not HIPAA/GDPR compliant or production-ready. Use synthetic test data. Detection, de-identification, generated records, key handling, and authorization all have limitations described below.

## Architecture and workflow

`ehr_app.py` provides an 11-page Streamlit interface: Overview, Dataset Upload, Dataset Validation, PHI Detection, Data Anonymization, Synthetic Data, Differential Privacy, Homomorphic Encryption, Researcher Workspace, Reports and Exports, and Settings / About. It uses a responsive navy and teal theme. The UI and command-line entry point both call `privacy_pipeline.run_pipeline()`:

1. `read_csv_upload()` and `validate_dataframe()` enforce CSV, size, row, header, empty-data, missing-value, and duplicate-row checks.
2. `phi_detector.py` screens column names and cell patterns without returning matched values. Selected direct-identifier columns are removed, mixed/free-text values are scrubbed, and an optional patient ID is pseudonymized consistently for the run.
3. `synthetic_generator.py` samples numeric marginals and categorical distributions, preserves missingness, handles constant columns, skips identifier-like and near-unique text columns, and assigns new synthetic IDs.
4. `adaptive_dp.py` releases bounded numeric means using a Laplace mechanism and tracks sequential epsilon spending. Bounds must be fixed independently of the input data.
5. `homomorphic_encryption.py` encrypts selected numeric values with TenSEAL CKKS. The researcher tool can calculate means by ciphertext addition and scalar multiplication; final decryption is a separate authorized step.
6. The UI provides protected CSVs, validation/PHI/analysis reports, distribution comparison charts, public encryption context, and optional protected aggregate downloads. The DP ledger is stored in a local SQLite database under `.private/`, persists across reloads and server restarts, and is shared by this local installation. It stores only total and spent epsilon, not dataset contents or query values.

## Implemented status

| Feature | Status | Qualification |
| --- | --- | --- |
| CSV validation and PHI screening | Implemented; unit tested | Pattern-based; false positives and false negatives are expected. |
| PHI removal, text scrubbing, pseudonyms | Implemented; unit tested | De-identification is not guaranteed; column selection requires review. |
| Synthetic record generation | Implemented; unit tested | Marginal resampling is **not formally differentially private** and may reproduce observed categories. |
| Bounded mean Laplace mechanism | Implemented; unit tested | Formal guarantee applies only with public fixed bounds and the documented adjacency assumption. |
| CKKS encryption and homomorphic mean | Runtime tested with TenSEAL 0.3.16 | Public context has no secret key; ciphertext aggregation and secret-context decryption were verified within floating-point tolerance. |
| Streamlit dashboard | Browser tested across all 11 pages | Tested locally with Streamlit 1.68.0. Researcher decryption remains disabled unless `EHR_RESEARCHER_PASSWORD` is configured. |
| Authentication / deployment security | Experimental | Optional researcher password is supplied through an environment variable; this is not production authentication. |

## Windows installation

Use 64-bit Python 3.12 (Python 3.11+ is also appropriate for the current TenSEAL package line). Run from the repository root:

```powershell
cd EHR_MODULE\utils
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Run the dashboard:

```powershell
streamlit run ehr_app.py
```

Optional researcher decryption can be enabled for a local demo by setting a password before starting Streamlit:

```powershell
$env:EHR_RESEARCHER_PASSWORD = "choose-a-local-demo-password"
streamlit run ehr_app.py
```

The password is not hard-coded. This environment variable is only a local demonstration gate, not secure identity management.

The standalone adaptive privacy demonstration can be run with `python adaptive_dp.py` from `EHR_MODULE\utils`. To install the separate bundled APPFL project for its own development examples, use `pip install -e ..\..\APPFL` from `EHR_MODULE\utils`.

## CSV input

Use a header row and one record per row. For example, use fictitious records only:

```csv
patient_id,age,diagnosis,glucose
demo-001,42,ExampleCondition,98
demo-002,57,OtherExample,112
```

The UI does not show uploaded source rows. It previews validation summaries and potential PHI columns. Select the correct patient identifier and review the PHI fields before processing. Keep CSVs below 20 MB and 250,000 rows.

## Command-line workflow

From `EHR_MODULE\utils`:

```powershell
python privacy_pipeline.py --input sample_patient_data.csv --epsilon 1.0 --patients 100 --encrypt age glucose --output output
```

Generated protected CSVs and encrypted record files are written under `output/`. The active CKKS key version remains in the protected local key store outside the repository. The compatibility entry point `ehr_anonymizer_toolkit.py` calls the same pipeline.

## Repository layout and generated files

The EHR workflow is under `EHR_MODULE/utils/`; `APPFL/` is a separate bundled federated-learning source/reference tree. Pipeline runs may create protected CSVs, PHI/analysis reports, synthetic metadata, encrypted record JSON files, and a public context. Active secret contexts are stored under `%LOCALAPPDATA%\EHR-Anonymization-Toolkit\keys`, outside the project and OneDrive. Treat all generated records and reports as potentially sensitive even when the example input is fictional.

The legacy CLI examples that accepted a `he_context_*.full` file are obsolete. Do not copy legacy contexts into a new run.

## Privacy mechanisms and limitations

### PHI detection and de-identification

Screening includes names inferred from column names and simple patterns for SSNs, phone numbers, email, MRN, dates, street addresses, and ZIP codes. It cannot reliably recognize all names, identifiers, or contextual PHI. Column-name detection and regex checks are hints for human review, not a certification. De-identification cannot guarantee anonymity or prevent linkage attacks.

### Synthetic records

The generator samples fitted per-column distributions. It does not model feature relationships, and its categorical distribution can include source categories. It is an experimental demonstrator only; its epsilon setting is **not** a privacy guarantee. Validate synthetic data for disclosure risk before sharing.

### Differential privacy

The Laplace mechanism operates on a numeric mean after clipping to caller-provided bounds and imputing missing values to the public midpoint. The fixed row count is used as the denominator and is not released. The bounds must be public and selected before inspecting the dataset. The total epsilon budget is split evenly across requested means. The stated sensitivity assumes fixed-size, row-level replacement adjacency and one independent contribution per row. Repeated queries compose their privacy loss. The local SQLite ledger persists total and spent epsilon across page reloads and app restarts; later runs cannot increase its configured total. It is still a small local prototype accountant, not a multi-user or tamper-resistant service. If the UI shows an unprotected comparison mean, sharing that comparison removes an end-to-end DP claim for the combined output. No raw patient-level rows are returned from the DP API.

### CKKS homomorphic encryption

TenSEAL CKKS encrypts selected numeric fields. The implementation performs addition and multiplication by a public scalar on ciphertexts, then decrypts the aggregate only when a secret context is available. `researcher_tool.py` distinguishes encrypted mean computation from plaintext statistics and individual record decryption. CKKS uses approximate arithmetic. The public context does not include the secret key; secret contexts are local-only and excluded from downloads.

### Safe key rotation

The Windows key store is `%LOCALAPPDATA%\EHR-Anonymization-Toolkit\keys`, outside the repository and OneDrive. Windows ACLs grant Full Control only to the intended Windows user, SYSTEM, and Administrators; inheritance is disabled on the protected store. `icacls` and PowerShell `Get-Acl` verify the ACL before contexts are loaded or written. The researcher workflow receives only a public context; the secret context is loaded by the local backend only after the app's researcher-password gate succeeds. This gate is a local prototype control, not strong multi-user authentication.

Normal app startup never creates keys. Generate and explicitly activate a new version with:

```powershell
cd EHR_MODULE\utils
python rotate_encryption_keys.py --activate
```

The command validates public/secret separation, ciphertext aggregation, decryption tolerance, ACLs, and denial of decryption with the public context before switching the active pointer. Without `--activate`, it creates and verifies a version but leaves the active key unchanged. List version identifiers with `python rotate_encryption_keys.py --list`; restore a retained version with `python rotate_encryption_keys.py --activate-existing KEY_ID`. Previous versions are retained for recovery. Failed new rotations clean only their incomplete newly created version and preserve the active pointer and prior versions. Keep an additional backup only in a separately protected, access-controlled location; never put key backups in the repository, OneDrive, or an ordinary export. Rotation does not re-encrypt old ciphertexts or revoke old keys.

## Tests

Use synthetic test fixtures only:

```powershell
python -m unittest discover -s tests -v
```

The CKKS integration test is skipped when TenSEAL is not installed. The UI was manually exercised in a local browser using a fictional 15-row dataset. The exhausted DP budget state was tested after app restart and correctly blocks another release without raising a Streamlit exception.

## Security and data handling

- Do not use production patient records or expose Streamlit to a network.
- Generated artifacts and secret contexts should remain local. `.gitignore` excludes new output and secret files, but does not untrack files already committed.
- **Historical Git exposure:** the initial commit contains 14 legacy `.full` contexts, and the fetched remote README commit contains an obsolete hard-coded demo login. The current app does not accept that login; it uses `EHR_RESEARCHER_PASSWORD`. The 14 `.full` paths are staged for removal and absent from the current working tree, but historical blobs remain. TenSEAL 0.3.16 returned `RuntimeError: incompatible version` when parsing old contexts, so their key contents could not be independently verified. Treat the associated keys as exposed. Index removal does not purge history; history cleanup needs separate approval and coordination.
- **Remaining OneDrive exposure:** `EHR_MODULE/utils/.private/rotations/20261218T091732Z/` remains in the OneDrive-synchronized project with broad inherited ACLs. Its five files have a byte-for-byte hash-matching backup under `%LOCALAPPDATA%\EHR-Anonymization-Toolkit\keys\legacy-incompatible-20261218T091732Z`; ACLs on all seven backup paths were verified. The source was retained as requested. To stop syncing it safely, first stop the app, re-verify the source/backup hash map and backup ACL, then with explicit approval remove or move the OneDrive source and allow OneDrive to propagate that removal. Keep the protected LocalAppData backup. Do not use “Free up space” as a security measure; it leaves the item in OneDrive. The old context is incompatible with the active TenSEAL runtime and is not used by the app.
- Streamlit runs locally and uses an environment-password gate for researcher decryption. This is not a robust multi-user authorization model. Operating-system ACLs and key backups remain the operator's responsibility.
- Temporary run directories are not a secure deletion mechanism. Avoid persistent or shared machines for sensitive inputs.
- No HIPAA, GDPR, anonymity, production cryptography, or production security claim is made.

## Audit and project files

Reviewed the existing README, Streamlit application, pipeline, PHI detector, synthetic generator, adaptive privacy module, CKKS module, researcher tool, legacy encryptor scripts, sample-data filename, and repository artifact inventory. The bundled `APPFL/` tree is a separate large dependency/reference tree and is not needed by this local EHR prototype.

Main implementation files: `EHR_MODULE/utils/ehr_app.py`, `privacy_pipeline.py`, `phi_detector.py`, `synthetic_generator.py`, `adaptive_dp.py`, `homomorphic_encryption.py`, `researcher_tool.py`. Tests live in `EHR_MODULE/utils/tests/`.

The cleanup review is recorded in `EHR_CLEANUP_INVENTORY.md`. Dated legacy artifacts and sample data were retained because their provenance/use is uncertain. The 14 `.full` paths are staged for removal from the index and absent from the current working tree; prior Git commits are not purged.

## License

The bundled `APPFL/` project has its own license; it does not license this EHR toolkit. Add or confirm a project-level license before distributing the EHR toolkit.
