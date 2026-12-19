"""Distribution-based synthetic record generator (experimental; not DP)."""
from __future__ import annotations

import re
import numpy as np
import pandas as pd

DIRECT_IDENTIFIER = re.compile(r"name|email|phone|ssn|social.?security|mrn|medical.?record|address|street|date.?of.?birth|^dob$", re.I)
ID_COLUMN = re.compile(r"^(patient.?id|record.?id|id)$", re.I)


class APPFLSyntheticGenerator:
    """Fit simple marginals, then sample new records using a reproducible RNG.

    This is a distributional resampler, not a privacy-preserving synthetic-data
    guarantee. Do not use it as a substitute for formal validation or DP.
    """
    def __init__(self, epsilon: float = 1.0, random_seed: int | None = None):
        if not np.isfinite(epsilon) or epsilon <= 0:
            raise ValueError("epsilon must be a finite positive number.")
        self.epsilon = float(epsilon)
        self.rng = np.random.default_rng(random_seed)
        self.random_seed = random_seed
        self.stats: dict[str, dict] = {}
        self.columns: list[str] = []

    def learn_from_real_data(self, real_df: pd.DataFrame):
        if real_df.empty:
            raise ValueError("Cannot learn from an empty dataset.")
        self.stats = {}
        self.columns = list(real_df.columns)
        for col in real_df.columns:
            if DIRECT_IDENTIFIER.search(str(col)):
                continue
            series = real_df[col]
            numeric = pd.to_numeric(series, errors="coerce")
            if numeric.notna().sum() and numeric.notna().sum() >= series.notna().sum() * 0.9:
                values = numeric.dropna().to_numpy(dtype=float)
                self.stats[col] = {"type": "numeric", "mean": float(values.mean()),
                                   "std": float(values.std(ddof=0)), "min": float(values.min()),
                                   "max": float(values.max()), "missing_rate": float(series.isna().mean()),
                                   "integer": bool(np.all(np.isclose(values, np.round(values))))}
            else:
                values = series.dropna().astype(str)
                # Do not memorize near-unique text (free text, names, notes, etc.).
                if values.nunique() > max(20, int(len(values) * 0.5)):
                    continue
                counts = values.value_counts(normalize=True)
                self.stats[col] = {"type": "categorical", "categories": counts.index.tolist(),
                                   "probabilities": counts.to_numpy(dtype=float),
                                   "missing_rate": float(series.isna().mean())}
        if not self.stats:
            raise ValueError("No non-identifier columns are suitable for synthesis.")
        return self.stats

    def generate_synthetic_data(self, num_patients: int = 1000) -> pd.DataFrame:
        if not self.stats:
            raise ValueError("Call learn_from_real_data before generation.")
        if not isinstance(num_patients, int) or not 1 <= num_patients <= 100_000:
            raise ValueError("Record count must be between 1 and 100000.")
        data = {}
        for col, spec in self.stats.items():
            if spec["type"] == "numeric":
                if spec["min"] == spec["max"]:
                    values = np.full(num_patients, spec["min"], dtype=float)
                else:
                    values = self.rng.normal(spec["mean"], spec["std"], num_patients) if spec["std"] else np.full(num_patients, spec["mean"])
                    values = np.clip(values, spec["min"], spec["max"])
                if spec["integer"]:
                    values = np.rint(values).astype("int64")
                mask = self.rng.random(num_patients) < spec["missing_rate"]
                data[col] = pd.Series(values, dtype="Float64" if mask.any() else None).mask(mask, pd.NA).to_numpy()
            else:
                if not spec["categories"]:
                    data[col] = [pd.NA] * num_patients
                    continue
                values = self.rng.choice(spec["categories"], num_patients, p=spec["probabilities"])
                mask = self.rng.random(num_patients) < spec["missing_rate"]
                values = values.astype(object)
                values[mask] = pd.NA
                data[col] = values
        data["patient_id"] = [f"SYN-{i:06d}" for i in range(1, num_patients + 1)]
        result = pd.DataFrame(data)
        # Hard-stop direct identifier-like output columns.
        forbidden = [c for c in result.columns if DIRECT_IDENTIFIER.search(str(c)) and not ID_COLUMN.match(str(c))]
        if forbidden:
            result = result.drop(columns=forbidden)
        return result

    def save_synthetic_data(self, df: pd.DataFrame, filename: str):
        df.to_csv(filename, index=False)
        return filename


def compare_distributions(original: pd.DataFrame, synthetic: pd.DataFrame) -> pd.DataFrame:
    """Return value-free marginal comparisons for shared, non-identifier fields."""
    rows = []
    for col in original.columns.intersection(synthetic.columns):
        if DIRECT_IDENTIFIER.search(str(col)) or ID_COLUMN.match(str(col)):
            continue
        left, right = original[col], synthetic[col]
        left_num, right_num = pd.to_numeric(left, errors="coerce"), pd.to_numeric(right, errors="coerce")
        if left_num.notna().any() and right_num.notna().any():
            rows.append({"column": col, "kind": "numeric", "original_mean": left_num.mean(),
                         "synthetic_mean": right_num.mean(), "original_std": left_num.std(),
                         "synthetic_std": right_num.std()})
        else:
            left_mode = left.dropna().astype(str).mode()
            right_mode = right.dropna().astype(str).mode()
            rows.append({"column": col, "kind": "categorical",
                         "original_top_category": left_mode.iloc[0] if len(left_mode) else None,
                         "synthetic_top_category": right_mode.iloc[0] if len(right_mode) else None,
                         "original_missing_rate": left.isna().mean(),
                         "synthetic_missing_rate": right.isna().mean()})
    return pd.DataFrame(rows)


def categorical_distribution_comparison(original: pd.DataFrame, synthetic: pd.DataFrame,
                                         max_categories: int = 10) -> pd.DataFrame:
    """Return top-category percentage comparisons without including IDs."""
    rows = []
    for col in original.columns.intersection(synthetic.columns):
        if DIRECT_IDENTIFIER.search(str(col)) or ID_COLUMN.match(str(col)):
            continue
        left, right = original[col], synthetic[col]
        if (pd.to_numeric(left, errors="coerce").notna().sum() > 0 and
                pd.to_numeric(right, errors="coerce").notna().sum() > 0):
            continue
        left_counts = left.dropna().astype(str).value_counts(normalize=True)
        right_counts = right.dropna().astype(str).value_counts(normalize=True)
        categories = list(dict.fromkeys(list(left_counts.head(max_categories).index) +
                                        list(right_counts.head(max_categories).index)))
        for category in categories:
            rows.append({"column": str(col), "category": category,
                         "original_percent": float(left_counts.get(category, 0.0) * 100),
                         "synthetic_percent": float(right_counts.get(category, 0.0) * 100)})
    return pd.DataFrame(rows)
