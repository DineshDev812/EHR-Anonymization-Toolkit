# researcher_tool.py - FIXED VERSION (No emoji issues)
import tenseal as ts
import json
import base64
import glob
import os
import numpy as np
import argparse

class UltimateResearcher:
    def __init__(self, context_file):
        print("\n" + "="*80)
        print("RESEARCHER TOOL")
        print("="*80)
        
        # Load context
        with open(context_file, 'rb') as f:
            self.context = ts.context_from(f.read())
        print(f"Loaded context from {context_file}")
        
        # Check for secret key
        self.has_secret = self.context.has_secret_key()
        if self.has_secret:
            print("Secret key available - can decrypt and compute stats")
            self.secret_key = self.context.secret_key()
        else:
            print("Public context only - can only list files")
            self.secret_key = None
    
    def load_patients(self, encrypted_dir="he_encrypted_data"):
        """Load encrypted patient files"""
        if not os.path.exists(encrypted_dir):
            print(f"\nDirectory not found: {encrypted_dir}")
            return False
            
        self.files = glob.glob(f"{encrypted_dir}/*.he")
        print(f"\nFound {len(self.files)} encrypted files")
        
        if self.files:
            try:
                with open(self.files[0], 'r') as f:
                    sample = json.load(f)
                    self.columns = sample.get('encrypted_columns', [])
                    print(f"Encrypted columns: {', '.join(self.columns)}")
            except:
                print("Could not read sample file")
                self.columns = []
        
        return len(self.files) > 0
    
    def list_patients(self):
        """List all encrypted patients"""
        print("\nEncrypted Patients:")
        for i, file in enumerate(self.files[:20]):
            try:
                with open(file, 'r') as f:
                    data = json.load(f)
                    pid = data.get('patient_id', os.path.basename(file))
                    print(f"  {i+1}. {pid}")
            except:
                print(f"  {i+1}. {os.path.basename(file)}")
        
        if len(self.files) > 20:
            print(f"  ... and {len(self.files)-20} more")
    
    def compute_stats(self):
        """Compute statistics on encrypted data"""
        if not self.has_secret:
            print("Cannot compute statistics without secret key!")
            return
        
        print("\n" + "="*80)
        print("COMPUTING STATISTICS")
        print("="*80)
        
        # Decrypt all data
        all_data = []
        successful = 0
        
        for file in self.files:
            try:
                with open(file, 'r') as f:
                    data = json.load(f)
                
                enc_bytes = base64.b64decode(data['encrypted_vector'])
                vec = ts.ckks_vector_from(self.context, enc_bytes)
                decrypted = vec.decrypt()
                all_data.append(decrypted)
                successful += 1
            except Exception as e:
                pass
        
        if successful == 0:
            print("Could not decrypt any files!")
            return
            
        data_array = np.array(all_data)
        
        print(f"\nStatistics for {len(data_array)} patients:")
        print("-" * 60)
        
        for i, col in enumerate(self.columns):
            if i < data_array.shape[1]:
                col_data = data_array[:, i]
                print(f"\n{col.upper()}:")
                print(f"  Mean: {np.mean(col_data):.2f}")
                print(f"  Std Dev: {np.std(col_data):.2f}")
                print(f"  Min: {np.min(col_data):.2f}")
                print(f"  Max: {np.max(col_data):.2f}")
                print(f"  Median: {np.median(col_data):.2f}")
    
    def decrypt_one(self, patient_file):
        """Decrypt a single patient"""
        if not self.has_secret:
            print("Cannot decrypt without secret key!")
            return
        
        try:
            with open(patient_file, 'r') as f:
                data = json.load(f)
            
            enc_bytes = base64.b64decode(data['encrypted_vector'])
            vec = ts.ckks_vector_from(self.context, enc_bytes)
            decrypted = vec.decrypt()
            
            print(f"\nPatient: {data.get('patient_id', os.path.basename(patient_file))}")
            for col, val in zip(data['encrypted_columns'], decrypted):
                print(f"  {col}: {val:.2f}")
        except Exception as e:
            print(f"Decryption failed: {e}")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--context", required=True, help="Context file")
    parser.add_argument("--list", action='store_true', help="List patients")
    parser.add_argument("--stats", action='store_true', help="Compute statistics")
    parser.add_argument("--decrypt", help="Decrypt a specific patient")
    parser.add_argument("--dir", default="he_encrypted_data", help="Directory with encrypted files")
    
    args = parser.parse_args()
    
    researcher = UltimateResearcher(args.context)
    
    if not researcher.load_patients(args.dir):
        print(f"No patients found in {args.dir}")
        return
    
    if args.list:
        researcher.list_patients()
    elif args.stats:
        researcher.compute_stats()
    elif args.decrypt:
        researcher.decrypt_one(args.decrypt)
    else:
        print("\nCommands:")
        print("  --list            : List patients")
        print("  --stats           : Compute statistics")
        print("  --decrypt <file>  : Decrypt one patient")
        print("\nExamples:")
        print(f"  python researcher_tool.py --context {args.context} --stats --dir {args.dir}")

if __name__ == "__main__":
    main()