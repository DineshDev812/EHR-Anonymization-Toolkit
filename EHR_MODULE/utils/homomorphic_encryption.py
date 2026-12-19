"""CKKS helpers. TenSEAL is optional at import time and required to encrypt."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any

import pandas as pd

try:
    import tenseal as ts
except ImportError:  # permits the rest of the prototype to run without HE
    ts = None


def _require_tenseal():
    if ts is None:
        raise RuntimeError("TenSEAL is not installed. Install a compatible TenSEAL build to use CKKS encryption.")


class HomomorphicEncryptor:
    def __init__(self, poly_modulus_degree: int = 8192, scale: float = 2**40, context=None):
        _require_tenseal()
        self.context = context or ts.context(ts.SCHEME_TYPE.CKKS, poly_modulus_degree=poly_modulus_degree,
                                             coeff_mod_bit_sizes=[60, 40, 40, 60])
        if context is None:
            self.context.global_scale = scale
            self.context.generate_galois_keys()
        self.has_secret_key = bool(self.context.has_secret_key())
        self.secret_key = self.context.secret_key() if self.has_secret_key else None

    @classmethod
    def from_secret_context(cls, path: str | Path) -> "HomomorphicEncryptor":
        """Create an encryptor using a previously generated local secret context."""
        _require_tenseal()
        context = ts.context_from(Path(path).read_bytes())
        if not context.has_secret_key():
            raise PermissionError("The local encryption context does not contain a secret key.")
        return cls(context=context)

    @classmethod
    def from_active_public_context(cls, key_id: str | None = None) -> "HomomorphicEncryptor":
        """Load the active public context; this encryptor cannot decrypt."""
        from ckks_key_store import CKKSKeyStore
        return cls(context=CKKSKeyStore().load_public_context(key_id))

    def encrypt_vector(self, values: list[float]) -> bytes:
        if not values:
            raise ValueError("Cannot encrypt an empty vector.")
        return ts.ckks_vector(self.context, values).serialize()

    def encrypt_dataframe(self, df: pd.DataFrame, columns: list[str], output_dir: str | Path,
                          patient_id_column: str | None = None) -> list[str]:
        if not columns or any(c not in df for c in columns):
            raise ValueError("Choose existing numeric columns to encrypt.")
        if any(not pd.api.types.is_numeric_dtype(df[c]) for c in columns):
            raise ValueError("Only numeric columns can be encrypted.")
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        files = []
        for index, row in df.iterrows():
            values = pd.to_numeric(row[columns], errors="coerce")
            # Fixed vector shape is required for coordinate-wise HE aggregates.
            if values.isna().any():
                continue
            record = {"encrypted_vector": base64.b64encode(self.encrypt_vector(values.astype(float).tolist())).decode("ascii"),
                      "encrypted_columns": list(columns), "vector_length": len(columns), "record_number": len(files) + 1}
            # Never persist original IDs or unencrypted row metadata.
            filename = out / f"record_{len(files)+1:06d}.json"
            filename.write_text(json.dumps(record), encoding="utf-8")
            files.append(str(filename))
        if not files:
            raise ValueError("No rows had complete numeric values in every selected encryption column.")
        return files

    def save_context(self, public_path: str | Path, secret_path: str | Path):
        public_path, secret_path = Path(public_path), Path(secret_path)
        public_path.parent.mkdir(parents=True, exist_ok=True)
        secret_path.parent.mkdir(parents=True, exist_ok=True)
        public = self.context.copy()
        public.make_context_public()
        public_path.write_bytes(public.serialize(save_secret_key=False))
        secret_path.write_bytes(self.context.serialize(save_secret_key=True))
        try:
            os.chmod(secret_path, 0o600)
        except OSError:
            pass

    @staticmethod
    def load_context(path: str | Path):
        _require_tenseal()
        try:
            return ts.context_from(Path(path).read_bytes())
        except (OSError, RuntimeError, ValueError) as exc:
            raise RuntimeError("CKKS context is missing, invalid, or incompatible with this TenSEAL runtime.") from exc

    @staticmethod
    def load_record(path: str | Path) -> dict[str, Any]:
        return json.loads(Path(path).read_text(encoding="utf-8"))

    @staticmethod
    def compute_encrypted_mean(record_paths: list[str | Path], public_context) -> bytes:
        """Return a ciphertext containing the per-coordinate mean; no decryption occurs here."""
        if not record_paths:
            raise ValueError("At least one encrypted record is required.")
        records = [HomomorphicEncryptor.load_record(p) for p in record_paths]
        columns = records[0]["encrypted_columns"]
        total = ts.ckks_vector_from(public_context, base64.b64decode(records[0]["encrypted_vector"]))
        for record in records[1:]:
            if record["encrypted_columns"] != columns:
                raise ValueError("Encrypted records must contain the same ordered columns.")
            total += ts.ckks_vector_from(public_context, base64.b64decode(record["encrypted_vector"]))
        return (total * (1.0 / len(records))).serialize()

    @staticmethod
    def decrypt_vector(serialized: bytes, secret_context) -> list[float]:
        if not secret_context.has_secret_key():
            raise PermissionError("A secret context is required for decryption.")
        return ts.ckks_vector_from(secret_context, serialized).decrypt()

    @staticmethod
    def decrypt_record(record_path: str | Path, secret_context) -> dict[str, float]:
        if not secret_context.has_secret_key():
            raise PermissionError("A secret context is required for decryption.")
        record = HomomorphicEncryptor.load_record(record_path)
        values = HomomorphicEncryptor.decrypt_vector(base64.b64decode(record["encrypted_vector"]), secret_context)
        return dict(zip(record["encrypted_columns"], values))
