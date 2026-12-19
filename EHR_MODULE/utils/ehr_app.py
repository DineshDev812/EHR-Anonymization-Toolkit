"""Local Streamlit dashboard for the EHR privacy prototype."""
from __future__ import annotations

import os
import tempfile
import html
import importlib.util
import json
import hashlib
from datetime import datetime
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED

import pandas as pd
import streamlit as st

from privacy_pipeline import read_csv_upload, run_pipeline, validate_dataframe
from phi_detector import PHIDetector
from researcher_tool import UltimateResearcher, analyze_dataset, verify_researcher_password
from adaptive_dp import PersistentPrivacyBudget

st.set_page_config(page_title="EHR Anonymization Toolkit", page_icon="✚", layout="wide", initial_sidebar_state="expanded")
st.markdown("""
<style>
/* Stable app-level selectors only: no dependency on Streamlit's generated classes. */
:root {--navy:#102a43;--blue:#2463eb;--teal:#087e8b;--ink:#19324b;--muted:#61758b;--line:#dce6ee;--surface:#fff;--soft:#f2f7fa}
html, body {font-family:Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink)}
.stApp {background:linear-gradient(180deg,#f4f8fb 0%,#fbfdff 38%,#fff 100%)}
.block-container {max-width:1440px;padding-top:1.6rem;padding-bottom:3rem}
.hero {padding:1.65rem 1.8rem;border:1px solid rgba(255,255,255,.2);border-radius:20px;background:linear-gradient(118deg,#102a43 0%,#164a67 58%,#087e8b 100%);color:white;margin-bottom:1.25rem;box-shadow:0 16px 38px rgba(16,42,67,.12)}
.hero h1 {font-size:1.85rem;letter-spacing:-.035em;font-weight:750;margin:0}
.hero p {margin:.5rem 0 0;color:#d8e8f1;max-width:62rem}
.eyebrow {font-size:.72rem;text-transform:uppercase;letter-spacing:.14em;font-weight:700;color:#b8d8e7;margin-bottom:.45rem}
.panel {background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:1.05rem 1.15rem;box-shadow:0 5px 18px rgba(16,42,67,.045);height:100%}
.panel-label {font-size:.78rem;color:var(--muted);font-weight:650}
.panel-value {font-size:1.75rem;color:var(--navy);font-weight:760;letter-spacing:-.04em;margin:.18rem 0}
.panel-detail {font-size:.78rem;color:var(--muted)}
.note {border-left:4px solid #d49a35;background:#fff8e8;padding:.8rem 1rem;border-radius:9px;color:#493b20}
div[data-testid="stButton"] button, div[data-testid="stDownloadButton"] button {border-radius:10px;font-weight:650;transition:transform .16s ease,box-shadow .16s ease}
div[data-testid="stButton"] button:hover, div[data-testid="stDownloadButton"] button:hover {transform:translateY(-1px);box-shadow:0 7px 16px rgba(16,42,67,.12)}
@media(max-width:700px){.block-container{padding-left:1rem;padding-right:1rem}.hero{padding:1.2rem;border-radius:15px}.hero h1{font-size:1.5rem}.panel-value{font-size:1.45rem}}
</style>
""", unsafe_allow_html=True)

if "pipeline_result" not in st.session_state:
    st.session_state.pipeline_result = None
if "input_frame" not in st.session_state:
    st.session_state.input_frame = None
if "dp_spent" not in st.session_state:
    st.session_state.dp_spent = 0.0
if "dp_releases" not in st.session_state:
    st.session_state.dp_releases = []
if "selected_phi" not in st.session_state:
    st.session_state.selected_phi = []
if "phi_report" not in st.session_state:
    st.session_state.phi_report = None
if "validation_report" not in st.session_state:
    st.session_state.validation_report = None
if "research_summary" not in st.session_state:
    st.session_state.research_summary = None
if "upload_info" not in st.session_state:
    st.session_state.upload_info = None
if "activity" not in st.session_state:
    st.session_state.activity = []
if "dp_total" not in st.session_state:
    st.session_state.dp_total = None
privacy_budget = PersistentPrivacyBudget()
budget_snapshot = privacy_budget.snapshot()
if budget_snapshot:
    st.session_state.dp_total = budget_snapshot["total"]
    st.session_state.dp_spent = budget_snapshot["spent"]

PAGES = ["⌂  Overview", "⇧  Dataset Upload", "▤  Dataset Validation", "◎  PHI Detection",
         "◇  Data Anonymization", "✳  Synthetic Data", "ε  Differential Privacy",
         "▦  Homomorphic Encryption", "◉  Researcher Workspace", "⇩  Reports and Exports", "⚙  Settings / About"]
PAGE_DETAILS = [
    ("⌂", "Overview", "Current workflow and privacy status"),
    ("⇧", "Dataset Upload", "Load a CSV dataset"),
    ("▤", "Dataset Validation", "Review schema and quality"),
    ("◎", "PHI Detection", "Scan likely identifiers"),
    ("◇", "Data Anonymization", "Protect selected fields"),
    ("✳", "Synthetic Data", "Generate and compare records"),
    ("ε", "Differential Privacy", "Release bounded means"),
    ("▦", "Homomorphic Encryption", "Encrypt and aggregate"),
    ("◉", "Researcher Workspace", "Analyze protected outputs"),
    ("⇩", "Reports and Exports", "Download reports and data"),
    ("⚙", "Settings / About", "Runtime and safeguards"),
]
if "active_page" not in st.session_state:
    st.session_state.active_page = "Overview"
