"""Compatibility CLI for encrypting selected numeric CSV fields with CKKS."""
import argparse
from pathlib import Path
import pandas as pd

from homomorphic_encryption import HomomorphicEncryptor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--encrypt-cols", nargs="+", required=True)
    parser.add_argument("--output", default="encrypted")
    parser.add_argument("--context", default="context")
    args = parser.parse_args()
    try:
        frame = pd.read_csv(args.input)
        encryptor = HomomorphicEncryptor()
        files = encryptor.encrypt_dataframe(frame, args.encrypt_cols, args.output)
        encryptor.save_context(Path(args.context + ".public"), Path(".private") / (args.context + ".secret"))
        print(f"Encrypted records: {len(files)}")
        print(f"Public context: {args.context}.public")
        print("Secret context saved under .private; keep it local and restricted.")
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
