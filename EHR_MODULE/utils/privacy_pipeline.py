#!/usr/bin/env python
"""
COMPLETE PRIVACY PIPELINE - WITH CUSTOM COLUMN SELECTION
Run: python privacy_pipeline_fixed.py --encrypt age glucose
"""

import os
import sys
import pandas as pd
import json
import base64
from datetime import datetime
import argparse

# Import your modules
from phi_detector import PHIDetector
from synthetic_generator import APPFLSyntheticGenerator
from homomorphic_encryption import HomomorphicEncryptor
from researcher_tool import UltimateResearcher

class PrivacyPipeline:
    def __init__(self, input_file="sample_patient_data.csv", encrypt_cols=None):
        self.input_file = input_file
        self.encrypt_cols = encrypt_cols if encrypt_cols else ['age', 'glucose']
        self.results = {}
        self.timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        print("\n" + "="*80)
        print("🏥 PRIVACY-PRESERVING EHR PIPELINE")
        print("="*80)
        print(f"📂 Input file: {input_file}")
        print(f"🔐 Encrypting columns: {self.encrypt_cols}")
        print(f"🕒 Timestamp: {self.timestamp}")
    
    def step1_phi_detection(self):
        print("\n" + "="*80)
        print("🔍 STEP 1: PHI DETECTION")
        print("="*80)
        
        detector = PHIDetector()
        report = detector.get_report(self.input_file)
        print(report)
        
        report_file = f"phi_report_{self.timestamp}.txt"
        with open(report_file, 'w', encoding='utf-8') as f:
            f.write(report)
        print(f"✅ Report saved to {report_file}")
        
        self.results['phi_detected'] = "YES" if "YES" in report else "NO"
        return report
    
    def step2_generate_synthetic(self, epsilon=1.0, num_patients=100):
        print("\n" + "="*80)
        print(f"📊 STEP 2: SYNTHETIC GENERATION (ε={epsilon})")
        print("="*80)
        
        real_df = pd.read_csv(self.input_file)
        print(f"📂 Loaded {len(real_df)} real patients")
        
        generator = APPFLSyntheticGenerator(epsilon=epsilon)
        generator.learn_from_real_data(real_df)
        synthetic_df = generator.generate_synthetic_data(num_patients=num_patients)
        
        output_file = f"synthetic_eps{epsilon}_{self.timestamp}.csv"
        generator.save_synthetic_data(synthetic_df, output_file)
        
        print(f"\n📋 Sample synthetic patient:")
        print(synthetic_df.head(3))
        
        self.results['synthetic_file'] = output_file
        self.results['epsilon'] = epsilon
        self.results['num_synthetic'] = num_patients
        
        return synthetic_df, output_file
    
    def step3_encrypt_data(self, synthetic_df):
        print("\n" + "="*80)
        print("🔐 STEP 3: HOMOMORPHIC ENCRYPTION")
        print("="*80)
        
        # Check which columns are numeric
        numeric_cols = []
        for col in self.encrypt_cols:
            if col in synthetic_df.columns and pd.api.types.is_numeric_dtype(synthetic_df[col]):
                numeric_cols.append(col)
            else:
                print(f"   ⚠️ Skipping non-numeric column: {col}")
        
        if not numeric_cols:
            print("❌ No numeric columns to encrypt!")
            return None, []
        
        print(f"📌 Encrypting numeric columns: {numeric_cols}")
        
        encryptor = HomomorphicEncryptor()
        eps = self.results.get('epsilon', 1.0)
        output_dir = f"he_encrypted_eps{eps}_{self.timestamp}"
        
        encrypted_files = encryptor.batch_encrypt_dataframe(
            synthetic_df,
            sensitive_numeric_cols=numeric_cols,
            patient_id_col='patient_id' if 'patient_id' in synthetic_df.columns else None,
            output_dir=output_dir
        )
        
        context_name = f"he_context_eps{eps}_{self.timestamp}"
        encryptor.save_context(context_name)
        
        self.results['encrypted_dir'] = output_dir
        self.results['context_file'] = f"{context_name}.full"
        self.results['public_context'] = f"{context_name}.public"
        self.results['encrypted_files'] = len(encrypted_files)
        self.results['encrypted_columns'] = numeric_cols
        
        return encryptor, encrypted_files
    
    def step4_analyze(self):
        print("\n" + "="*80)
        print("📈 STEP 4: PRIVACY-PRESERVING ANALYSIS")
        print("="*80)
        
        context_file = self.results.get('context_file')
        if not context_file or not os.path.exists(context_file):
            print("❌ No context file found!")
            return None
        
        researcher = UltimateResearcher(context_file)
        
        # Link encrypted files
        encrypted_dir = self.results.get('encrypted_dir')
        if encrypted_dir and os.path.exists(encrypted_dir):
            import shutil
            if os.path.exists("he_encrypted_data"):
                shutil.rmtree("he_encrypted_data")
            shutil.copytree(encrypted_dir, "he_encrypted_data")
        
        if not researcher.load_patients():
            print("❌ No encrypted patients found!")
            return None
        
        print("\n📊 Computing statistics on encrypted data...")
        researcher.compute_stats()
        
        stats_file = f"analysis_eps{self.results.get('epsilon', 1.0)}_{self.timestamp}.txt"
        with open(stats_file, 'w', encoding='utf-8') as f:
            f.write(f"ANALYSIS RESULTS\n")
            f.write(f"Epsilon (privacy budget): {self.results.get('epsilon', 1.0)}\n")
            f.write(f"Encrypted columns: {self.results.get('encrypted_columns', [])}\n")
            f.write(f"Number of patients: {self.results.get('num_synthetic', 0)}\n")
        
        print(f"\n💾 Results saved to {stats_file}")
        self.results['analysis_file'] = stats_file
        
        return researcher
    
    def run_complete(self, epsilon=1.0, num_patients=100):
        print("\n" + "🚀"*40)
        print("🚀 RUNNING COMPLETE PRIVACY PIPELINE")
        print("🚀"*40)
        
        self.step1_phi_detection()
        synthetic_df, syn_file = self.step2_generate_synthetic(epsilon=epsilon, num_patients=num_patients)
        self.step3_encrypt_data(synthetic_df)
        self.step4_analyze()
        self.print_summary()
        
        return self.results
    
    def print_summary(self):
        print("\n" + "="*80)
        print("✅ PIPELINE COMPLETE - SUMMARY")
        print("="*80)
        print(f"📁 Synthetic data: {self.results.get('synthetic_file', 'N/A')}")
        print(f"🔐 Privacy budget (ε): {self.results.get('epsilon', 'N/A')}")
        print(f"👥 Patients generated: {self.results.get('num_synthetic', 0)}")
        print(f"🔒 Encrypted columns: {self.results.get('encrypted_columns', [])}")
        print(f"📊 Analysis saved: {self.results.get('analysis_file', 'N/A')}")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="sample_patient_data.csv", help="Input CSV file")
    parser.add_argument("--epsilon", type=float, default=1.0, help="Privacy budget")
    parser.add_argument("--patients", type=int, default=100, help="Number of synthetic patients")
    parser.add_argument("--encrypt", nargs='+', default=['age', 'glucose'], 
                       help="Columns to encrypt (e.g., --encrypt age glucose)")
    
    args = parser.parse_args()
    
    pipeline = PrivacyPipeline(input_file=args.input, encrypt_cols=args.encrypt)
    pipeline.run_complete(epsilon=args.epsilon, num_patients=args.patients)

if __name__ == "__main__":
    main()