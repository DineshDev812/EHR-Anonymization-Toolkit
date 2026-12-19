"""Conservative, pattern-based PHI detection and de-identification helpers."""
from __future__ import annotations

import re
import hashlib
import hmac
from typing import Any

import pandas as pd


PHI_COLUMN_HINTS = {
    "name": "name", "patient_name": "name", "first_name": "name", "last_name": "name",
    "phone": "phone", "telephone": "phone", "mobile": "phone",
    "email": "email", "ssn": "ssn", "social_security": "ssn",
    "mrn": "mrn", "medical_record": "mrn", "patient_id": "patient_id",
    "dob": "date_of_birth", "birth_date": "date_of_birth", "date_of_birth": "date_of_birth",
    "address": "address", "street": "address", "zip": "zip_code", "postal": "zip_code",
}
PATTERNS = {
    "name": re.compile(r"\b[A-Z][a-z]{1,30}(?:\s+[A-Z][a-z]{1,30}){1,2}\b"),
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "phone": re.compile(r"(?<!\d)(?:\+?1[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]?\d{4}(?!\d)"),
    "email": re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I),
    "mrn": re.compile(r"\b(?:MRN|medical\s*record(?:\s*(?:number|no))?)[ :#-]*[A-Z0-9-]{4,}\b", re.I),
    "date": re.compile(r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})\b"),
    "address": re.compile(r"\b\d{1,6}\s+[\w.'-]+(?:\s+[\w.'-]+){0,3}\s+(?:street|st|avenue|ave|road|rd|boulevard|blvd|drive|dr|lane|ln)\b", re.I),
    "zip_code": re.compile(r"(?<!\d)\d{5}(?:-\d{4})?(?!\d)"),
}


def _kind_for_column(column: str) -> str | None:
    key = re.sub(r"[^a-z0-9]", "_", str(column).lower())
    for hint, kind in PHI_COLUMN_HINTS.items():
        if hint in key:
            return kind
    return None


class PHIDetector:
    """Detect likely PHI without ever returning matched source values."""

    def scan_dataframe(self, df: pd.DataFrame, selected_columns: list[str] | None = None) -> dict[str, Any]:
        columns = list(df.columns)
        if selected_columns is not None:
            unknown = set(selected_columns) - set(columns)
            if unknown:
                raise ValueError("Selected PHI columns are not present in the dataset.")
        summary: dict[str, dict[str, Any]] = {}
        for col in columns:
            if selected_columns is not None and col not in selected_columns:
                continue
            hint = _kind_for_column(col)
            rows = 0
            methods: set[str] = set()
            for val in df[col].dropna():
                text = str(val)
                matches = [kind for kind, pattern in PATTERNS.items() if pattern.search(text)]
                if matches or hint:
                    rows += 1
                    methods.update("column_name" if hint else "regex" for _ in [0])
                    if hint:
                        methods.add("column_name")
                    methods.update(matches)
            if rows or hint:
                summary[str(col)] = {"kind": hint or next((k for k in PATTERNS if k in methods), "possible_identifier"),
                                     "rows_flagged": rows, "method": sorted(methods) or ["column_name"],
                                     "confidence": "high" if hint else "pattern_match"}
        return {"has_phi": bool(summary), "phi_columns": list(summary), "columns": summary,
                "limitations": "Pattern-based screening can miss identifiers and produce false positives; review results before release."}

    def scan_file(self, filepath: str) -> dict[str, Any]:
        try:
            df = pd.read_csv(filepath, nrows=100_001)
        except Exception as exc:
            raise ValueError("Could not read the supplied CSV file.") from exc
        return self.scan_dataframe(df)

    def redact_phi(self, text: str) -> str:
        result = str(text)
        for pattern in PATTERNS.values():
            result = pattern.sub("[REDACTED]", result)
        return result

    def deidentify_dataframe(self, df: pd.DataFrame, selected_columns: list[str] | None = None,
                             patient_id_column: str | None = None, secret: bytes | None = None,
                             shift_dates: bool = False, generalize_age: bool = False) -> tuple[pd.DataFrame, dict[str, Any]]:
        report = self.scan_dataframe(df, selected_columns)
        protected = df.copy(deep=True)
        drop_columns: list[str] = []
        for col in list(protected.columns):
            hint = _kind_for_column(col)
            selected = selected_columns is not None and col in selected_columns
            kind = hint or report["columns"].get(str(col), {}).get("kind")
            if col == patient_id_column:
                continue
            direct_identifier = {"name", "phone", "email", "ssn", "mrn", "address", "date_of_birth", "zip_code", "patient_id"}
            shiftable_date = hint == "date_of_birth" and shift_dates
            if (hint in direct_identifier and not shiftable_date) or (selected and not hint):
                drop_columns.append(col)
                continue
            if (selected or kind in direct_identifier) and not shiftable_date:
                # Scrub mixed/free-text fields without returning source values.
                protected[col] = protected[col].map(lambda x: self.redact_phi(x) if pd.notna(x) else x)
        if patient_id_column and patient_id_column in protected:
            key = secret or __import__("secrets").token_bytes(32)
            ids: dict[str, str] = {}
            def pseudonym(value: Any) -> str:
                raw = str(value)
                if raw not in ids:
                    ids[raw] = "PT-" + hmac.new(key, raw.encode("utf-8"), hashlib.sha256).hexdigest()[:16].upper()
                return ids[raw]
            protected[patient_id_column] = protected[patient_id_column].map(lambda x: pseudonym(x) if pd.notna(x) else pd.NA)
        protected = protected.drop(columns=drop_columns)
        if shift_dates:
            for col in protected.columns:
                if "date" in str(col).lower() or "dob" in str(col).lower():
                    dates = pd.to_datetime(protected[col], errors="coerce")
                    protected[col] = dates.map(lambda x: x + pd.Timedelta(days=17) if pd.notna(x) else pd.NA)
        if generalize_age:
            for col in protected.columns:
                if "age" in str(col).lower():
                    vals = pd.to_numeric(protected[col], errors="coerce")
                    protected[col] = vals.map(lambda x: f"{int(x)//10*10}-{int(x)//10*10+9}" if pd.notna(x) else pd.NA)
        return protected, {"detection": report, "removed_columns": drop_columns,
                           "protected_columns": list(dict.fromkeys(drop_columns + report["phi_columns"]))}

    def get_report(self, filepath: str) -> str:
        result = self.scan_file(filepath)
        lines = ["PHI detection summary", f"Potential PHI detected: {'yes' if result['has_phi'] else 'no'}"]
        for col, item in result["columns"].items():
            lines.append(f"{col}: {item['kind']} ({item['rows_flagged']} rows; {', '.join(item['method'])})")
        lines.append(result["limitations"])
        return "\n".join(lines)
