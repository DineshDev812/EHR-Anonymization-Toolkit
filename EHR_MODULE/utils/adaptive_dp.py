"""Laplace mechanism for bounded numeric means, with sequential composition."""
from __future__ import annotations

import numpy as np
import pandas as pd
import sqlite3
from pathlib import Path


class PrivacyBudget:
    def __init__(self, total_epsilon: float):
        if not np.isfinite(total_epsilon) or total_epsilon <= 0:
            raise ValueError("Total epsilon must be finite and greater than zero.")
        self.total = float(total_epsilon)
        self.spent = 0.0

    def consume(self, epsilon: float):
        if not np.isfinite(epsilon) or epsilon <= 0:
            raise ValueError("Query epsilon must be finite and greater than zero.")
        if self.spent + epsilon > self.total + 1e-12:
            raise ValueError("Privacy budget exceeded.")
        self.spent += float(epsilon)


class PersistentPrivacyBudget:
    """Atomic local epsilon ledger persisted across browser/server restarts.

    Stores only one configured epsilon total and cumulative spend; no dataset
    names, contents, or query values are persisted.
    """
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else Path(__file__).resolve().parent / ".private" / "dp_budget.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=10)
        try:
            connection.execute("CREATE TABLE IF NOT EXISTS budget (id INTEGER PRIMARY KEY CHECK(id=1), total REAL NOT NULL, spent REAL NOT NULL)")
            connection.commit()
        finally:
            connection.close()

    def configure(self, total_epsilon: float) -> dict:
        if not np.isfinite(total_epsilon) or total_epsilon <= 0:
            raise ValueError("Total epsilon must be finite and greater than zero.")
        connection = sqlite3.connect(self.path, timeout=10)
        try:
            connection.execute("INSERT OR IGNORE INTO budget(id,total,spent) VALUES(1,?,0)", (float(total_epsilon),))
            # A later pipeline run may keep or lower the limit, never increase it.
            connection.execute("UPDATE budget SET total=MIN(total,?) WHERE id=1", (float(total_epsilon),))
            connection.commit()
        finally:
            connection.close()
        return self.snapshot()

    def snapshot(self) -> dict | None:
        connection = sqlite3.connect(self.path, timeout=10)
        try:
            row = connection.execute("SELECT total,spent FROM budget WHERE id=1").fetchone()
        finally:
            connection.close()
        return None if row is None else {"total": float(row[0]), "spent": float(row[1]),
                                         "remaining": max(0.0, float(row[0]) - float(row[1]))}

    def consume(self, epsilon: float) -> dict:
        if not np.isfinite(epsilon) or epsilon <= 0:
            raise ValueError("Query epsilon must be finite and greater than zero.")
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT total,spent FROM budget WHERE id=1").fetchone()
            if row is None:
                connection.rollback()
                raise ValueError("Configure the session privacy budget before releasing a query.")
            total, spent = map(float, row)
            if spent + float(epsilon) > total + 1e-12:
                connection.rollback()
                raise ValueError("Privacy budget exceeded.")
            connection.execute("UPDATE budget SET spent=? WHERE id=1", (spent + float(epsilon),))
            connection.commit()
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise
        finally:
            connection.close()
        return self.snapshot()


def private_mean(values, lower: float, upper: float, epsilon: float, rng=None) -> dict:
    """Release a Laplace-DP mean after clipping to caller-provided public bounds.

    Requires an independent contribution per row. The bounds must be chosen
    independently of this dataset for the stated sensitivity to hold.
    """
    if not np.isfinite(lower) or not np.isfinite(upper) or lower >= upper:
        raise ValueError("Bounds must be finite and lower must be less than upper.")
    if not np.isfinite(epsilon) or epsilon <= 0:
        raise ValueError("Epsilon must be finite and greater than zero.")
    series = pd.to_numeric(pd.Series(values), errors="coerce")
    if series.notna().sum() == 0:
        raise ValueError("No numeric values are available for this statistic.")
    # Impute missing rows to a public midpoint so the denominator remains the
    # fixed table size; publishing the non-missing count would leak information.
    series = series.fillna((lower + upper) / 2.0)
    clipped = series.clip(lower, upper)
    sensitivity = (upper - lower) / len(clipped)
    generator = rng or np.random.default_rng()
    noisy = float(clipped.mean() + generator.laplace(0.0, sensitivity / epsilon))
    return {"mean": noisy, "epsilon": float(epsilon),
            "sensitivity": float(sensitivity), "bounds": [float(lower), float(upper)],
            "mechanism": "Laplace mechanism on clipped mean"}


class AdaptiveDifferentialPrivacy:
    """Compatibility wrapper; DP is only provided for aggregate means."""
    def __init__(self, epsilon: float = 1.0, seed: int | None = None):
        self.budget = PrivacyBudget(epsilon)
        self.rng = np.random.default_rng(seed)
        self.noise_added_log = []

    def privatize_means(self, df: pd.DataFrame, bounds: dict[str, tuple[float, float]]) -> dict:
        if not bounds:
            raise ValueError("Provide public clipping bounds for at least one numeric column.")
        allocation = self.budget.total / len(bounds)
        result = {}
        for col, (lower, upper) in bounds.items():
            if col not in df or not pd.api.types.is_numeric_dtype(df[col]):
                raise ValueError("Every selected column must exist and be numeric.")
            self.budget.consume(allocation)
            result[col] = private_mean(df[col], lower, upper, allocation, self.rng)
        self.noise_added_log = [{"column": k, **v} for k, v in result.items()]
        return result

    def anonymize_dataframe(self, df: pd.DataFrame, patient_id_col=None):
        raise NotImplementedError("Patient-level noise is not a formal DP guarantee. Use privatize_means() with public bounds.")

    def get_privacy_report(self):
        return f"Formal mechanism: bounded mean + Laplace noise. Epsilon spent: {self.budget.spent:g} / {self.budget.total:g}. Bounds must be public and fixed before seeing the dataset."
