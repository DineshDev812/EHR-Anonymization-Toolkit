# utils/homomorphic_encryption.py
# Homomorphic Encryption for EHR data using TenSEAL

import tenseal as ts
import numpy as np
import pandas as pd
import os
import json
import base64
from typing import List, Dict, Any, Optional

class HomomorphicEncryptor:
    """
    Homomorphic Encryption for EHR data using CKKS scheme
    Allows computations on encrypted patient data without decryption
    """
    
    def __init__(self, poly_modulus_degree: int = 8192, scale: float = 2**40):
        """
        Initialize homomorphic encryption context
        
        Args:
            poly_modulus_degree: Security parameter (8192, 16384)
            scale: Precision scale for fixed-point arithmetic
        """
        self.poly_modulus_degree = poly_modulus_degree
        self.scale = scale
        self.context = None
        self.secret_key = None
        
        # Create context
        self._create_context()
        print("✅ Homomorphic encryption context created")
        print(f"   🔑 Has secret key: {self.context.has_secret_key()}")
    
    def _create_context(self):
        """Create TenSEAL context with CKKS scheme"""
        # Setup context with CKKS scheme
        self.context = ts.context(
            ts.SCHEME_TYPE.CKKS,
            poly_modulus_degree=self.poly_modulus_degree,
            coeff_mod_bit_sizes=[60, 40, 40, 60]  # 4 levels for computations
        )
        
        # Set global scale
        self.context.global_scale = self.scale
        
        # Generate Galois keys for rotations
        self.context.generate_galois_keys()
        
        # Save secret key separately
        self.secret_key = self.context.secret_key()
    
    def encrypt_vector(self, vector: List[float]) -> bytes:
        """
        Encrypt a list of numbers
        
        Args:
            vector: List of float values (e.g., [age, bp, glucose, ...])
            
        Returns:
            Serialized encrypted vector as bytes
        """
        # Create encrypted vector
        encrypted = ts.ckks_vector(self.context, vector)
        
        # Serialize for storage
        return encrypted.serialize()
    
    def encrypt_dataframe_row(self, row: pd.Series, 
                             numeric_columns: List[str]) -> Dict[str, Any]:
        """
        Encrypt a single patient row
        
        Args:
            row: DataFrame row (patient record)
            numeric_columns: Which columns to encrypt
            
        Returns:
            Dictionary with encrypted values + plaintext metadata
        """
        # Extract numeric values for encryption
        numeric_values = []
        col_mapping = []
        
        for col in numeric_columns:
            if col in row.index:
                try:
                    val = float(row[col])
                    numeric_values.append(val)
                    col_mapping.append(col)
                except (ValueError, TypeError):
                    print(f"   ⚠️ Skipping non-numeric column: {col}")
        
        # Encrypt the vector
        encrypted_data = {}
        if numeric_values:
            encrypted_bytes = self.encrypt_vector(numeric_values)
            encrypted_data['encrypted_vector'] = base64.b64encode(encrypted_bytes).decode('utf-8')
            encrypted_data['encrypted_columns'] = col_mapping
            encrypted_data['vector_length'] = len(numeric_values)
        
        # Keep non-sensitive metadata in plaintext
        metadata = {}
        for col in row.index:
            if col not in numeric_columns:
                metadata[col] = str(row[col])
        
        encrypted_data['metadata'] = metadata
        
        return encrypted_data
    
    def decrypt_vector(self, encrypted_b64: str, expected_length: int) -> List[float]:
        """
        Decrypt a base64-encoded encrypted vector
        
        Args:
            encrypted_b64: Base64 encoded encrypted vector
            expected_length: Expected number of values
            
        Returns:
            Decrypted list of floats
        """
        if not self.secret_key:
            raise ValueError("Secret key required for decryption")
        
        # Decode from base64
        encrypted_bytes = base64.b64decode(encrypted_b64)
        
        # Load encrypted vector
        encrypted = ts.ckks_vector_from(self.context, encrypted_bytes)
        
        # Decrypt
        decrypted = encrypted.decrypt(self.secret_key)
        
        return decrypted[:expected_length]
    
    def compute_encrypted_mean(self, encrypted_vectors_b64: List[str]) -> List[float]:
        """
        Compute mean of multiple encrypted vectors WITHOUT decrypting them
        
        Args:
            encrypted_vectors_b64: List of base64 encrypted vectors
            
        Returns:
            Decrypted mean vector
        """
        if not encrypted_vectors_b64 or len(encrypted_vectors_b64) < 1:
            return []
        
        if not self.secret_key:
            raise ValueError("Secret key required for final decryption")
        
        # Load first encrypted vector
        first = ts.ckks_vector_from(
            self.context, 
            base64.b64decode(encrypted_vectors_b64[0])
        )
        
        # Initialize sum with first vector
        encrypted_sum = first.copy()
        
        # Add all other vectors (homomorphically!)
        for i in range(1, len(encrypted_vectors_b64)):
            vec = ts.ckks_vector_from(
                self.context,
                base64.b64decode(encrypted_vectors_b64[i])
            )
            encrypted_sum += vec
        
        # Multiply by 1/n to get mean
        n = len(encrypted_vectors_b64)
        encrypted_mean = encrypted_sum * (1.0 / n)
        
        # Decrypt only the final result
        decrypted_mean = encrypted_mean.decrypt(self.secret_key)
        
        return decrypted_mean
    
    def save_encrypted_patient(self, encrypted_data: Dict[str, Any], 
                               patient_id: str, 
                               output_dir: str = "he_encrypted_data"):
        """
        Save encrypted patient data to file
        """
        os.makedirs(output_dir, exist_ok=True)
        
        # Clean patient ID for filename
        patient_id = str(patient_id).replace('/', '_').replace('\\', '_').replace(' ', '_')
        filename = f"{output_dir}/patient_{patient_id}.he"
        
        # Save as JSON
        with open(filename, 'w') as f:
            json.dump(encrypted_data, f, indent=2)
        
        return filename
    
    def load_encrypted_patient(self, filename: str) -> Dict[str, Any]:
        """
        Load encrypted patient data from file
        """
        with open(filename, 'r') as f:
            data = json.load(f)
        
        return data
    
    def save_context(self, filename: str = "he_context"):
        """
        Save encryption context - FIXED VERSION for TenSEAL 0.3.16
        """
        print(f"\n💾 Saving encryption context...")
        
        # Save FULL context WITH secret key (THIS IS THE FIX!)
        with open(f"{filename}.full", 'wb') as f:
            f.write(self.context.serialize(save_secret_key=True))
        print(f"   ✅ Full context saved to {filename}.full (CONTAINS SECRET KEY)")
        
        # Verify the saved context has secret key
        with open(f"{filename}.full", 'rb') as f:
            test_ctx = ts.context_from(f.read())
        print(f"   🔑 Verified: saved context has secret key: {test_ctx.has_secret_key()}")
        
        # Create and save public context (without secret key)
        try:
            public_context = self.context.copy()
            public_context.make_context_public()
            with open(f"{filename}.public", 'wb') as f:
                f.write(public_context.serialize(save_secret_key=False))
            print(f"   ✅ Public context saved to {filename}.public")
        except Exception as e:
            print(f"   ⚠️ Could not save public context: {e}")
    
    def load_context(self, filename: str):
        """
        Load encryption context
        """
        try:
            # Try to load full context first
            with open(f"{filename}.full", 'rb') as f:
                self.context = ts.context_from(f.read())
                self.secret_key = self.context.secret_key()
            print(f"✅ Full context loaded from {filename}.full")
            print(f"   🔑 Has secret key: {self.context.has_secret_key()}")
        except:
            try:
                # Try public context
                with open(f"{filename}.public", 'rb') as f:
                    self.context = ts.context_from(f.read())
                print(f"✅ Public context loaded from {filename}.public")
                print(f"   🔓 Public context only (no secret key)")
            except Exception as e:
                print(f"❌ Could not load context: {e}")
    
    def batch_encrypt_dataframe(self, df: pd.DataFrame,
                               sensitive_numeric_cols: List[str],
                               patient_id_col: str = None,
                               output_dir: str = "he_encrypted_data") -> List[str]:
        """
        Encrypt entire dataframe of patients
        
        Args:
            df: Patient dataframe
            sensitive_numeric_cols: Which numeric columns to encrypt
            patient_id_col: Column with patient IDs (optional)
            output_dir: Output directory
            
        Returns:
            List of encrypted filenames
        """
        print(f"\n🔐 Encrypting {len(df)} patients with homomorphic encryption...")
        
        encrypted_files = []
        
        for idx, row in df.iterrows():
            # Get patient ID
            if patient_id_col and patient_id_col in row:
                pid = str(row[patient_id_col])
            else:
                pid = f"PATIENT_{idx:04d}"
            
            # Encrypt row
            encrypted = self.encrypt_dataframe_row(row, sensitive_numeric_cols)
            
            # Save
            filename = self.save_encrypted_patient(encrypted, pid, output_dir)
            encrypted_files.append(filename)
            
            if (idx + 1) % 10 == 0:
                print(f"   Processed {idx + 1} patients...")
        
        print(f"✅ Encrypted {len(encrypted_files)} patients to {output_dir}/")
        return encrypted_files