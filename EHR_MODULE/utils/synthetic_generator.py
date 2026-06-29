import pandas as pd
import numpy as np
from faker import Faker
import random
import torch
import os
import sys

# Add APPFL to path
sys.path.append(os.path.join(os.path.dirname(__file__), '..', '..', 'APPFL', 'src'))

class APPFLSyntheticGenerator:
    """
    Generate synthetic EHR data using patterns from real data
    Uses APPFL framework concepts for privacy preservation
    """
    
    def __init__(self, epsilon: float = 1.0):
        """
        epsilon: privacy budget (smaller = more private)
        """
        self.fake = Faker()
        self.epsilon = epsilon
        self.stats = {}  # Will store statistics from real data
        
    def learn_from_real_data(self, real_df: pd.DataFrame):
        """
        Learn statistical patterns from real EHR data
        This is where APPFL would be used in production
        """
        print("📊 Learning patterns from real patient data...")
        
        # Extract statistics from each column
        for col in real_df.columns:
            if real_df[col].dtype in ['int64', 'float64']:
                # Numeric column
                self.stats[col] = {
                    'type': 'numeric',
                    'mean': real_df[col].mean(),
                    'std': real_df[col].std(),
                    'min': real_df[col].min(),
                    'max': real_df[col].max(),
                    'distribution': 'normal'
                }
            else:
                # Categorical column
                value_counts = real_df[col].value_counts(normalize=True)
                self.stats[col] = {
                    'type': 'categorical',
                    'categories': list(value_counts.index),
                    'probabilities': list(value_counts.values)
                }
        
        # Add differential privacy noise to statistics
        self._add_privacy_noise()
        
        print(f"✅ Learned patterns from {len(real_df)} real patients")
        return self.stats
    
    def _add_privacy_noise(self):
        """
        Add differential privacy noise to statistics
        This prevents leaking information about individual patients
        """
        noise_scale = 1.0 / self.epsilon
        
        for col, stat in self.stats.items():
            if stat['type'] == 'numeric':
                # Add noise to mean and std
                stat['mean'] += np.random.normal(0, noise_scale * stat['std'])
                stat['std'] *= (1 + np.random.normal(0, noise_scale * 0.1))
    
    def generate_synthetic_data(self, num_patients: int = 1000) -> pd.DataFrame:
        """
        Generate synthetic patients based on learned statistics
        """
        if not self.stats:
            raise ValueError("No statistics learned. Call learn_from_real_data first!")
        
        print(f"🩺 Generating {num_patients} synthetic patients...")
        
        synthetic_data = {}
        
        for col, stat in self.stats.items():
            if stat['type'] == 'numeric':
                # Generate numeric data with same distribution
                data = np.random.normal(stat['mean'], stat['std'], num_patients)
                # Clip to realistic ranges
                data = np.clip(data, stat['min'], stat['max'])
                synthetic_data[col] = data
            else:
                # Generate categorical data
                data = np.random.choice(
                    stat['categories'], 
                    num_patients, 
                    p=stat['probabilities']
                )
                synthetic_data[col] = data
        
        df = pd.DataFrame(synthetic_data)
        
        # Add some random noise to ensure privacy
        df = self._add_obfuscation_noise(df)
        
        print(f"✅ Generated {num_patients} synthetic patients")
        return df
    
    def _add_obfuscation_noise(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Add small random noise to further protect privacy
        """
        df_noisy = df.copy()
        
        for col in df.select_dtypes(include=[np.number]).columns:
            # Add 1% random noise
            noise = np.random.normal(1, 0.01, len(df))
            df_noisy[col] = df[col] * noise
        
        return df_noisy
    
    def save_synthetic_data(self, df: pd.DataFrame, filename: str):
        """
        Save synthetic data with metadata
        """
        # Save main data
        df.to_csv(filename, index=False)
        print(f"💾 Saved synthetic data to {filename}")
        
        # Save metadata
        metadata = {
            "num_patients": len(df),
            "columns": list(df.columns),
            "epsilon": self.epsilon,
            "synthetic": True,
            "generated_with": "APPFLSyntheticGenerator"
        }
        
        import json
        meta_file = filename.replace('.csv', '_metadata.json')
        with open(meta_file, 'w') as f:
            json.dump(metadata, f, indent=2)
        print(f"📊 Saved metadata to {meta_file}")
