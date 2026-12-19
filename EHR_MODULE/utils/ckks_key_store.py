"""Versioned CKKS key storage outside synced project folders (Windows only)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any

try:
    import tenseal as ts
except ImportError:  # pragma: no cover - optional dependency
    ts = None


_KEY_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
_PS_ACL = r"""
$ErrorActionPreference = 'Stop'
$a = Get-Acl -LiteralPath $env:EHR_CKKS_ACL_PATH
$entries = @($a.Access | ForEach-Object { [pscustomobject]@{
  Identity=$_.IdentityReference.Value; Rights=$_.FileSystemRights.ToString();
  Type=$_.AccessControlType.ToString(); Inherited=$_.IsInherited
} })
[pscustomobject]@{ Owner=$a.Owner; Access=$entries } | ConvertTo-Json -Compress -Depth 4
"""


def _require_tenseal():
    if ts is None:
        raise RuntimeError("TenSEAL is required. Install the project's requirements to use CKKS.")


def _account_name() -> str:
    result = subprocess.run(["whoami"], check=True, capture_output=True, text=True)
    account = result.stdout.strip()
    if not account or "\\" not in account:
        raise RuntimeError("Could not determine the Windows account for CKKS key ACLs.")
    return account


class CKKSKeyStore:
    """Private, versioned context store. Application startup never creates keys."""

    def __init__(self, root: str | Path | None = None, *, verify_acl: bool = True):
        if os.name != "nt":
            raise RuntimeError("The CKKS key store requires Windows ACL enforcement.")
        local_app_data = os.environ.get("LOCALAPPDATA")
        if root is None and not local_app_data:
            raise RuntimeError("LOCALAPPDATA is unavailable; refusing to store CKKS keys.")
        self.root = Path(root) if root is not None else Path(local_app_data) / "EHR-Anonymization-Toolkit" / "keys"
        self.root = self.root.resolve()
        self.base = self.root.parent
        self.verify_acl_on_load = verify_acl
        self._assert_outside_onedrive()

    def _assert_outside_onedrive(self):
        root = str(self.root).casefold()
        sync_roots = [value for name, value in os.environ.items()
                      if name.casefold().startswith("onedrive") and value]
        for sync_root in sync_roots:
            try:
                if os.path.commonpath([root, str(Path(sync_root).resolve()).casefold()]) == str(Path(sync_root).resolve()).casefold():
                    raise RuntimeError("CKKS key storage resolves inside a OneDrive-synchronized folder.")
            except ValueError:
                continue
        if any(part.casefold().startswith("onedrive") for part in self.root.parts):
            raise RuntimeError("CKKS key storage resolves inside a OneDrive-synchronized folder.")

    def configure_acl(self):
        """Apply explicit DINESH/SYSTEM/Administrators ACLs to the store root."""
        self.root.mkdir(parents=True, exist_ok=True)
        account = _account_name()
        for directory in (self.base, self.root):
            args = ["icacls.exe", str(directory), "/inheritance:r", "/grant:r",
                    f"{account}:(OI)(CI)F", "NT AUTHORITY\\SYSTEM:(OI)(CI)F",
                    "BUILTIN\\Administrators:(OI)(CI)F"]
            result = subprocess.run(args, capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError("Could not restrict CKKS key-store ACLs with icacls.")
            self.verify_acl(directory)
        self.verify_acl()

    def verify_acl(self, path: str | Path | None = None):
        """Verify exact allow entries using Windows Get-Acl and icacls."""
        target = Path(path or self.root).resolve()
        try:
            common = os.path.commonpath([str(self.base), str(target)])
        except ValueError as exc:
            raise RuntimeError("CKKS key path is outside the protected key store.") from exc
        if common.casefold() != str(self.base).casefold():
            raise RuntimeError("CKKS key path is outside the protected key store.")
        env = os.environ.copy()
        env["EHR_CKKS_ACL_PATH"] = str(target)
        shell = shutil.which("pwsh.exe") or shutil.which("powershell.exe")
        if not shell:
            raise RuntimeError("PowerShell is required to verify Windows CKKS ACLs.")
        ps = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", _PS_ACL],
                            env=env, capture_output=True, text=True)
        verify = subprocess.run(["icacls.exe", str(target), "/verify"], capture_output=True, text=True)
        if ps.returncode or verify.returncode:
            raise RuntimeError("Could not verify CKKS key-store permissions with Windows security tools.")
        try:
            info: dict[str, Any] = json.loads(ps.stdout)
            entries = info["Access"]
            if isinstance(entries, dict):
                entries = [entries]
            actual = {str(item["Identity"]).casefold(): item for item in entries}
            expected = {_account_name().casefold(), "nt authority\\system", "builtin\\administrators"}
            if set(actual) != expected:
                raise RuntimeError("CKKS key-store ACL contains unexpected or missing principals.")
            for item in actual.values():
                if item["Type"] != "Allow" or item["Rights"] != "FullControl":
                    raise RuntimeError("CKKS key-store ACL has unexpected rights.")
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise RuntimeError("Could not interpret Windows CKKS ACL verification output.") from exc
        return True

    def _key_dir(self, key_id: str) -> Path:
        if not _KEY_ID.fullmatch(key_id):
            raise ValueError("Invalid CKKS key identifier.")
        path = (self.root / key_id).resolve()
        if path.parent != self.root:
            raise ValueError("CKKS key identifier escapes the protected store.")
        return path

    def key_paths(self, key_id: str) -> tuple[Path, Path]:
        folder = self._key_dir(key_id)
        return folder / "context.public", folder / "context.secret"

    def active_key_id(self) -> str:
        if not self.root.is_dir():
            raise RuntimeError("No valid active CKKS key pair is configured. Run rotate_encryption_keys.py --activate.")
        if self.verify_acl_on_load:
            self.verify_acl()
        pointer = self.root / "active.json"
        try:
            if self.verify_acl_on_load:
                self.verify_acl(self.base)
                self.verify_acl(self.root)
                self.verify_acl(pointer)
            value = json.loads(pointer.read_text(encoding="utf-8"))
            key_id = value["key_id"]
            folder = self._key_dir(key_id)
            if not folder.is_dir():
                raise FileNotFoundError
            if self.verify_acl_on_load:
                self.verify_acl(folder)
            public, secret = self.key_paths(key_id)
            if not public.is_file() or not secret.is_file():
                raise FileNotFoundError
            if self.verify_acl_on_load:
                self.verify_acl(public)
                self.verify_acl(secret)
            return key_id
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
            raise RuntimeError("No valid active CKKS key pair is configured. Run rotate_encryption_keys.py --activate.") from exc

    def load_public_context(self, key_id: str | None = None):
        _require_tenseal()
        selected = key_id or self.active_key_id()
        public, _ = self.key_paths(selected)
        if not public.is_file():
            raise RuntimeError("The active public CKKS context is missing.")
        if self.verify_acl_on_load:
            self.verify_acl(public)
        try:
            context = ts.context_from(public.read_bytes())
        except Exception as exc:
            raise RuntimeError("The active public CKKS context is missing, invalid, or incompatible with TenSEAL.") from exc
        if context.has_secret_key():
            raise RuntimeError("The public CKKS context unexpectedly contains secret key material.")
        return context

    def load_secret_context(self, key_id: str):
        """Backend-only access. Call only after the researcher authorization gate."""
        _require_tenseal()
        _, secret = self.key_paths(key_id)
        if not secret.is_file():
            raise RuntimeError("The active secret CKKS context is missing.")
        if self.verify_acl_on_load:
            self.verify_acl(secret)
        try:
            context = ts.context_from(secret.read_bytes())
        except Exception as exc:
            raise RuntimeError("The active secret CKKS context is missing, invalid, or incompatible with TenSEAL.") from exc
        if not context.has_secret_key():
            raise PermissionError("The configured secret CKKS context does not contain a decryption key.")
        return context

    def activate(self, key_id: str):
        _require_tenseal()
        public_path, secret_path = self.key_paths(key_id)
        if not public_path.is_file() or not secret_path.is_file():
            raise RuntimeError("Cannot activate an incomplete CKKS key pair.")
        if self.verify_acl_on_load:
            self.verify_acl(public_path)
            self.verify_acl(secret_path)
        pub = self.load_public_context(key_id)
        secret = self.load_secret_context(key_id)
        probe = ts.ckks_vector(pub, [2.0, 4.0]).serialize()
        actual = ts.ckks_vector_from(pub, probe)
        actual += ts.ckks_vector_from(pub, probe)
        value = ts.ckks_vector_from(secret, actual.serialize()).decrypt()
        if any(abs(a - b) > 0.02 for a, b in zip(value, [4.0, 8.0])):
            raise RuntimeError("CKKS public/secret contexts failed the activation compatibility check.")
        payload = json.dumps({"key_id": key_id}, separators=(",", ":"))
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.root,
                                         prefix=".active-", suffix=".tmp", delete=False) as temp:
            temp.write(payload)
            temp.flush()
            os.fsync(temp.fileno())
            tmp_path = Path(temp.name)
        try:
            if self.verify_acl_on_load:
                self.verify_acl(tmp_path)
            os.replace(tmp_path, self.root / "active.json")
        finally:
            if tmp_path.exists():
                tmp_path.unlink()

    def create_version(self, key_id: str, encryptor) -> tuple[Path, Path, Path]:
        """Persist contexts to a new, ACL-inheriting version directory exclusively."""
        self.configure_acl()
        folder = self._key_dir(key_id)
        folder.mkdir(exist_ok=False)
        try:
            self.verify_acl(folder)
            if not encryptor.context.has_secret_key():
                raise PermissionError("Cannot store a CKKS rotation without a secret key.")
            public_path, secret_path = self.key_paths(key_id)
            public = encryptor.context.copy()
            public.make_context_public()
            for target, blob in ((public_path, public.serialize(save_secret_key=False)),
                                 (secret_path, encryptor.context.serialize(save_secret_key=True))):
                with target.open("xb") as file:
                    file.write(blob)
                    file.flush()
                    os.fsync(file.fileno())
                self.verify_acl(target)
            return folder, public_path, secret_path
        except Exception:
            import shutil
            shutil.rmtree(folder)
            raise

    def cleanup_new_version(self, key_id: str, folder: Path):
        """Remove only a new, unactivated folder created by this invocation."""
        expected = self._key_dir(key_id)
        if folder.resolve() != expected or expected.parent != self.root:
            raise RuntimeError("Refusing cleanup outside the new CKKS key version directory.")
        active = self.root / "active.json"
        if active.exists():
            try:
                if json.loads(active.read_text(encoding="utf-8")).get("key_id") == key_id:
                    raise RuntimeError("Refusing cleanup of the active CKKS key version.")
            except json.JSONDecodeError as exc:
                raise RuntimeError("Cannot verify active key during cleanup.") from exc
        import shutil
        shutil.rmtree(expected)
