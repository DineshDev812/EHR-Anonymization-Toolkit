"""Structured end-to-end CSV processing pipeline used by the CLI and UI."""
from __future__ import annotations

import argparse
from io import BytesIO
import csv
from io import StringIO
from pathlib import Path
import json
import pandas as pd

from phi_detector import PHIDetector
from synthetic_generator import APPFLSyntheticGenerator
from adaptive_dp import AdaptiveDifferentialPrivacy
from homomorphic_encryption import HomomorphicEncryptor
from ckks_key_store import CKKSKeyStore

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_ROWS = 250_000


def validate_dataframe(df: pd.DataFrame) -> dict:
    if not isinstance(df, pd.DataFrame):
        raise ValueError("Input must be a CSV dataset.")
    if df.empty:
        raise ValueError("The CSV contains no data rows.")
    if df.shape[0] > MAX_ROWS or df.shape[1] > 500:
        raise ValueError(f"Dataset exceeds the prototype limit ({MAX_ROWS} rows, 500 columns).")
    if not len(df.columns) or any(not str(c).strip() for c in df.columns):
        raise ValueError("Every CSV column must have a non-empty name.")
    if df.columns.duplicated().any():
        raise ValueError("The CSV contains duplicate column names.")
    if all(df[c].isna().all() for c in df.columns):
        raise ValueError("The CSV contains no usable values.")
    invalid_types = {}
    for col in df.select_dtypes(include=["object", "string"]).columns:
        values = df[col].dropna()
        if len(values) > 0:
            numeric_share = pd.to_numeric(values, errors="coerce").notna().mean()
            if 0 < numeric_share < 1:
                invalid_types[str(col)] = int(pd.to_numeric(values, errors="coerce").isna().sum())
    return {"rows": len(df), "columns": len(df.columns), "missing_cells": int(df.isna().sum().sum()),
            "duplicate_rows": int(df.duplicated().sum()),
            "mixed_type_values": invalid_types,
            "column_types": {str(c): str(df[c].dtype) for c in df.columns}}


def read_csv_upload(payload: bytes, filename: str = "upload.csv") -> pd.DataFrame:
    if not filename.lower().endswith(".csv"):
        raise ValueError("Upload a CSV file.")
    if not payload or len(payload) > MAX_UPLOAD_BYTES:
        raise ValueError("CSV is empty or exceeds the 20 MB upload limit.")
    try:
        decoded = payload.decode("utf-8-sig")
        headers = next(csv.reader(StringIO(decoded), strict=True))
    except Exception as exc:
        raise ValueError("CSV could not be parsed. Check its encoding, quoting, and column headers.") from exc
    if len(headers) != len(set(headers)):
        raise ValueError("The CSV contains duplicate column names.")
    try:
        frame = pd.read_csv(BytesIO(payload), on_bad_lines="error")
    except Exception as exc:
        raise ValueError("CSV could not be parsed. Check its delimiter, quoting, and column headers.") from exc
    validate_dataframe(frame)
    return frame


def run_pipeline(df: pd.DataFrame, *, epsilon: float = 1.0, synthetic_count: int = 100,
                 random_seed: int | None = 42, phi_columns: list[str] | None = None,
                 patient_id_column: str | None = None, encrypt_columns: list[str] | None = None,
                 dp_bounds: dict[str, tuple[float, float]] | None = None,
                 output_dir: str | Path | None = None, shift_dates: bool = False,
                 generalize_age: bool = False, key_store: CKKSKeyStore | None = None) -> dict:
    """Run required stages in order. HE is attempted only when explicitly selected."""
    validation = validate_dataframe(df)
    detector = PHIDetector()
    detection = detector.scan_dataframe(df)
    deidentified, deid_report = detector.deidentify_dataframe(
        df, selected_columns=phi_columns, patient_id_column=patient_id_column,
        shift_dates=shift_dates, generalize_age=generalize_age)
    generator = APPFLSyntheticGenerator(epsilon=epsilon, random_seed=random_seed)
    generator.learn_from_real_data(deidentified)
    synthetic = generator.generate_synthetic_data(synthetic_count)
    dp_results = None
    if dp_bounds:
        dp = AdaptiveDifferentialPrivacy(epsilon=epsilon, seed=random_seed)
        dp_results = dp.privatize_means(synthetic, dp_bounds)
    encrypted_files: list[str] = []
    context_public = None
    key_id = None
    if encrypt_columns:
        if output_dir is None:
            raise ValueError("An output directory is required for encryption artifacts.")
        key_store = key_store or CKKSKeyStore()
        key_id = key_store.active_key_id()
        encryptor = HomomorphicEncryptor(context=key_store.load_public_context(key_id))
        encrypted_files = encryptor.encrypt_dataframe(synthetic, encrypt_columns,
            Path(output_dir) / "encrypted", patient_id_column="patient_id")
        context_public, _ = key_store.key_paths(key_id)
    return {"validation": validation, "phi_detection": detection, "deidentification": deid_report,
            "deidentified": deidentified, "synthetic": synthetic, "dp_statistics": dp_results,
            "privacy_note": "Marginal resampling is experimental and has no formal DP guarantee. Only privatize_means with predeclared public bounds has a Laplace DP guarantee.",
            "encryption": {"enabled": bool(encrypt_columns), "columns": encrypt_columns or [],
                           "records": encrypted_files, "public_context": str(context_public) if context_public else None,
                           "key_id": key_id,
                           "status": "encrypted" if encrypt_columns else "not requested"}}


def main():
    parser = argparse.ArgumentParser(description="Privacy-conscious EHR CSV prototype")
    parser.add_argument("--input", default="sample_patient_data.csv")
    parser.add_argument("--epsilon", type=float, default=1.0)
    parser.add_argument("--patients", type=int, default=100)
    parser.add_argument("--encrypt", nargs="*", default=[])
    parser.add_argument("--output", default="output")
    args = parser.parse_args()
    try:
        frame = read_csv_upload(Path(args.input).read_bytes(), Path(args.input).name)
        result = run_pipeline(frame, epsilon=args.epsilon, synthetic_count=args.patients,
                              encrypt_columns=args.encrypt, output_dir=args.output)
        out = Path(args.output)
        out.mkdir(parents=True, exist_ok=True)
        result["deidentified"].to_csv(out / "deidentified.csv", index=False)
        result["synthetic"].to_csv(out / "synthetic.csv", index=False)
        print(json.dumps({k: v for k, v in result.items() if k not in {"deidentified", "synthetic"}}, indent=2, default=str))
    except (ValueError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
