import base64
import os
import tempfile
import unittest
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from phi_detector import PHIDetector
from synthetic_generator import APPFLSyntheticGenerator, compare_distributions, categorical_distribution_comparison
from adaptive_dp import PrivacyBudget, PersistentPrivacyBudget, private_mean
from privacy_pipeline import read_csv_upload, run_pipeline, validate_dataframe
from homomorphic_encryption import HomomorphicEncryptor, ts
from researcher_tool import analyze_dataset, verify_researcher_password
from ckks_key_store import CKKSKeyStore


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.df = pd.DataFrame({
            "patient_id": ["p1", "p1", "p3", "p4"],
            "name": ["Test User", "Other User", "Person Three", "Person Four"],
            "email": ["a@example.test", "b@example.test", None, "d@example.test"],
            "age": [30, 40, 50, 60], "constant": [7, 7, 7, 7],
            "diagnosis": ["alpha", "beta", None, "alpha"],
        })

    def test_valid_upload_and_invalid_csv(self):
        frame = read_csv_upload(b"age,group\n20,a\n30,b\n", "data.csv")
        self.assertEqual(len(frame), 2)
        with self.assertRaises(ValueError):
            read_csv_upload(b'a,b\n"unterminated,2\n', "data.csv")
        with self.assertRaises(ValueError):
            read_csv_upload(b"age,age\n1,2\n", "data.csv")
        with self.assertRaises(ValueError):
            read_csv_upload(b"", "data.csv")

    def test_empty_dataset_validation(self):
        with self.assertRaises(ValueError):
            validate_dataframe(pd.DataFrame(columns=["age"]))
        report = validate_dataframe(pd.DataFrame({"age": [25, "unknown"]}))
        self.assertEqual(report["mixed_type_values"]["age"], 1)

    def test_phi_detection_redaction_and_no_values(self):
        detector = PHIDetector()
        report = detector.scan_dataframe(self.df)
        self.assertTrue(report["has_phi"])
        self.assertIn("email", report["phi_columns"])
        self.assertNotIn("a@example.test", str(report))
        self.assertNotIn("555-123-4567", detector.redact_phi("call 555-123-4567"))

    def test_phi_categories_with_synthetic_records(self):
        row = {"patient_name": "Alice Example", "phone": "555-123-4567",
               "email": "alice@example.test", "mrn": "MRN: AB12345",
               "ssn": "123-45-6789", "address": "12 Main Street",
               "postal_code": "12345", "date_of_birth": "1980-01-02"}
        report = PHIDetector().scan_dataframe(pd.DataFrame([row]))
        self.assertEqual(set(report["phi_columns"]), set(row))
        self.assertNotIn("Alice Example", str(report))

    def test_distribution_comparison_and_researcher_helpers(self):
        synthetic = pd.DataFrame({"age": [30, 40], "diagnosis": ["a", "b"], "patient_id": ["SYN-1", "SYN-2"]})
        comparison = compare_distributions(synthetic, synthetic)
        self.assertEqual(set(comparison["column"]), {"age", "diagnosis"})
        summary = analyze_dataset(synthetic)
        self.assertEqual(summary["records"], 2)
        self.assertNotIn("patient_id", summary["categorical"])
        self.assertTrue(verify_researcher_password("secret", "secret"))
        self.assertFalse(verify_researcher_password("wrong", "secret"))
        cat = categorical_distribution_comparison(synthetic, synthetic)
        self.assertTrue((cat["original_percent"] == cat["synthetic_percent"]).all())
        self.assertNotIn("patient_id", cat["column"].tolist())

    def test_all_missing_synthetic_column(self):
        frame = pd.DataFrame({"empty": [None, None], "value": [2, 4]})
        generator = APPFLSyntheticGenerator(random_seed=2)
        generator.learn_from_real_data(frame)
        generated = generator.generate_synthetic_data(5)
        self.assertTrue(generated["empty"].isna().all())

    def test_consistent_pseudonym_and_phi_removed(self):
        protected, _ = PHIDetector().deidentify_dataframe(self.df, patient_id_column="patient_id", secret=b"x" * 32)
        self.assertEqual(protected.patient_id.iloc[0], protected.patient_id.iloc[1])
        self.assertNotIn("name", protected)
        self.assertNotIn("email", protected)
        self.assertNotIn("Test User", protected.to_csv(index=False))

    def test_date_shift_and_age_generalization(self):
        frame = pd.DataFrame({"date_of_birth": ["2000-01-01"], "age": [25]})
        protected, _ = PHIDetector().deidentify_dataframe(frame, shift_dates=True, generalize_age=True)
        self.assertEqual(str(protected.date_of_birth.iloc[0].date()), "2000-01-18")
        self.assertEqual(protected.age.iloc[0], "20-29")

    def test_synthetic_safe_missing_constant_and_reproducible(self):
        fit = self.df.drop(columns=["name", "email"])
        a = APPFLSyntheticGenerator(random_seed=4)
        b = APPFLSyntheticGenerator(random_seed=4)
        a.learn_from_real_data(fit)
        b.learn_from_real_data(fit)
        generated = a.generate_synthetic_data(30)
        pd.testing.assert_frame_equal(generated, b.generate_synthetic_data(30))
        self.assertEqual(generated.patient_id.iloc[0], "SYN-000001")
        self.assertNotIn("p1", generated.patient_id.tolist())
        self.assertTrue((generated.constant.dropna() == 7).all())
        self.assertTrue(generated.patient_id.is_unique)
        self.assertNotIn("name", generated)

    def test_epsilon_and_budget_validation(self):
        with self.assertRaises(ValueError):
            APPFLSyntheticGenerator(epsilon=0)
        budget = PrivacyBudget(1.0)
        budget.consume(0.6)
        with self.assertRaises(ValueError):
            budget.consume(0.5)
        result = private_mean([0, 1, 2, 3], 0, 3, 1, np.random.default_rng(1))
        self.assertEqual(result["sensitivity"], 0.75)
        missing_result = private_mean([0, np.nan, 2, 3], 0, 3, 1, np.random.default_rng(1))
        self.assertEqual(missing_result["sensitivity"], 0.75)
        self.assertNotIn("count", missing_result)
        with self.assertRaises(ValueError):
            private_mean([1], 2, 1, 1)

    def test_persistent_privacy_budget_survives_reopen_and_cannot_increase(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "budget.sqlite3"
            budget = PersistentPrivacyBudget(path)
            budget.configure(1.0)
            budget.consume(0.6)
            reopened = PersistentPrivacyBudget(path)
            self.assertAlmostEqual(reopened.snapshot()["remaining"], 0.4)
            self.assertEqual(reopened.configure(5.0)["total"], 1.0)
            with self.assertRaises(ValueError):
                reopened.consume(0.5)

    def test_end_to_end_pipeline_and_failure(self):
        result = run_pipeline(self.df, synthetic_count=12, patient_id_column="patient_id", random_seed=1)
        self.assertEqual(len(result["synthetic"]), 12)
        self.assertNotIn("name", result["synthetic"])
        self.assertFalse(result["encryption"]["enabled"])
        with self.assertRaises(ValueError):
            run_pipeline(pd.DataFrame())

    @unittest.skipIf(ts is None, "TenSEAL unavailable in this environment")
    def test_encryption_homomorphic_mean_and_invalid_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            enc = HomomorphicEncryptor(poly_modulus_degree=8192)
            frame = pd.DataFrame({"value": [2.0, 4.0], "patient_id": ["secret-a", "secret-b"]})
            paths = enc.encrypt_dataframe(frame, ["value"], Path(tmp) / "encrypted", "patient_id")
            self.assertEqual(len(paths), 2)
            public, secret = Path(tmp) / "public", Path(tmp) / "secret"
            enc.save_context(public, secret)
            public_ctx = enc.load_context(public)
            secret_ctx = enc.load_context(secret)
            self.assertFalse(public_ctx.has_secret_key(), "Public context must not contain decryption keys")
            self.assertTrue(secret_ctx.has_secret_key(), "Local secret context must retain the decryption key")
            with self.assertRaises(PermissionError):
                HomomorphicEncryptor.from_secret_context(public)
            with self.assertRaises(ValueError):
                enc.encrypt_vector([])
            with self.assertRaises(ValueError):
                enc.encrypt_dataframe(frame, ["missing"], Path(tmp) / "invalid")
            with self.assertRaises(ValueError):
                enc.encrypt_dataframe(pd.DataFrame({"value": ["not numeric"]}), ["value"], Path(tmp) / "invalid")

            # The aggregation API receives only encrypted record files plus a public context;
            # it has no secret context or plaintext values available during summation/scaling.
            aggregate = enc.compute_encrypted_mean(paths, public_ctx)
            mean = enc.decrypt_vector(aggregate, secret_ctx)
            self.assertAlmostEqual(mean[0], 3.0, places=2)
            with self.assertRaises(PermissionError):
                enc.decrypt_vector(aggregate, public_ctx)
            self.assertNotIn("secret-a", Path(paths[0]).read_text(encoding="utf-8"))
            self.assertNotIn("secret-b", Path(paths[1]).read_text(encoding="utf-8"))

    @unittest.skipIf(ts is None or os.name != "nt", "Requires TenSEAL and Windows ACL tools")
    def test_active_key_store_pipeline_restart_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CKKSKeyStore(Path(tmp) / "ehr-local" / "keys", verify_acl=False)
            key_id = "test-rotation-v1"
            encryptor = HomomorphicEncryptor()
            folder, public_path, secret_path = store.create_version(key_id, encryptor)
            store.activate(key_id)

            # A new store instance models a process/application restart.
            reopened = CKKSKeyStore(store.root, verify_acl=False)
            self.assertEqual(reopened.active_key_id(), key_id)
            public = reopened.load_public_context()
            secret = reopened.load_secret_context(key_id)
            self.assertFalse(public.has_secret_key())
            self.assertTrue(secret.has_secret_key())

            public_encryptor = HomomorphicEncryptor(context=public)
            left = public_encryptor.encrypt_vector([2.0])
            right = public_encryptor.encrypt_vector([6.0])
            total = ts.ckks_vector_from(public, left) + ts.ckks_vector_from(public, right)
            aggregate = (total * 0.5).serialize()
            self.assertAlmostEqual(HomomorphicEncryptor.decrypt_vector(aggregate, secret)[0], 4.0, places=2)
            with self.assertRaises(PermissionError):
                HomomorphicEncryptor.decrypt_vector(aggregate, public)

            result = run_pipeline(self.df, synthetic_count=8, random_seed=3,
                                  encrypt_columns=["age"], output_dir=Path(tmp) / "run",
                                  key_store=reopened)
            self.assertEqual(result["encryption"]["key_id"], key_id)
            self.assertIsNone(result["encryption"].get("secret_context"))
            public_ctx = reopened.load_public_context(key_id)
            ciphertext = HomomorphicEncryptor.compute_encrypted_mean(
                result["encryption"]["records"], public_ctx)
            expected = result["synthetic"]["age"].dropna().mean()
            actual = HomomorphicEncryptor.decrypt_vector(ciphertext, secret)[0]
            self.assertAlmostEqual(actual, expected, places=2)

            # A failed new version must leave the previous active pointer untouched.
            with self.assertRaises(PermissionError):
                reopened.create_version("failed-rotation", HomomorphicEncryptor(context=public))
            self.assertEqual(reopened.active_key_id(), key_id)
            self.assertFalse((store.root / "failed-rotation").exists())
            self.assertTrue(public_path.is_file())
            self.assertTrue(secret_path.is_file())

    @unittest.skipIf(ts is None or os.name != "nt", "Requires TenSEAL and Windows ACL tools")
    def test_missing_or_incompatible_key_store_errors_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CKKSKeyStore(Path(tmp) / "ehr-local" / "keys", verify_acl=False)
            with self.assertRaisesRegex(RuntimeError, "No valid active CKKS key pair"):
                store.active_key_id()
            store.configure_acl()
            with self.assertRaisesRegex(RuntimeError, "public CKKS context is missing"):
                store.load_public_context("missing-version")
            with self.assertRaisesRegex(RuntimeError, "secret CKKS context is missing"):
                store.load_secret_context("missing-version")
            invalid = Path(tmp) / "invalid.context"
            invalid.write_bytes(b"not a serialized CKKS context")
            with self.assertRaisesRegex(RuntimeError, "missing, invalid, or incompatible"):
                HomomorphicEncryptor.load_context(invalid)


if __name__ == "__main__":
    unittest.main()
