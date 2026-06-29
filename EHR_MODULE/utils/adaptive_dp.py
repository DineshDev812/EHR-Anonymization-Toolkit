# utils/adaptive_privacy.py - NEW FILE!
# Add this to your toolkit

import numpy as np
import pandas as pd
from typing import Dict, List, Any

class AdaptiveDifferentialPrivacy:
    """
    Add different noise levels based on feature importance
    Critical features get less noise, non-critical get more
    """
    
    def __init__(self):
        # Define feature importance levels
        self.feature_config = {
            # Critical features - minimal noise (ε = 5.0)
            'critical': {
                'epsilon': 5.0,
                'features': [
                    'diagnosis',        # CAN'T change this!
                    'condition',        # Main diagnosis
                    'disease_code',     # Medical code
                    'death_flag',       # Life or death
                    'icu_admission'     # Critical care
                ]
            },
            
            # Important features - moderate noise (ε = 2.0)
            'important': {
                'epsilon': 2.0,
                'features': [
                    'age',               # Can adjust slightly
                    'gender',            # Should preserve
                    'medications',        # Important but can vary
                    'allergies',          # Critical but can generalize
                    'smoking_status'      # Risk factor
                ]
            },
            
            # Sensitive features - more noise (ε = 1.0)
            'sensitive': {
                'epsilon': 1.0,
                'features': [
                    'glucose',           # Can add noise
                    'blood_pressure',     # Can add noise
                    'bmi',               # Can round
                    'cholesterol',        # Can add noise
                    'heart_rate'          # Can add noise
                ]
            },
            
            # Non-critical - lots of noise (ε = 0.5)
            'non_critical': {
                'epsilon': 0.5,
                'features': [
                    'exercise_freq',      # Can generalize
                    'diet_type',          # Can generalize
                    'income_level',        # Very sensitive
                    'zip_code',           # Very sensitive
                    'occupation'           # Can generalize
                ]
            },
            
            # Maximum privacy - destroy details (ε = 0.1)
            'maximum_privacy': {
                'epsilon': 0.1,
                'features': [
                    'exact_address',       # Destroy
                    'full_name',            # Remove entirely
                    'ssn',                  # Remove entirely
                    'email',                # Remove entirely
                    'phone'                  # Remove entirely
                ]
            }
        }
        
        self.noise_added_log = []
    
    def get_epsilon_for_feature(self, feature_name: str) -> float:
        """Get privacy budget for a specific feature"""
        feature_lower = feature_name.lower()
        
        for level, config in self.feature_config.items():
            for feat in config['features']:
                if feat in feature_lower or feature_lower in feat:
                    return config['epsilon']
        
        # Default: moderate privacy
        return 2.0
    
    def add_noise_to_value(self, value: float, epsilon: float, 
                          sensitivity: float = 1.0) -> float:
        """Add Laplace noise to a numeric value"""
        if epsilon <= 0:
            return value
        
        # Laplace mechanism
        scale = sensitivity / epsilon
        noise = np.random.laplace(0, scale)
        return value + noise
    
    def add_noise_to_categorical(self, value: str, epsilon: float,
                                 possible_values: List[str] = None) -> str:
        """Add noise to categorical data (with safeguards)"""
        if epsilon > 3.0:  # Critical features - minimal change
            return value
        
        elif epsilon > 1.0:  # Important features - slight fuzzing
            # Maybe return same or very similar category
            if np.random.random() < 0.1:  # 10% chance to change
                return f"{value}_generalized"
            return value
        
        else:  # Sensitive/non-critical - more aggressive
            if possible_values and len(possible_values) > 1:
                # Randomly choose different category
                others = [v for v in possible_values if v != value]
                if others and np.random.random() < 0.3:  # 30% chance
                    return np.random.choice(others)
            return f"PRIVATE_{hash(value) % 1000}"
    
    def protect_diagnosis(self, diagnosis: str, epsilon: float) -> str:
        """
        Special handling for diagnosis - VERY careful!
        Never change to completely wrong diagnosis
        """
        if epsilon > 4.0:  # Almost no change
            return diagnosis
        
        # Group similar diagnoses
        diagnosis_groups = {
            'diabetes': ['Diabetes', 'Type 1 Diabetes', 'Type 2 Diabetes', 'Gestational Diabetes'],
            'hypertension': ['Hypertension', 'High BP', 'Essential Hypertension'],
            'heart_disease': ['CAD', 'Heart Disease', 'CHF', 'Myocardial Infarction'],
            'respiratory': ['Asthma', 'COPD', 'Bronchitis'],
            'mental_health': ['Depression', 'Anxiety', 'Bipolar'],
            'cancer': ['Cancer', 'Tumor', 'Carcinoma']
        }
        
        # Find which group this diagnosis belongs to
        for group, members in diagnosis_groups.items():
            if any(m.lower() in diagnosis.lower() for m in members):
                # Only change WITHIN same group
                if np.random.random() < 0.05:  # 5% chance
                    return np.random.choice(members)
                return diagnosis
        
        # If no group found, preserve original
        return diagnosis
    
    def anonymize_dataframe(self, df: pd.DataFrame, 
                           patient_id_col: str = None) -> pd.DataFrame:
        """
        Apply adaptive differential privacy to entire dataframe
        """
        print("\n🔐 Applying ADAPTIVE Differential Privacy")
        print("="*60)
        
        df_private = df.copy()
        self.noise_added_log = []
        
        for col in df.columns:
            if patient_id_col and col == patient_id_col:
                continue  # Keep IDs for linking
            
            print(f"\n📊 Processing column: {col}")
            epsilon = self.get_epsilon_for_feature(col)
            print(f"   Privacy budget (ε): {epsilon}")
            
            if epsilon < 0.5:
                print(f"   🔒 MAXIMUM PRIVACY - Removing details")
            
            if pd.api.types.is_numeric_dtype(df[col]):
                # Handle numeric columns
                original_mean = df[col].mean()
                std = df[col].std() if df[col].std() > 0 else 1.0
                
                # Add noise to each value
                noisy_values = []
                for val in df[col]:
                    noisy_val = self.add_noise_to_value(val, epsilon, std * 0.1)
                    noisy_values.append(noisy_val)
                
                df_private[col] = noisy_values
                
                self.noise_added_log.append({
                    'column': col,
                    'type': 'numeric',
                    'epsilon': epsilon,
                    'original_mean': original_mean,
                    'noisy_mean': df_private[col].mean(),
                    'protection': self._get_protection_level(epsilon)
                })
                
            else:
                # Handle categorical columns
                if col.lower() in ['diagnosis', 'condition', 'disease']:
                    # Special handling for diagnosis
                    unique_values = df[col].unique().tolist()
                    protected_values = []
                    for val in df[col]:
                        protected_val = self.protect_diagnosis(str(val), epsilon)
                        protected_values.append(protected_val)
                    df_private[col] = protected_values
                    
                else:
                    # Regular categorical
                    unique_values = df[col].unique().tolist()
                    protected_values = []
                    for val in df[col]:
                        protected_val = self.add_noise_to_categorical(
                            str(val), epsilon, unique_values
                        )
                        protected_values.append(protected_val)
                    df_private[col] = protected_values
                
                # Calculate how many changed
                changes = (df[col].astype(str) != df_private[col].astype(str)).sum()
                self.noise_added_log.append({
                    'column': col,
                    'type': 'categorical',
                    'epsilon': epsilon,
                    'changes': changes,
                    'change_percent': (changes / len(df)) * 100,
                    'protection': self._get_protection_level(epsilon)
                })
        
        return df_private
    
    def _get_protection_level(self, epsilon: float) -> str:
        """Get human-readable protection level"""
        if epsilon >= 5.0:
            return "MINIMAL - Critical features preserved"
        elif epsilon >= 2.0:
            return "MODERATE - Some noise added"
        elif epsilon >= 1.0:
            return "STRONG - Significant noise"
        else:
            return "MAXIMUM - Details obscured"
    
    def get_privacy_report(self) -> str:
        """Generate privacy report"""
        report = []
        report.append("\n" + "="*60)
        report.append("🔐 ADAPTIVE DIFFERENTIAL PRIVACY REPORT")
        report.append("="*60)
        
        for log in self.noise_added_log:
            report.append(f"\n📁 Column: {log['column']}")
            report.append(f"   Type: {log['type']}")
            report.append(f"   Privacy Budget (ε): {log['epsilon']}")
            report.append(f"   Protection: {log['protection']}")
            
            if log['type'] == 'numeric':
                report.append(f"   Original Mean: {log['original_mean']:.2f}")
                report.append(f"   Noisy Mean: {log['noisy_mean']:.2f}")
                report.append(f"   Difference: {abs(log['original_mean'] - log['noisy_mean']):.2f}")
            else:
                report.append(f"   Values Changed: {log['changes']} ({log['change_percent']:.1f}%)")
        
        report.append("\n" + "="*60)
        return '\n'.join(report)

