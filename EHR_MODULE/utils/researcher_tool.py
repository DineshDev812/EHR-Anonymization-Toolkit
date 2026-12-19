"""Authorized researcher operations for CKKS encrypted aggregates and records."""
from __future__ import annotations

import argparse
from pathlib import Path
import json
import hashlib
import hmac
import pandas as pd

from homomorphic_encryption import HomomorphicEncryptor


def verify_researcher_password(candidate: str, configured: str | None) -> bool:
    """Compare a locally configured researcher password without plain equality."""
    if not candidate or not configured:
        return False
    return hmac.compare_digest(hashlib.sha256(candidate.encode()).digest(),
                               hashlib.sha256(configured.encode()).digest())


def analyze_dataset(frame: pd.DataFrame) -> dict:
    """Summarize a dataset while excluding direct identifier-like columns."""
    from synthetic_generator import DIRECT_IDENTIFIER, ID_COLUMN
    safe = frame[[c for c in frame.columns if not DIRECT_IDENTIFIER.search(str(c))
                  and not ID_COLUMN.match(str(c))]]
    numeric = safe.select_dtypes(include="number")
    categorical = safe.select_dtypes(exclude="number")
    return {"records": len(frame), "columns": len(frame.columns),
            "numeric": numeric.describe().T.to_dict(orient="index"),
            "categorical": {str(c): categorical[c].value_counts(dropna=False).head(10).to_dict()
                            for c in categorical.columns}}


class UltimateResearcher:
    def __init__(self, context_file: str | Path, secret_context_file: str | Path | None = None,
                 *, key_id: str | None = None):
        self.context_path = Path(context_file)
        self.context = HomomorphicEncryptor.load_context(self.context_path)
        if self.context.has_secret_key():
            raise PermissionError("Researcher operations must use a public-only context.")
        if secret_context_file and key_id:
            raise ValueError("Choose either a protected key-store identifier or a legacy secret path.")
        if key_id:
            from ckks_key_store import CKKSKeyStore
            self.secret_context = CKKSKeyStore().load_secret_context(key_id)
        else:
            self.secret_context = (HomomorphicEncryptor.load_context(secret_context_file)
                                   if secret_context_file else self.context)
        self.has_secret = bool(self.secret_context.has_secret_key())
        self.files: list[str] = []
        self.columns: list[str] = []

    def load_patients(self, encrypted_dir="he_encrypted_data"):
        folder = Path(encrypted_dir)
        self.files = sorted(str(p) for p in folder.glob("*.json")) if folder.is_dir() else []
        if self.files:
            self.columns = HomomorphicEncryptor.load_record(self.files[0]).get("encrypted_columns", [])
        return bool(self.files)

    def list_patients(self):
        return [{"record": Path(p).stem, "encrypted_columns": HomomorphicEncryptor.load_record(p).get("encrypted_columns", [])}
                for p in self.files]

    def decrypt_one(self, patient_file):
        if not self.has_secret:
            raise PermissionError("The loaded context does not contain an authorized secret key.")
        return HomomorphicEncryptor.decrypt_record(patient_file, self.secret_context)

    def homomorphic_mean(self):
        if not self.files:
            raise ValueError("No encrypted records are loaded.")
        ciphertext = HomomorphicEncryptor.compute_encrypted_mean(self.files, self.context)
        return {"ciphertext": ciphertext, "columns": self.columns,
                "records": len(self.files), "computation": "CKKS ciphertext addition and scalar multiplication"}

    def decrypt_homomorphic_mean(self, result):
        if not self.has_secret:
            raise PermissionError("A secret key is required to decrypt the aggregate.")
        vals = HomomorphicEncryptor.decrypt_vector(result["ciphertext"], self.secret_context)
        return dict(zip(result["columns"], vals))

    def compute_stats(self):
        """Explicitly decrypted analysis; distinct from homomorphic computation."""
        if not self.has_secret:
            raise PermissionError("A secret context is required for decrypted analysis.")
        rows = [self.decrypt_one(p) for p in self.files]
        return pd.DataFrame(rows).describe().to_dict()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", required=True)
    parser.add_argument("--dir", default="encrypted")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--stats", action="store_true")
    parser.add_argument("--homomorphic-mean", action="store_true")
    parser.add_argument("--decrypt", help="Protected record file; plaintext is printed only for explicit requests")
    args = parser.parse_args()
    researcher = UltimateResearcher(args.context)
    if not researcher.load_patients(args.dir):
        parser.error("No encrypted records were found.")
    if args.list:
        print(json.dumps(researcher.list_patients(), indent=2))
    elif args.homomorphic_mean:
        result = researcher.homomorphic_mean()
        print(json.dumps({"columns": result["columns"], "records": result["records"], "computation": result["computation"]}, indent=2))
        if researcher.has_secret:
            print(json.dumps(researcher.decrypt_homomorphic_mean(result), indent=2))
    elif args.stats:
        print(json.dumps({"mode": "decrypted plaintext analysis", "stats": researcher.compute_stats()}, indent=2))
    elif args.decrypt:
        print(json.dumps(researcher.decrypt_one(args.decrypt), indent=2))
    else:
        parser.error("Choose --list, --stats, --homomorphic-mean, or --decrypt.")


if __name__ == "__main__":
    main()