st.sidebar.markdown("### EHR Privacy Toolkit")
st.sidebar.caption("WORKSPACE NAVIGATION")
for icon, title, description in PAGE_DETAILS:
    if st.sidebar.button(f"{icon}  {title}", key=f"nav_{title}",
                         type="primary" if st.session_state.active_page == title else "secondary",
                         use_container_width=True, help=description):
        st.session_state.active_page = title
        st.rerun()
page = st.session_state.active_page
st.sidebar.markdown("---")
st.sidebar.caption("LOCAL PROCESSING · ACADEMIC PROTOTYPE")
st.sidebar.caption("No production health data")

def csv_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode("utf-8")

def encrypted_archive(result) -> bytes:
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for name in result["encryption"]["records"]:
            archive.write(name, arcname=Path(name).name)
        archive.write(result["encryption"]["public_context"], arcname="context.public")
        if result["encryption"].get("aggregate_ciphertext"):
            archive.writestr("aggregate_mean.ciphertext", result["encryption"]["aggregate_ciphertext"])
    return buffer.getvalue()

def report_text(result):
    det = result["phi_detection"]
    lines = ["EHR Privacy Toolkit — Processing Report", "", f"Input records: {result['validation']['rows']}",
             f"Input columns: {result['validation']['columns']}",
             f"Duplicate rows: {result['validation']['duplicate_rows']}",
             f"Potential PHI fields: {len(det['phi_columns'])}",
             f"Protected columns: {len(result['deidentification']['protected_columns'])}",
             f"Synthetic records: {len(result['synthetic'])}", "", "PHI fields flagged:"]
    lines.extend(f"- {name}: {item['kind']} ({item['rows_flagged']} rows flagged)" for name, item in det["columns"].items())
    lines.extend(["", "Limitations:", det["limitations"], result["privacy_note"]])
    return "\n".join(lines)

def hero(title: str, description: str, eyebrow: str = "EHR ANONYMIZATION TOOLKIT"):
    st.markdown(f'<div class="hero"><div class="eyebrow">{html.escape(eyebrow)}</div><h1>{html.escape(title)}</h1><p>{html.escape(description)}</p></div>', unsafe_allow_html=True)

def metric_card(label: str, value, detail: str):
    st.markdown(f'<div class="panel"><div class="panel-label">{html.escape(str(label))}</div><div class="panel-value">{html.escape(str(value))}</div><div class="panel-detail">{html.escape(str(detail))}</div></div>', unsafe_allow_html=True)

def next_step_button(label: str, destination: str, key: str | None = None):
    if st.button(label, key=key or f"next_{destination}", use_container_width=True):
        st.session_state.active_page = destination
        st.rerun()

def accept_upload(upload):
    try:
        payload = upload.getvalue()
        token = hashlib.sha256(payload).hexdigest()
        if st.session_state.input_frame is not None and token == st.session_state.get("dataset_token"):
            st.info("This CSV is already loaded in the current session.")
            return
        frame = read_csv_upload(payload, upload.name)
        st.session_state.input_frame = frame
        st.session_state.validation_report = validate_dataframe(frame)
        st.session_state.phi_report = None
        st.session_state.dataset_token = token
        st.session_state.upload_info = {"name": upload.name, "bytes": len(payload), "uploaded_at": datetime.now().strftime("%Y-%m-%d %H:%M")}
        st.session_state.pipeline_result = None
        st.session_state.selected_phi = []
        st.session_state.research_summary = None
        st.session_state.activity.insert(0, {"time": st.session_state.upload_info["uploaded_at"], "event": "CSV uploaded and parsed", "rows": len(frame)})
        st.success(f"Loaded {len(frame):,} rows from {upload.name}. Continue to Dataset Validation.")
        st.caption(f"{len(frame.columns)} columns · {len(payload) / 1024:.1f} KB · Original data retained in memory for this session.")
    except ValueError as exc:
        st.error(str(exc))