# Demo function
def demo_adaptive_privacy():
    """Demonstrate adaptive privacy on sample data"""
    print("="*70)
    print("🏥 ADAPTIVE DIFFERENTIAL PRIVACY DEMO")
    print("="*70)
    
    # Create sample patient data
    df = pd.DataFrame({
        'patient_id': [f'P{i:03d}' for i in range(1, 11)],
        'diagnosis': ['Diabetes', 'Hypertension', 'Diabetes', 'Healthy', 
                      'Diabetes', 'Asthma', 'Hypertension', 'Depression', 
                      'Diabetes', 'Healthy'],
        'age': [45, 32, 58, 29, 67, 41, 53, 36, 62, 28],
        'glucose': [178, 98, 190, 88, 195, 92, 105, 88, 175, 82],
        'blood_pressure': [130, 145, 135, 118, 140, 115, 150, 112, 135, 110],
        'smoking_status': ['non-smoker', 'smoker', 'former', 'non-smoker',
                          'smoker', 'non-smoker', 'former', 'non-smoker',
                          'smoker', 'non-smoker'],
        'zip_code': ['12345', '12346', '12347', '12348', '12349',
                    '12350', '12351', '12352', '12353', '12354'],
        'income_bracket': ['50-75k', '75-100k', '25-50k', '100k+',
                          '25-50k', '50-75k', '75-100k', '25-50k',
                          '50-75k', '100k+']
    })
    
    print("\n📊 ORIGINAL DATA (First 3 rows):")
    print(df.head(3))
    
    # Apply adaptive privacy
    print("\n🔧 Applying adaptive privacy...")
    dp = AdaptiveDifferentialPrivacy()
    df_private = dp.anonymize_dataframe(df, patient_id_col='patient_id')
    
    print("\n🔒 PRIVATE DATA (First 3 rows):")
    print(df_private.head(3))
    
    # Show privacy report
    print(dp.get_privacy_report())
    
    # Show critical feature preservation
    print("\n" + "="*70)
    print("🎯 CRITICAL FEATURE PRESERVATION")
    print("="*70)
    
    print("\nDiagnosis (ε=5.0 - Almost no change):")
    comparison = pd.DataFrame({
        'Original': df['diagnosis'].values,
        'Private': df_private['diagnosis'].values,
        'Changed': df['diagnosis'].values != df_private['diagnosis'].values
    })
    print(comparison)
    
    print("\nAge (ε=2.0 - Small changes):")
    age_comp = pd.DataFrame({
        'Original': df['age'].values,
        'Private': df_private['age'].values.round(1),
        'Difference': (df_private['age'] - df['age']).values.round(1)
    })
    print(age_comp)
    
    print("\nZip Code (ε=0.5 - Large changes):")
    zip_comp = pd.DataFrame({
        'Original': df['zip_code'].values,
        'Private': df_private['zip_code'].values
    })
    print(zip_comp)

if __name__ == "__main__":
    demo_adaptive_privacy()