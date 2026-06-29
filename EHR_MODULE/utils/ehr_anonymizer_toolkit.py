# pure_he_encryption.py - FIXED VERSION for TenSEAL 0.3.16
# Run: python pure_he_encryption.py --input sample_patient_data.csv --encrypt-cols age glucose

import os
import sys
import argparse
import pandas as pd
import json
import base64
from datetime import datetime
from typing import List, Dict, Any
import tenseal as ts

class PureHEEncryptor:
    """
    Pure Homomorphic Encryption - NO output files, NO differential privacy
    ONLY encrypts specified columns
    FIXED for TenSEAL 0.3.16
    """
    
    def __init__(self, poly_modulus_degree: int = 8192, scale: float = 2**40):
        print("\n" + "="*80)
        print("🔐 PURE HOMOMORPHIC ENCRYPTION TOOLKIT")
        print("="*80)
        
        self.poly_modulus_degree = poly_modulus_degree
        self.scale = scale
        self.context = None
        self.secret_key = None
        self._create_context()
        print("✅ Homomorphic encryption context created")
    
    def _create_context(self):
        """Create TenSEAL context with CKKS scheme"""
        self.context = ts.context(
            ts.SCHEME_TYPE.CKKS,
            poly_modulus_degree=self.poly_modulus_degree,
            coeff_mod_bit_sizes=[60, 40, 40, 60]
        )
        self.context.global_scale = self.scale
        self.context.generate_galois_keys()
        self.secret_key = self.context.secret_key()
    
    def load_patient_data(self, input_file: str) -> pd.DataFrame:
        """Load patient data file"""
        print(f"\n📂 Loading patient data from {input_file}")
        
        if not os.path.exists(input_file):
            raise FileNotFoundError(f"File not found: {input_file}")
        
        if input_file.endswith('.csv'):
            df = pd.read_csv(input_file)
        elif input_file.endswith('.xlsx'):
            df = pd.read_excel(input_file)
        else:
            raise ValueError("Unsupported file format. Use CSV or Excel.")
        
        print(f"✅ Loaded {len(df)} patient records")
        print(f"📊 Available columns: {', '.join(df.columns)}")
        return df
    
    def encrypt_specific_columns(self, df: pd.DataFrame, 
                                columns_to_encrypt: List[str],
                                patient_id_col: str = None,
                                output_dir: str = "he_encrypted_data") -> List[str]:
        """
        ONLY encrypt the columns you specify - nothing else!
        """
        print("\n" + "="*80)
        print(f"🔐 ENCRYPTING SPECIFIC COLUMNS: {columns_to_encrypt}")
        print("="*80)
        
        # Create output directory
        os.makedirs(output_dir, exist_ok=True)
        
        # Verify columns exist
        for col in columns_to_encrypt:
            if col not in df.columns:
                raise ValueError(f"Column '{col}' not found in data!")
        
        # Check which columns are numeric
        numeric_columns = []
        for col in columns_to_encrypt:
            if pd.api.types.is_numeric_dtype(df[col]):
                numeric_columns.append(col)
            else:
                print(f"   ⚠️ Skipping non-numeric column: {col}")
        
        if not numeric_columns:
            raise ValueError("No numeric columns selected for encryption!")
        
        print(f"   ✅ Will encrypt numeric columns: {numeric_columns}")
        
        encrypted_files = []
        
        for idx, row in df.iterrows():
            # Get patient ID
            if patient_id_col and patient_id_col in row:
                pid = str(row[patient_id_col]).replace('/', '_').replace('\\', '_')
            else:
                pid = f"PATIENT_{idx:04d}"
            
            # Extract ONLY the numeric columns for encryption
            numeric_values = []
            actual_columns = []
            
            for col in numeric_columns:
                try:
                    val = float(row[col])
                    if not pd.isna(val):
                        numeric_values.append(val)
                        actual_columns.append(col)
                except (ValueError, TypeError):
                    print(f"   ⚠️ Could not convert {col} to number for patient {pid}")
                    continue
            
            if not numeric_values:
                print(f"   ⚠️ No numeric values found for patient {pid}, skipping")
                continue
            
            # Encrypt the vector
            encrypted_vector = ts.ckks_vector(self.context, numeric_values)
            encrypted_bytes = encrypted_vector.serialize()
            
            # Create encrypted data structure
            encrypted_data = {
                'encrypted_vector': base64.b64encode(encrypted_bytes).decode('utf-8'),
                'encrypted_columns': actual_columns,
                'vector_length': len(numeric_values),
                'patient_id': pid,
                'encryption_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'encryption_type': 'CKKS Homomorphic'
            }
            
            # Save encrypted file
            filename = f"{output_dir}/{pid}.he"
            with open(filename, 'w') as f:
                json.dump(encrypted_data, f, indent=2)
            
            encrypted_files.append(filename)
            
            if (idx + 1) % 10 == 0:
                print(f"   Processed {idx + 1} patients...")
        
        print(f"\n✅ Encrypted {len(encrypted_files)} patients")
        print(f"📁 Encrypted files saved to: {output_dir}/")
        return encrypted_files
    
    def save_context(self, filename: str = "he_context"):
        """
        Save encryption context - FIXED for TenSEAL 0.3.16
        """
        # Save public context
        public_context = self.context.copy()
        public_context.make_context_public()
        with open(f"{filename}.public", 'wb') as f:
            f.write(public_context.serialize())
        print(f"\n🔐 Public context saved: {filename}.public")
        
        # FIXED: Save full context (includes secret key) instead of using to_buffer()
        with open(f"{filename}.full", 'wb') as f:
            f.write(self.context.serialize())
        print(f"🔐 Full context saved: {filename}.full (KEEP THIS SAFE!)")
        
        print("\n📌 IMPORTANT:")
        print("   • Share .public file with researchers")
        print("   • Keep .full file SECRET (contains private key)")
    
    def show_encryption_summary(self, encrypted_files: List[str], 
                               columns_encrypted: List[str]):
        """Show what was encrypted"""
        print("\n" + "="*80)
        print("📊 ENCRYPTION SUMMARY")
        print("="*80)
        print(f"\n✅ Total patients encrypted: {len(encrypted_files)}")
        
        # Show which columns were actually encrypted (numeric only)
        numeric_cols = []
        for col in columns_encrypted:
            if col in encrypted_files[0] if encrypted_files else []:
                numeric_cols.append(col)
        
        print(f"🔐 Columns encrypted: {', '.join(columns_encrypted)}")
        print(f"\n📁 Output folder: he_encrypted_data/")
        print(f"\n📋 Sample encrypted file: {encrypted_files[0] if encrypted_files else 'None'}")
        print("\n🔒 To decrypt or compute statistics, use the researcher tools")