if page == "Overview":
    hero("EHR Anonymization Toolkit", "Privacy-focused processing for healthcare research datasets. Validate, inspect, transform, and export from a local workspace.")
    result = st.session_state.pipeline_result
    frame = st.session_state.input_frame
    uploaded_records = len(frame) if frame is not None else 0
    phi_categories = len(result["phi_detection"]["phi_columns"]) if result else (len(PHIDetector().scan_dataframe(frame)["phi_columns"]) if frame is not None else 0)
    anonymized_records = len(result["deidentified"]) if result else 0
    synthetic_records = len(result["synthetic"]) if result else 0
    cols = st.columns(4)
    with cols[0]: metric_card("Uploaded records", f"{uploaded_records:,}", st.session_state.upload_info["name"] if st.session_state.upload_info else "No dataset loaded")
    with cols[1]: metric_card("Detected PHI categories", phi_categories, "Potential identifier fields")
    with cols[2]: metric_card("Anonymized records", f"{anonymized_records:,}", "After the latest processing run" if result else "Run data anonymization to populate")
    with cols[3]: metric_card("Synthetic records", f"{synthetic_records:,}", "Generated in latest processing run" if result else "Not generated yet")
    feature_cards = [
        ("⇧", "Dataset Upload", "Load a CSV and review file information.", "Loaded" if frame is not None else "Ready"),
        ("▤", "Dataset Validation", "Check missing values, duplicates and types.", "Available" if frame is not None else "Waiting for upload"),
        ("◎", "PHI Detection", "Scan column patterns without showing matched values.", "Scanned" if st.session_state.get("phi_report") else ("Ready" if frame is not None else "Waiting for upload")),
        ("◇", "Data Anonymization", "Remove, pseudonymize, shift dates and generalize age.", "Complete" if result else ("Ready" if frame is not None else "Waiting for upload")),
        ("✳", "Synthetic Data", "Generate and compare marginal records.", "Generated" if result else "Waiting for processing"),
        ("ε", "Differential Privacy", "Release means within the persistent budget.", "Released" if result and result.get("dp_statistics") else ("Budget configured" if st.session_state.dp_total else "Not configured")),
        ("▦", "Homomorphic Encryption", "Create local CKKS contexts and encrypt values.", "Encrypted" if result and result["encryption"]["enabled"] else ("TenSEAL ready" if importlib.util.find_spec("tenseal") else "TenSEAL unavailable")),
        ("◉", "Researcher Workspace", "Analyze synthetic data and encrypted aggregates.", "Ready" if result else "Waiting for processing"),
        ("⇩", "Reports and Exports", "Download validation, PHI and protected outputs.", "Available" if frame is not None else "Waiting for upload"),
    ]
    st.subheader("Workflow tools")
    for start in range(0, len(feature_cards), 3):
        card_cols = st.columns(3)
        for col, card in zip(card_cols, feature_cards[start:start + 3]):
            icon, title, description, status = card
            with col:
                st.markdown(f'<div class="panel"><div class="panel-label">{html.escape(icon)} &nbsp; {html.escape(status.upper())}</div><h3 style="margin:.35rem 0;color:#102a43;font-size:1.02rem">{html.escape(title)}</h3><div class="panel-detail">{html.escape(description)}</div></div>', unsafe_allow_html=True)
                if st.button("Open feature", key=f"open_{title}", use_container_width=True):
                    st.session_state.active_page = title
                    st.rerun()
    st.write("")
    left, right = st.columns([1.45, 1])
    with left:
        st.subheader("Workflow")
        steps = [("1 · Upload", frame is not None), ("2 · Validate", st.session_state.validation_report is not None),
                 ("3 · Detect PHI", st.session_state.phi_report is not None),
                 ("4 · Anonymize", result is not None),
                 ("5 · Generate synthetic data", result is not None),
                 ("6 · Differential privacy", bool(result and result.get("dp_statistics"))),
                 ("7 · Encrypt", bool(result and result["encryption"]["enabled"])),
                 ("8 · Researcher analysis", bool(st.session_state.get("research_summary") or (result and result["encryption"]["enabled"]))),
                 ("9 · Export", result is not None)]
        st.dataframe(pd.DataFrame([{"Stage": name, "Status": "Complete" if done else "Pending"} for name, done in steps]), hide_index=True, use_container_width=True)
        current_step = next((idx for idx, (_, done) in enumerate(steps) if not done), len(steps))
        st.caption(f"Workflow progress · {current_step} of {len(steps)} steps complete")
        st.progress(current_step / len(steps))
    with right:
        st.subheader("Privacy controls")
        budget_label = f"{max(0.0, (st.session_state.dp_total or 0.0) - st.session_state.dp_spent):.3g} / {st.session_state.dp_total:.3g} ε remaining" if st.session_state.dp_total else "Not configured"
        encryption_label = "Encrypted outputs ready" if result and result["encryption"]["enabled"] else ("TenSEAL available" if importlib.util.find_spec("tenseal") else "TenSEAL unavailable")
        metric_card("Persistent DP budget", budget_label, "Local ledger survives reloads and app restarts")
        st.write("")
        metric_card("Encryption", encryption_label, "No encryption is simulated when TenSEAL is missing")
    if frame is None:
        st.write("")
        st.markdown('<div class="panel"><div class="panel-label">GET STARTED</div><h3 style="margin:.35rem 0">Start with a synthetic CSV</h3><p style="color:#61758b">Upload a CSV up to 20 MB. The app checks it locally and guides you through validation.</p></div>', unsafe_allow_html=True)
        upload = st.file_uploader("Choose a CSV file", type=["csv"], key="dashboard_upload", help="CSV only · maximum 20 MB")
        if upload:
            accept_upload(upload)
    elif not result:
        next_step_button("Continue to Dataset Validation", "Dataset Validation", "overview_validate")
    if st.session_state.activity:
        st.subheader("Recent activity")
        st.dataframe(pd.DataFrame(st.session_state.activity[:5]), hide_index=True, use_container_width=True)
    st.caption("Metrics reflect only the current Streamlit session. Pattern matching can miss identifiers; synthetic marginal data is not formally differentially private.")

elif page == "Dataset Upload":
    hero("Dataset upload", "Add a CSV dataset to the local processing session. Upload validation runs before the data enters the workflow.")
    st.markdown('<div class="panel"><div class="panel-label">SUPPORTED INPUT</div><div class="panel-value">CSV · up to 20 MB</div><div class="panel-detail">UTF-8 or UTF-8 with BOM · maximum 250,000 rows and 500 columns</div></div>', unsafe_allow_html=True)
    upload = st.file_uploader("Drop a CSV file here or browse to choose", type=["csv"], key="upload_csv", help="Only CSV files are accepted; contents are processed locally.")
    if upload:
        accept_upload(upload)
    if st.session_state.upload_info:
        st.info(f"Current dataset: {st.session_state.upload_info['name']} · {st.session_state.upload_info['bytes'] / 1024:.1f} KB · uploaded {st.session_state.upload_info['uploaded_at']}")
        st.caption("Select a different file above to replace the in-session dataset. The original frame remains unchanged during transformations.")
        upload_actions = st.columns(2)
        if upload_actions[0].button("Validate Dataset", type="primary", use_container_width=True):
            st.session_state.active_page = "Dataset Validation"
            st.rerun()
        if upload_actions[1].button("Continue to PHI Detection", use_container_width=True):
            st.session_state.active_page = "PHI Detection"
            st.rerun()

