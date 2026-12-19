"""Create, validate, and optionally activate a protected CKKS key version.

By default this creates a verified key version but leaves the active key unchanged.
Use --activate to explicitly switch the application to the new version. Previous
versions are retained so an operator can recover with --activate-existing KEY_ID.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import secrets
import sys

try:
    import tenseal as ts
except ImportError as exc:  # pragma: no cover - dependency-specific path
    raise SystemExit("TenSEAL is required; install the project's requirements first.") from exc

from ckks_key_store import CKKSKeyStore
from homomorphic_encryption import HomomorphicEncryptor


def verify_pair(store: CKKSKeyStore, key_id: str) -> tuple[float, float]:
    public_context = store.load_public_context(key_id)
    secret_context = store.load_secret_context(key_id)
    public_encryptor = HomomorphicEncryptor(context=public_context)
    values = [1.25, 2.75, 5.0]
    ciphertexts = [public_encryptor.encrypt_vector([value]) for value in values]
    total = ts.ckks_vector_from(public_context, ciphertexts[0])
    for ciphertext in ciphertexts[1:]:
        total += ts.ckks_vector_from(public_context, ciphertext)
    aggregate = (total * (1.0 / len(ciphertexts))).serialize()
    actual = HomomorphicEncryptor.decrypt_vector(aggregate, secret_context)[0]
    expected = sum(values) / len(values)
    if abs(actual - expected) > 0.02:
        raise RuntimeError("CKKS encrypted aggregation did not match the expected result within tolerance.")
    try:
        HomomorphicEncryptor.decrypt_vector(aggregate, public_context)
    except PermissionError:
        pass
    else:
        raise RuntimeError("The public CKKS context unexpectedly decrypted the aggregate.")
    return actual, expected


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rotate protected local CKKS contexts")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--activate", action="store_true",
                        help="activate the newly generated key only after verification succeeds")
    action.add_argument("--activate-existing", metavar="KEY_ID",
                        help="validate and reactivate a retained key version for recovery")
    action.add_argument("--list", action="store_true", help="list key version identifiers only")
    args = parser.parse_args(argv)
    try:
        store = CKKSKeyStore()
        if args.list:
            if not store.root.is_dir():
                print("No protected CKKS key store exists.")
                return 0
            store.verify_acl()
            ids = sorted(p.name for p in store.root.iterdir()
                         if p.is_dir() and p.name[:1].isalnum())
            active = None
            try:
                active = store.active_key_id()
            except RuntimeError:
                pass
            for key_id in ids:
                print(f"{key_id}{' (active)' if key_id == active else ''}")
            return 0

        if args.activate_existing:
            actual, expected = verify_pair(store, args.activate_existing)
            store.activate(args.activate_existing)
            print(f"active_key_id={args.activate_existing}")
            print("pair_validation=passed; public_context_decryption=denied")
            print(f"decrypted_fixture_mean={actual:.8f}; expected={expected:.8f}")
            return 0

        key_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(4)
        encryptor = HomomorphicEncryptor()
        folder = None
        try:
            folder, _, _ = store.create_version(key_id, encryptor)
            actual, expected = verify_pair(store, key_id)
            if args.activate:
                store.activate(key_id)
        except Exception:
            if folder is not None:
                store.cleanup_new_version(key_id, folder)
            raise

        print(f"key_id={key_id}")
        print("storage=Windows LocalAppData; OneDrive-independent")
        print("acl=verified by icacls and Get-Acl")
        print("public_context_has_secret_key=False")
        print("secret_context_has_secret_key=True")
        print("aggregation=performed on ciphertexts with public context")
        print(f"decrypted_fixture_mean={actual:.8f}; expected={expected:.8f}; tolerance=0.02")
        print("public_context_decryption_denied=True")
        print(f"activated={bool(args.activate)}")
        print("recovery=retain prior versions; use --activate-existing KEY_ID to restore one")
        return 0
    except (OSError, RuntimeError, ValueError, PermissionError) as exc:
        print(f"CKKS key operation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
