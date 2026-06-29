import re
import pandas as pd
from typing import List, Dict, Any

class PHIDetector:
    """
    Detect Protected Health Information in real patient data
    """
    
    def __init__(self):
        self.phi_patterns = {
            'names': r'\b[A-Z][a-z]+ [A-Z][a-z]+\b',
            'ssn': r'\b\d{3}-\d{2}-\d{4}\b',
            'phone': r'\b\d{3}[-.]?\d{3}[-.]?\d{4}\b',
            'email': r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',
            'mrn': r'\bMRN[-:]?\s*\d+\b',
            'dates': r'\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b',
            'address': r'\b\d+\s+[A-Za-z]+\s+(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd)\b',
            'zipcode': r'\b\d{5}(?:-\d{4})?\b'
        }
        
    def scan_file(self, filepath: str) -> Dict[str, Any]:
        """
        Scan a file for PHI and return report
        """
        print(f"🔍 Scanning {filepath} for PHI...")
        
        # Read file
        if filepath.endswith('.csv'):
            df = pd.read_csv(filepath)
        else:
            with open(filepath, 'r') as f:
                content = f.read()
                return self._scan_text(content)
        
        # Scan dataframe
        phi_findings = {}
        
        for col in df.columns:
            col_findings = []
            for idx, value in df[col].items():
                if isinstance(value, str):
                    findings = self._scan_text(value)
                    if findings:
                        col_findings.append({
                            'row': idx,
                            'value': value,
                            'findings': findings
                        })
            if col_findings:
                phi_findings[col] = col_findings
        
        return {
            'has_phi': len(phi_findings) > 0,
            'phi_columns': list(phi_findings.keys()),
            'details': phi_findings
        }
    
    def _scan_text(self, text: str) -> Dict[str, List[str]]:
        """Scan text for PHI patterns"""
        findings = {}
        for phi_type, pattern in self.phi_patterns.items():
            matches = re.findall(pattern, str(text))
            if matches:
                findings[phi_type] = matches[:5]  # Limit to first 5 matches
        return findings
    
    def redact_phi(self, text: str) -> str:
        """Replace PHI with [REDACTED]"""
        redacted = str(text)
        for pattern in self.phi_patterns.values():
            redacted = re.sub(pattern, '[REDACTED]', redacted)
        return redacted
    
    def get_report(self, filepath: str) -> str:
        """Generate human-readable report"""
        results = self.scan_file(filepath)
        
        report = []
        report.append("="*60)
        report.append("🔍 PHI DETECTION REPORT")
        report.append("="*60)
        report.append(f"File: {filepath}")
        report.append(f"PHI Detected: {'YES' if results['has_phi'] else 'NO'}")
        
        if results['has_phi']:
            report.append(f"\nColumns with PHI: {', '.join(results['phi_columns'])}")
            report.append("\nSample findings:")
            for col, findings in results['details'].items():
                for f in findings[:2]:  # Show first 2 examples
                    report.append(f"  • {col}: {f['value']}")
        
        return "\n".join(report)