elif page == "Dataset Validation":
    hero("Dataset validation", "Review dataset quality and schema without exposing patient-level values.")
    frame = st.session_state.input_frame
    if frame is None:
        st.warning("Upload a CSV first.")
    else:
        if st.button("Validate Dataset", type="primary"):
            with st.spinner("Checking dataset structure and quality…"):
                st.session_state.validation_report = validate_dataframe(frame)
        validation = st.session_state.validation_report or validate_dataframe(frame)
        c1, c2, c3 = st.columns(3)
        c1.metric("Rows", f"{validation['rows']:,}")
        c2.metric("Columns", validation["columns"])
        c3.metric("Duplicate rows", validation["duplicate_rows"])
        numeric_columns = frame.select_dtypes(include="number").columns.tolist()
        categorical_columns = frame.select_dtypes(exclude="number").columns.tolist()
        c4, c5 = st.columns(2)
        c4.metric("Missing cells", f"{validation['missing_cells']:,}")
        c5.metric("Mixed-type columns", len(validation["mixed_type_values"]))
        if validation["duplicate_rows"] or validation["mixed_type_values"]:
            st.warning("Review duplicate records and mixed-type columns before proceeding.")
        else:
            st.success("No duplicate rows or mixed-type columns detected.")
        summary = pd.DataFrame({"Column": [str(c) for c in frame.columns],
            "Type": [str(frame[c].dtype) for c in frame.columns],
            "Missing": [int(frame[c].isna().sum()) for c in frame.columns],
            "Missing %": [round(float(frame[c].isna().mean() * 100), 2) for c in frame.columns],
            "Distinct values": [int(frame[c].nunique(dropna=True)) for c in frame.columns],
            "Mixed-type values": [validation["mixed_type_values"].get(str(c), 0) for c in frame.columns]})
        st.dataframe(summary, hide_index=True, use_container_width=True)
        with st.expander("Column groups"):
            st.write({"Numeric columns": numeric_columns, "Categorical columns": categorical_columns})
        if validation["missing_cells"]:
            chart = summary.loc[summary["Missing"] > 0, ["Column", "Missing"]].set_index("Column")
            if not chart.empty:
                st.caption("Missing cells by column")
                st.bar_chart(chart)
        st.caption("No source rows or matched values are displayed.")
        st.download_button("Download validation report", json.dumps(validation, indent=2).encode(), "validation_report.json", "application/json")
        if st.button("Continue to PHI Detection", use_container_width=True):
            st.session_state.active_page = "PHI Detection"
            st.rerun()

