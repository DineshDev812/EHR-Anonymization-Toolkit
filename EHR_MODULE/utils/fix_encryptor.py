import tenseal as ts
import pandas as pd
import json
import base64
import os
import argparse
import numpy as np

print("="*60)
print("🔐 ENCRYPT ANY COLUMNS - FIXED VERSION")
print("="*60)

# Parse arguments
parser = argparse.ArgumentParser()
parser.add_argument("--input", required=True, help="Input CSV file")
parser.add_argument("--encrypt-cols", nargs='+', required=True, help="Columns to encrypt")
args = parser.parse_args()

# Load data
df = pd.read_csv(args.input)
print(f"✅ Loaded {len(df)} patients")
print(f"✅ Encrypting columns: {args.encrypt_cols}")

# Create feature matrix with selected columns
all_data = []
for _, row in df.iterrows():
    patient_features = []
    for col in args.encrypt_cols:
        val = row[col]
        # Convert to float if possible
        if isinstance(val, (int, float)):
            patient_features.append(float(val))
        elif isinstance(val, str):
            # Try to convert string to number if it's numeric
            try:
                patient_features.append(float(val))
            except:
                # For non-numeric data like gender, diagnosis - hash to number
                hash_val = abs(hash(val)) % 1000  # Simple hash to 0-999
                patient_features.append(float(hash_val))
                print(f"   ⚠️ Converted '{col}={val}' to {hash_val}")
    
    all_data.append(patient_features)

print(f"✅ Created feature matrix with {len(all_data[0])} features per patient")

# Create context
context = ts.context(
    ts.SCHEME_TYPE.CKKS,
    poly_modulus_degree=8192,
    coeff_mod_bit_sizes=[60, 40, 40, 60]
)
context.global_scale = 2**40
context.generate_galois_keys()

# Save contexts
with open("full_context.bin", 'wb') as f:
    f.write(context.serialize(save_secret_key=True))

public_context = context.copy()
public_context.make_context_public()
with open("public_context.bin", 'wb') as f:
    f.write(public_context.serialize(save_secret_key=False))

# Encrypt each patient
os.makedirs("he_encrypted_data", exist_ok=True)

for idx, patient_features in enumerate(all_data):
    patient_id = f"PATIENT_{idx:04d}"
    
    # Encrypt
    encrypted = ts.ckks_vector(context, patient_features)
    encrypted_bytes = encrypted.serialize()
    
    # Save
    data = {
        'patient_id': patient_id,
        'encrypted_vector': base64.b64encode(encrypted_bytes).decode('utf-8'),
        'encrypted_columns': args.encrypt_cols
    }
    
    with open(f"he_encrypted_data/{patient_id}.he", 'w') as f:
        json.dump(data, f)

print(f"✅ Encrypted {idx+1} patients")

# Test decryption on first patient
with open("he_encrypted_data/PATIENT_0000.he", 'r') as f:
    test_data = json.load(f)

enc_bytes = base64.b64decode(test_data['encrypted_vector'])
vec = ts.ckks_vector_from(context, enc_bytes)
decrypted = vec.decrypt()

print(f"\n✅ Test decryption - Patient 0 values:")
for col, val in zip(args.encrypt_cols, decrypted):
    print(f"   {col}: {val:.2f}")

print("\n🎯 Now run stats with:")
print(f"   python researcher_tool.py --context full_context.bin --stats")
print(f"   (will show stats for: {', '.join(args.encrypt_cols)})")