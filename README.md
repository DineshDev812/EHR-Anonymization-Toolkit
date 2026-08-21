# EHR Privacy Toolkit

A prototype toolkit for preparing electronic health record (EHR) data for privacy-conscious research. It scans source files for common protected health information (PHI) patterns, generates noisy synthetic records, encrypts selected numeric fields with CKKS homomorphic encryption, and supports summary analysis or individual-record decryption when a private encryption context is available.

> **Prototype notice:** This project is an educational/research prototype. It is not a HIPAA-compliance solution and must not be used with production health data without a security, privacy, and legal review.

## What it does

1. **PHI detection** scans CSV text values for names, SSNs, phones, email addresses, medical record numbers, dates, street addresses, and ZIP codes.
2. **Synthetic-data generation** learns column-level distributions from an input CSV and adds differential-privacy-inspired noise controlled by an epsilon (`ε`) privacy budget.
3. **Homomorphic encryption** encrypts selected numeric columns for each synthetic patient using TenSEAL's CKKS scheme.
4. **Research analysis** lists encrypted records, decrypts an individual record, or calculates descriptive statistics.
5. **Web interface** provides a Streamlit dashboard for uploading data, running the pipeline, viewing results, and decrypting selected records.

An `APPFL/` source checkout is included as a federated-learning dependency/reference. The EHR workflow lives in `EHR_MODULE/utils/`.

## Repository layout

```text
EHR_TOOLKIT/
├── EHR_MODULE/
│   └── utils/
│       ├── ehr_app.py                  # Streamlit interface
│       ├── privacy_pipeline.py         # End-to-end command-line pipeline
│       ├── phi_detector.py             # PHI pattern scanner and report generator
│       ├── synthetic_generator.py      # Synthetic EHR data generator
│       ├── homomorphic_encryption.py   # CKKS encryption and context management
│       ├── researcher_tool.py          # Encrypted-data research commands
│       ├── adaptive_dp.py               # Standalone adaptive privacy demo
│       └── sample_patient_data.csv      # Example input
└── APPFL/                               # Bundled APPFL federated-learning project
```

Generated reports, synthetic CSVs, encryption contexts, and encrypted patient files are written to `EHR_MODULE/utils/` when commands are run from that directory.

## Requirements

- Python 3.10+ recommended
- `pandas`
- `numpy`
- `Faker`
- `torch`
- `tenseal`
- `streamlit`
- `plotly`

Create and activate a virtual environment, then install the toolkit dependencies:

```powershell
cd EHR_MODULE\utils
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install pandas numpy Faker torch tenseal streamlit plotly
```

To install the bundled APPFL library for development or its broader federated-learning examples:

```powershell
pip install -e ..\..\APPFL
```

## Quick start

Run all commands from the toolkit directory:

```powershell
cd EHR_MODULE\utils
```

### Run the privacy pipeline

The following scans the sample data, produces 100 synthetic records, and encrypts the `age` and `glucose` fields.

```powershell
python privacy_pipeline.py --input sample_patient_data.csv --epsilon 1.0 --patients 100 --encrypt age glucose
```

Options:

| Option | Description | Default |
| --- | --- | --- |
| `--input` | Source CSV path | `sample_patient_data.csv` |
| `--epsilon` | Privacy budget; lower values add more noise | `1.0` |
| `--patients` | Number of synthetic records to generate | `100` |
| `--encrypt` | One or more numeric columns to encrypt | `age glucose` |

Only numeric columns can be encrypted. Columns that are missing or non-numeric are skipped.

### Launch the web interface

```powershell
streamlit run ehr_app.py
```

Open the local URL printed by Streamlit. The prototype login is `researcher` / `researcher123`; change or remove this hard-coded credential before any non-demo use.

### Use the researcher tool

After a pipeline run, substitute the generated context and encrypted-directory names below:

```powershell
# List encrypted patient records
python researcher_tool.py --context he_context_eps1.0_YYYYMMDD_HHMMSS.full --list --dir he_encrypted_eps1.0_YYYYMMDD_HHMMSS

# Compute descriptive statistics
python researcher_tool.py --context he_context_eps1.0_YYYYMMDD_HHMMSS.full --stats --dir he_encrypted_eps1.0_YYYYMMDD_HHMMSS

# Decrypt one record
python researcher_tool.py --context he_context_eps1.0_YYYYMMDD_HHMMSS.full --decrypt he_encrypted_eps1.0_YYYYMMDD_HHMMSS\patient_P001.he --dir he_encrypted_eps1.0_YYYYMMDD_HHMMSS
```

## Outputs

Each pipeline run creates timestamped artifacts such as:

- `phi_report_<timestamp>.txt` — PHI scan report.
- `synthetic_eps<epsilon>_<timestamp>.csv` — synthetic EHR records.
- `synthetic_eps<epsilon>_<timestamp>_metadata.json` — synthetic dataset metadata.
- `he_encrypted_eps<epsilon>_<timestamp>/` — encrypted per-patient `.he` JSON files.
- `he_context_eps<epsilon>_<timestamp>.full` — encryption context **including the secret key**.
- `he_context_eps<epsilon>_<timestamp>.public` — public encryption context without the secret key.
- `analysis_eps<epsilon>_<timestamp>.txt` — analysis run summary.

## Security and data-handling notes

- A `.full` context contains the decryption secret key. Treat it as highly sensitive; do not commit, share, or place it in untrusted storage.
- The PHI detector is pattern-based and will have false positives and false negatives. It is not a complete de-identification process.
- The synthetic generator and adaptive privacy module implement simplified, demonstration-oriented noise mechanisms. Their `ε` values are not a formal end-to-end privacy guarantee.
- Keep original input data, generated reports, and encrypted artifacts outside public repositories. Use synthetic data only for demonstrations.
- The Streamlit app invokes shell commands using uploaded filenames. Do not expose it to untrusted users until that execution path is hardened.

## Adaptive differential-privacy demo

`adaptive_dp.py` provides a standalone example that assigns different privacy budgets to feature categories such as critical diagnoses, important demographics, and highly sensitive identifiers.

```powershell
python adaptive_dp.py
```

## License

The bundled `APPFL/` project includes its own MIT license. Add a project-level license for the EHR toolkit before distributing it.