elif page == "PHI Detection":
    hero("PHI detection", "Review likely identifier fields and detection confidence. Matched values are never displayed.")
    frame = st.session_state.input_frame
    if frame is None:
        st.warning("Upload and validate a CSV first.")
    else:
        if st.button("Start PHI Scan", type="primary"):
            with st.spinner("Scanning configured patterns and identifier-like columns…"):
                st.session_state.phi_report = PHIDetector().scan_dataframe(frame)
                st.session_state.activity.insert(0, {"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "event": "PHI scan completed", "rows": len(frame)})
        detection = st.session_state.phi_report
        if detection is None:
            st.info("Start a scan to review potential identifier fields. Matched values are never displayed.")
            st.stop()
        risk = "High review priority" if detection["has_phi"] else "No configured pattern matches"
        k1, k2, k3 = st.columns(3)
        k1.metric("Potential PHI categories", len(detection["phi_columns"]))
        k2.metric("Fields flagged", len(detection["columns"]))
        k3.metric("Status", risk)
        if detection["columns"]:
            findings = pd.DataFrame.from_dict(detection["columns"], orient="index").reset_index(names="Column")
            st.dataframe(findings, hide_index=True, use_container_width=True)
            st.session_state.selected_phi = st.multiselect("Fields to remove or scrub", list(frame.columns), default=detection["phi_columns"])
        else:
            st.info("No configured patterns or identifier-like column names were found.")
            st.session_state.selected_phi = []
        st.caption(detection["limitations"])
        phi_export = {"has_phi": detection["has_phi"], "phi_columns": detection["columns"], "limitations": detection["limitations"]}
        st.download_button("Download detection report", json.dumps(phi_export, indent=2).encode(), "phi_detection_report.json", "application/json")
        if st.button("Continue to Data Anonymization", use_container_width=True):
            st.session_state.active_page = "Data Anonymization"
            st.rerun()

elif page == "Data Anonymization":
    hero("Data anonymization", "Choose the fields to remove or protect, then create a de-identified frame and a separate synthetic dataset.")
    frame = st.session_state.input_frame
    if frame is None:
        st.warning("Upload and validate a CSV first.")
    else:
        phi_cols = st.multiselect("Fields to remove/protect", list(frame.columns), default=st.session_state.selected_phi)
        id_candidates = [c for c in frame.columns if "patient_id" in str(c).lower() or "patient id" in str(c).lower()]
        id_col = st.selectbox("Patient identifier to pseudonymize", ["(none)"] + id_candidates)
        date_strategy = st.selectbox("Date handling", ["Preserve dates", "Shift by 17 days"])
        age_strategy = st.selectbox("Age handling", ["Preserve exact ages", "Generalize to 10-year bands"])
        shift_dates = date_strategy == "Shift by 17 days"
        generalize_age = age_strategy == "Generalize to 10-year bands"
        st.caption("Selected identifier columns are removed, free-text values are scrubbed, and the selected patient ID is pseudonymized consistently. The original uploaded frame is not modified.")
        count = st.number_input("Synthetic record count", min_value=1, max_value=100000, value=min(max(len(frame), 10), 100000))
        seed = st.number_input("Random seed", min_value=0, max_value=2_147_483_647, value=42)
        epsilon = st.number_input("Epsilon setting (for DP aggregate stage only)", min_value=0.01, max_value=100.0, value=1.0, step=0.1)
        st.caption("Epsilon does not make generated patient-level synthetic records formally DP. That generator is experimental.")
        if st.button("Run de-identification and synthesis", type="primary"):
            with st.spinner("Validating, screening, de-identifying, and generating records…"):
                try:
                    run_dir = tempfile.mkdtemp(prefix="ehr_private_")
                    result = run_pipeline(frame, epsilon=float(epsilon), synthetic_count=int(count),
                        phi_columns=phi_cols, patient_id_column=None if id_col == "(none)" else id_col,
                        random_seed=int(seed), output_dir=run_dir, shift_dates=shift_dates, generalize_age=generalize_age)
                    result["epsilon"] = float(epsilon)
                    result["run_dir"] = run_dir
                    st.session_state.pipeline_result = result
                    budget_snapshot = privacy_budget.configure(float(epsilon))
                    st.session_state.dp_total = budget_snapshot["total"]
                    st.session_state.dp_spent = budget_snapshot["spent"]
                    st.session_state.activity.insert(0, {"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "event": "De-identification and synthetic generation completed", "rows": len(result["synthetic"])})
                    st.success("Required stages completed.")
                    st.dataframe(pd.DataFrame({"Input column": frame.columns,
                        "Protected output": ["removed" if c not in result["deidentified"].columns else "retained / screened" for c in frame.columns]}), use_container_width=True)
                    a, b = st.columns(2)
                    a.metric("Input records", len(frame))
                    b.metric("Protected records", len(result["deidentified"]))
                    st.download_button("Download anonymized CSV", csv_bytes(result["deidentified"]), "anonymized.csv", "text/csv")
                except (ValueError, RuntimeError) as exc:
                    st.error(str(exc))
        if st.session_state.pipeline_result:
            next_step_button("Continue to Synthetic Data Generation", "Synthetic Data", "anonymization_next_synthetic")

elif page == "Synthetic Data":
    hero("Synthetic data", "Inspect generated records and compare their marginal distributions with the source.")
    result = st.session_state.pipeline_result
    if not result:
        st.warning("Complete the anonymization workflow first.")
    else:
        count, seed_col = st.columns(2)
        desired_count = count.number_input("Records to generate", min_value=1, max_value=100000, value=len(result["synthetic"]), key="synthetic_count")
        seed = seed_col.number_input("Reproducibility seed", min_value=0, max_value=2_147_483_647, value=42, key="synthetic_seed")
        if st.button("Generate synthetic dataset", type="primary"):
            try:
                from synthetic_generator import APPFLSyntheticGenerator
                generator = APPFLSyntheticGenerator(epsilon=float(result["epsilon"]), random_seed=int(seed))
                generator.learn_from_real_data(result["deidentified"])
                result["synthetic"] = generator.generate_synthetic_data(int(desired_count))
                result["encryption"] = {"enabled": False, "columns": [], "records": [], "public_context": None, "key_id": None, "status": "not requested"}
                result["dp_statistics"] = None
                st.session_state.pipeline_result = result
                st.session_state.research_summary = None
                st.session_state.activity.insert(0, {"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "event": "Synthetic dataset generated", "rows": len(result["synthetic"])})
                st.success(f"Generated {len(result['synthetic']):,} records from the de-identified dataset.")
            except ValueError as exc:
                st.error(str(exc))
        st.dataframe(result["synthetic"].head(20), use_container_width=True)
        from synthetic_generator import compare_distributions, categorical_distribution_comparison
        comparison = compare_distributions(st.session_state.input_frame, result["synthetic"])
        if not comparison.empty:
            st.subheader("Original versus synthetic marginal comparison")
            st.dataframe(comparison, use_container_width=True)
            numeric_comparison = comparison[comparison["kind"] == "numeric"]
            if not numeric_comparison.empty:
                chart = numeric_comparison.set_index("column")[["original_mean", "synthetic_mean"]]
                st.bar_chart(chart)
        categorical = categorical_distribution_comparison(st.session_state.input_frame, result["synthetic"])
        if not categorical.empty:
            st.subheader("Categorical frequency comparison")
            selected_category = st.selectbox("Categorical field", categorical["column"].unique().tolist())
            cat_chart = categorical[categorical["column"] == selected_category].set_index("category")[["original_percent", "synthetic_percent"]]
            st.bar_chart(cat_chart)
        st.caption(result["privacy_note"])
        st.download_button("Download synthetic CSV", csv_bytes(result["synthetic"]), "synthetic.csv", "text/csv")
        next_step_button("Continue to Differential Privacy", "Differential Privacy", "synthetic_next_dp")

elif page == "Differential Privacy":
    hero("Differential privacy", "Release bounded numeric means with Laplace noise using public bounds and a session privacy budget.")
    result = st.session_state.pipeline_result
    if not result:
        st.warning("Run the pipeline first.")
    else:
        numeric = result["synthetic"].select_dtypes(include="number").columns.tolist()
        budget_total = float(st.session_state.dp_total or result["epsilon"])
        remaining = max(0.0, budget_total - st.session_state.dp_spent)
        st.write("Epsilon controls the strength of noise: smaller values add more noise; larger values reveal a more accurate mean and spend more privacy budget.")
        a, b, c = st.columns(3)
        a.metric("Session budget", f"{budget_total:.3g} ε")
        b.metric("Spent", f"{st.session_state.dp_spent:.3g} ε")
        c.metric("Remaining", f"{remaining:.3g} ε")
        if not numeric:
            st.info("No numeric columns are available for the supported bounded-mean query.")
            st.stop()
        selected = st.multiselect("Numeric fields to include", numeric)
        if selected:
            st.write("Enter public bounds selected independently of these data. The release epsilon is divided evenly across selected means.")
            bounds = {}
            for col in selected:
                a, b = st.columns(2)
                lo = a.number_input(f"{col} lower bound", key=f"lo_{col}")
                hi = b.number_input(f"{col} upper bound", value=100.0, key=f"hi_{col}")
                bounds[col] = (float(lo), float(hi))
            if remaining < 0.01:
                st.warning("The remaining budget is below the minimum supported release epsilon. A page refresh, dataset change, or repeat request does not reset it.")
            else:
                max_epsilon = remaining
                if max_epsilon > 0.01:
                    if "dp_epsilon_slider" not in st.session_state:
                        st.session_state.dp_epsilon_slider = min(1.0, max_epsilon)
                    st.session_state.dp_epsilon_slider = min(float(st.session_state.dp_epsilon_slider), max_epsilon)
                    st.session_state.dp_epsilon_number = min(float(st.session_state.get("dp_epsilon_number", st.session_state.dp_epsilon_slider)), max_epsilon)
                    def sync_dp_number():
                        st.session_state.dp_epsilon_number = st.session_state.dp_epsilon_slider
                    def sync_dp_slider():
                        st.session_state.dp_epsilon_slider = st.session_state.dp_epsilon_number
                    slider_col, number_col = st.columns(2)
                    slider_col.slider("Release epsilon", min_value=0.01, max_value=max_epsilon,
                                      key="dp_epsilon_slider", step=min(0.01, max_epsilon), on_change=sync_dp_number)
                    number_col.number_input("Epsilon (numeric)", min_value=0.01, max_value=max_epsilon,
                                            key="dp_epsilon_number", on_change=sync_dp_slider)
                else:
                    st.session_state.dp_epsilon_number = 0.01
                    st.info("The remaining budget supports one final release at the minimum epsilon of 0.01.")
                if st.button("Release protected means"):
                    try:
                        from adaptive_dp import AdaptiveDifferentialPrivacy
                        release_epsilon = 0.01 if max_epsilon <= 0.01 else float(st.session_state.dp_epsilon_number)
                        if release_epsilon > remaining:
                            raise ValueError("Release epsilon exceeds the remaining session budget.")
                        dp = AdaptiveDifferentialPrivacy(release_epsilon)
                        source = result["synthetic"]
                        released = dp.privatize_means(source, bounds)
                        budget_snapshot = privacy_budget.consume(sum(item["epsilon"] for item in released.values()))
                        result["dp_statistics"] = released
                        st.session_state.dp_releases.append(released)
                        st.session_state.dp_total = budget_snapshot["total"]
                        st.session_state.dp_spent = budget_snapshot["spent"]
                        st.session_state.pipeline_result = result
                        comparison = pd.DataFrame.from_dict(released, orient="index")
                        comparison.insert(0, "Pre-noise mean (local comparison)",
                                          [pd.to_numeric(source[col], errors="coerce").fillna(sum(bounds[col]) / 2.0).clip(*bounds[col]).mean() for col in released])
                        st.dataframe(comparison, use_container_width=True)
                        st.bar_chart(comparison[["Pre-noise mean (local comparison)", "mean"]])
                        st.warning("The pre-noise comparison is not differentially private. Do not share it when relying on the DP guarantee.")
                        st.success(f"Cumulative budget spent: {st.session_state.dp_spent:.3g} / {budget_total:.3g} ε")
                        st.session_state.activity.insert(0, {"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "event": "Bounded mean release", "rows": len(released)})
                    except ValueError as exc:
                        st.error(str(exc))
        st.caption("The formal guarantee applies only to each bounded mean under fixed-size row-level replacement adjacency and public bounds. Synthetic generation and the whole workflow are not covered.")
        next_step_button("Continue to Homomorphic Encryption", "Homomorphic Encryption", "dp_next_he")

elif page == "Homomorphic Encryption":
    hero("Homomorphic encryption", "Encrypt numeric vectors with TenSEAL CKKS and compute supported aggregates on ciphertexts.")
    result = st.session_state.pipeline_result
    available = importlib.util.find_spec("tenseal") is not None
    current_encryption = result["encryption"] if result else {}
    context_ready = current_encryption.get("status") in {"context_ready", "encrypted"}
    status_cols = st.columns(3)
    status_cols[0].metric("TenSEAL", "Available" if available else "Unavailable")
    status_cols[1].metric("Public context", "Ready" if context_ready else "Not created")
    status_cols[2].metric("Secret context", "Protected local" if context_ready else "Not loaded")
    if not available:
        st.info("CKKS is unavailable because TenSEAL is not installed. No encryption is simulated. Install the requirements in a compatible 64-bit Python environment to enable it.")
    if not result:
        st.warning("Run the pipeline first.")
    else:
        numeric = result["synthetic"].select_dtypes(include="number").columns.tolist()
        run_dir = Path(result["run_dir"])
        from ckks_key_store import CKKSKeyStore
        key_store = CKKSKeyStore()
        key_id = current_encryption.get("key_id")
        try:
            key_id = key_id or key_store.active_key_id()
            public, _ = key_store.key_paths(key_id)
            if context_ready:
                key_store.load_public_context(key_id)
        except (RuntimeError, OSError, ValueError):
            key_id = None
            public = None
        if available and not key_id:
            st.error("No valid active CKKS key pair is configured. Create and explicitly activate one with `python rotate_encryption_keys.py --activate` from EHR_MODULE\\utils.")
        enc = st.multiselect("Numeric columns to encrypt", numeric, key="he_columns")
        create_context = st.button("Load Active CKKS Key", type="primary", disabled=not available or context_ready or not key_id)
        if create_context:
            try:
                key_store.load_public_context(key_id)
                result["encryption"] = {"enabled": False, "columns": [], "records": [],
                    "public_context": str(public), "key_id": key_id, "status": "context_ready"}
                st.session_state.pipeline_result = result
                st.session_state.activity.insert(0, {"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "event": "Active CKKS key loaded", "rows": 0})
                st.success("Active CKKS public context loaded. The secret context remains in protected local storage.")
                st.rerun()
            except (RuntimeError, ValueError, OSError):
                st.error("The active CKKS key could not be loaded. Verify the key-store ACLs and key-pair compatibility.")
        current_encryption = result["encryption"]
        context_ready = current_encryption.get("status") in {"context_ready", "encrypted"}
        if context_ready and not current_encryption["enabled"]:
            if st.button("Encrypt Dataset", type="primary", disabled=not available or not enc):
                try:
                    from homomorphic_encryption import HomomorphicEncryptor
                    with st.spinner("Encrypting selected numeric fields…"):
                        encryptor = HomomorphicEncryptor.from_active_public_context(key_id)
                        records = encryptor.encrypt_dataframe(result["synthetic"], enc, run_dir / "encrypted", "patient_id")
                    result["encryption"] = {"enabled": True, "columns": enc, "records": records,
                        "public_context": str(public), "key_id": key_id, "status": "encrypted"}
                    st.session_state.pipeline_result = result
                    st.session_state.activity.insert(0, {"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "event": "CKKS encryption completed", "rows": len(records)})
                    st.success(f"Encrypted {len(records)} records. Secret context remains local and is excluded from downloads.")
                    st.rerun()
                except (RuntimeError, ValueError, OSError, PermissionError):
                    st.error("Encryption could not be completed. Check the generated local context, selected numeric fields, and TenSEAL installation.")
        enc_result = result["encryption"]
        if enc_result["enabled"]:
            st.write(f"Encrypted records: {len(enc_result['records'])}; columns: {', '.join(enc_result['columns'])}")
            st.caption("Ciphertext operations: addition and public scalar multiplication. Final means are decrypted only in the authorized researcher workspace. Secret context files are never included in downloads.")
            st.caption("Plaintext work still occurs before encryption, during input preparation, and after authorized decryption.")
            if not enc_result.get("aggregate_ciphertext") and st.button("Run Encrypted Aggregation", type="primary"):
                try:
                    from homomorphic_encryption import HomomorphicEncryptor
                    public_context = key_store.load_public_context(enc_result["key_id"])
                    with st.spinner("Adding ciphertext vectors and scaling to a mean…"):
                        ciphertext = HomomorphicEncryptor.compute_encrypted_mean(enc_result["records"], public_context)
                    enc_result["aggregate_ciphertext"] = ciphertext
                    result["encryption"] = enc_result
                    st.session_state.pipeline_result = result
                    st.session_state.activity.insert(0, {"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "event": "CKKS ciphertext mean computed", "rows": len(enc_result["records"])})
                    st.success("Ciphertext mean computed. No plaintext result was produced on this page.")
                    st.rerun()
                except (RuntimeError, ValueError, OSError):
                    st.error("Encrypted aggregation failed. Check the CKKS context and encrypted records.")
            elif enc_result.get("aggregate_ciphertext"):
                st.success(f"Encrypted mean is ready for {len(enc_result['columns'])} fields. It remains ciphertext until authorized decryption.")
        else:
            if available:
                st.info("Load the active CKKS public context, select numeric fields, then encrypt the dataset. Context loading alone does not claim that data is encrypted.")
        if enc_result["enabled"]:
            next_step_button("Continue to Researcher Workspace", "Researcher Workspace", "he_next_research")

elif page == "Researcher Workspace":
    hero("Researcher workspace", "Explore generated data and run explicitly authorized operations on encrypted records.")
    result = st.session_state.pipeline_result
    if not result:
        st.warning("Complete the anonymization workflow first.")
    else:
        synthetic = result["synthetic"]
        st.subheader("Plaintext analysis of generated synthetic records")
        st.caption("These summaries use ordinary local pandas calculations, not ciphertext operations.")
        if st.button("Run Researcher Analysis", type="primary"):
            with st.spinner("Summarizing generated records…"):
                st.session_state.research_summary = analyze_dataset(synthetic)
        summary = st.session_state.research_summary
        if summary:
            st.metric("Synthetic records", summary["records"])
            if summary["numeric"]:
                st.write("Numeric summary")
                st.dataframe(pd.DataFrame(summary["numeric"]).T, use_container_width=True)
            if summary["categorical"]:
                st.write("Categorical top frequencies")
                st.dataframe(pd.DataFrame({k: pd.Series(v) for k, v in summary["categorical"].items()}), use_container_width=True)
            numeric_summary = pd.DataFrame(summary["numeric"]).T if summary["numeric"] else pd.DataFrame()
            if not numeric_summary.empty and "mean" in numeric_summary.columns:
                st.bar_chart(numeric_summary[["mean"]])
        enc_result = result["encryption"]
        if not enc_result["enabled"]:
            st.info("No encrypted records are available. Create CKKS outputs on the Homomorphic Encryption page to enable ciphertext analysis.")
        else:
            st.subheader("Ciphertext operations and authorized decryption")
            st.write(f"Encrypted records available: {len(enc_result['records'])}; encrypted fields: {', '.join(enc_result['columns'])}")
            password = st.text_input("Researcher authorization password", type="password")
            configured = os.environ.get("EHR_RESEARCHER_PASSWORD")
            allowed = verify_researcher_password(password, configured)
            if not configured:
                st.info("Decryption is disabled until EHR_RESEARCHER_PASSWORD is configured in the environment.")
            if allowed:
                try:
                    researcher = UltimateResearcher(enc_result["public_context"], key_id=enc_result["key_id"])
                    researcher.load_patients(Path(enc_result["records"][0]).parent)
                    st.write(f"Authorized local context; {len(researcher.list_patients())} encrypted records available.")
                    st.dataframe(pd.DataFrame(researcher.list_patients()), hide_index=True, use_container_width=True)
                    if enc_result.get("aggregate_ciphertext") and st.button("Authorize Decryption"):
                        aggregate = {"ciphertext": enc_result["aggregate_ciphertext"],
                                     "columns": enc_result["columns"], "records": len(enc_result["records"]),
                                     "computation": "CKKS ciphertext addition and scalar multiplication"}
                        means = researcher.decrypt_homomorphic_mean(aggregate)
                        st.write("The previously computed CKKS ciphertext mean was decrypted with the authorized local secret context.")
                        st.dataframe(pd.DataFrame([means]), hide_index=True, use_container_width=True)
                    elif not enc_result.get("aggregate_ciphertext"):
                        st.info("Run Encrypted Aggregation on the Homomorphic Encryption page before requesting decryption.")
                except (RuntimeError, ValueError, PermissionError, OSError):
                    st.error("The encrypted aggregate could not be computed or decrypted. Check the local contexts and encrypted records.")
        next_step_button("Continue to Reports and Exports", "Reports and Exports", "research_next_exports")

elif page == "Reports and Exports":
    hero("Reports and exports", "Download validation and processing summaries, protected tables, and supported encrypted outputs.")
    frame = st.session_state.input_frame
    result = st.session_state.pipeline_result
    if frame is not None:
        validation = validate_dataframe(frame)
        detection = PHIDetector().scan_dataframe(frame)
        st.subheader("Dataset reports")
        left, right = st.columns(2)
        left.download_button("Download validation report", json.dumps(validation, indent=2).encode(), "validation_report.json", "application/json")
        phi_report = {"has_phi": detection["has_phi"], "phi_columns": detection["columns"], "limitations": detection["limitations"]}
        right.download_button("Download PHI detection report", json.dumps(phi_report, indent=2).encode(), "phi_detection_report.json", "application/json")
    if not result:
        if frame is None:
            st.warning("Upload a dataset to prepare validation and PHI reports.")
        else:
            st.info("Anonymized and synthetic exports become available after processing.")
    else:
        st.subheader("Protected datasets and processing reports")
        st.download_button("Download de-identified CSV", csv_bytes(result["deidentified"]), "deidentified.csv", "text/csv")
        st.download_button("Download synthetic CSV", csv_bytes(result["synthetic"]), "synthetic.csv", "text/csv")
        st.download_button("Download processing report", report_text(result), "privacy_report.txt", "text/plain")
        if result.get("dp_statistics"):
            st.download_button("Download DP statistics", pd.DataFrame.from_dict(result["dp_statistics"], orient="index").to_csv().encode(), "dp_statistics.csv", "text/csv")
        enc = result["encryption"]
        if enc["enabled"]:
            st.download_button("Download public context", Path(enc["public_context"]).read_bytes(), "context.public", "application/octet-stream")
            st.download_button("Download encrypted records", encrypted_archive(result), "encrypted_records.zip", "application/zip")
            st.caption("The secret context is excluded from downloads.")
        summary = analyze_dataset(result["synthetic"])
        research_report = {"analysis_mode": "plaintext analysis of generated synthetic dataset",
                           "records": summary["records"], "columns": summary["columns"],
                           "numeric_summary": summary["numeric"],
                           "categorical_fields": {key: {"distinct_categories_reported": len(values)} for key, values in summary["categorical"].items()},
                           "homomorphic": {"enabled": enc["enabled"], "columns": enc["columns"], "record_count": len(enc["records"]),
                                           "operation": "ciphertext addition and scalar multiplication; authorized decryption required" if enc["enabled"] else "not run"}}
        st.download_button("Download researcher analysis report", json.dumps(research_report, indent=2, default=str).encode(), "researcher_report.json", "application/json")

elif page == "Settings / About":
    hero("Settings and about", "Local runtime details, privacy boundaries, and safe configuration for the research prototype.")
    frame = st.session_state.input_frame
    result = st.session_state.pipeline_result
    s1, s2, s3 = st.columns(3)
    s1.metric("Dataset in session", "Loaded" if frame is not None else "None")
    s2.metric("TenSEAL", "Available" if importlib.util.find_spec("tenseal") else "Unavailable")
    s3.metric("Researcher password", "Configured" if os.environ.get("EHR_RESEARCHER_PASSWORD") else "Not configured")
    st.subheader("Current workspace")
    st.write({"Input filename": st.session_state.upload_info["name"] if st.session_state.upload_info else None,
              "Records": len(frame) if frame is not None else 0,
              "Processed run": bool(result),
              "DP budget total": st.session_state.dp_total,
              "DP budget spent": st.session_state.dp_spent,
              "DP ledger scope": "Persistent local SQLite ledger; shared by this local installation and preserved across reloads/restarts."})
    st.markdown('<div class="note">This academic prototype does not provide production authentication, secure deletion, formal end-to-end differential privacy, or a compliance guarantee. Use synthetic data only.</div>', unsafe_allow_html=True)