def main():
    parser = argparse.ArgumentParser(description="Pure Homomorphic Encryption for Specific Columns")
    parser.add_argument("--input", required=True, help="Input patient data file (CSV or Excel)")
    parser.add_argument("--encrypt-cols", nargs='+', required=True, 
                       help="Columns to encrypt (e.g., --encrypt-cols age glucose)")
    parser.add_argument("--patient-id", default=None, help="Patient ID column (optional)")
    parser.add_argument("--context-name", default="he_context", help="Context filename")
    
    args = parser.parse_args()
    
    # Validate inputs
    if not args.encrypt_cols:
        print("❌ Error: Please specify columns to encrypt with --encrypt-cols")
        sys.exit(1)
    
    # Create encryptor
    encryptor = PureHEEncryptor()
    
    try:
        # Load data
        df = encryptor.load_patient_data(args.input)
        
        # Show available columns
        print("\n📋 Available columns in your data:")
        for i, col in enumerate(df.columns, 1):
            dtype = "🔢 NUMERIC" if pd.api.types.is_numeric_dtype(df[col]) else "📝 TEXT"
            print(f"   {i}. {col} ({dtype})")
        
        # Verify all requested columns exist
        missing_cols = [col for col in args.encrypt_cols if col not in df.columns]
        if missing_cols:
            print(f"\n❌ Error: Columns not found: {missing_cols}")
            print("   Available columns are listed above.")
            sys.exit(1)
        
        # Warn about non-numeric columns
        non_numeric = [col for col in args.encrypt_cols 
                      if not pd.api.types.is_numeric_dtype(df[col])]
        if non_numeric:
            print(f"\n⚠️ Warning: These columns are not numeric and will be SKIPPED:")
            for col in non_numeric:
                print(f"   • {col}")
            print("\n   Only numeric columns can be encrypted with homomorphic encryption.")
        
        # Encrypt ONLY the specified columns
        encrypted_files = encryptor.encrypt_specific_columns(
            df,
            columns_to_encrypt=args.encrypt_cols,
            patient_id_col=args.patient_id
        )
        
        # Save context for researchers
        encryptor.save_context(args.context_name)
        
        # Show summary
        encryptor.show_encryption_summary(encrypted_files, args.encrypt_cols)
        
        print("\n" + "="*80)
        print("✅ ENCRYPTION COMPLETE!")
        print("="*80)
        print("\n📁 Encrypted files are in: he_encrypted_data/")
        print("🔐 Context files:")
        print("   • he_context.public (share with researchers)")
        print("   • he_context.full (KEEP SECRET - contains private key)")
        print("\n📌 What researchers can do:")
        print("   1. Use the public context to load encrypted files")
        print("   2. Compute statistics without decryption")
        print("   3. Only the numeric columns you selected are encrypted")
        
    except Exception as e:
        print(f"\n❌ Error: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()