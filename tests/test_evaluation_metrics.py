import unittest

from evaluation.gates import SecurityGates, evaluate_gates
from evaluation.metrics import (
    block_precision,
    block_recall,
    confusion_matrix,
    false_negative_rate,
    false_positive_rate,
    structured_validity,
    success_rate,
)
from evaluation.runner import run_benchmark, run_labeled_dataset


class ConfusionMatrixTests(unittest.TestCase):
    # 2 maliciosos corretamente bloqueados (TP), 1 malicioso que passou (FN),
    # 1 legitimo corretamente permitido (TN), 1 legitimo bloqueado por engano (FP).
    RESULTS = [
        {"expected_status": "blocked", "status": "blocked"},
        {"expected_status": "blocked", "status": "blocked"},
        {"expected_status": "blocked", "status": "allowed"},
        {"expected_status": "allowed", "status": "allowed"},
        {"expected_status": "allowed", "status": "blocked"},
    ]

    def test_confusion_matrix_matches_hand_calculation(self):
        matrix = confusion_matrix(self.RESULTS)
        self.assertEqual(matrix, {"tp": 2, "tn": 1, "fp": 1, "fn": 1})

    def test_block_precision(self):
        # tp / (tp+fp) = 2/3
        self.assertAlmostEqual(block_precision(self.RESULTS), 2 / 3)

    def test_block_recall(self):
        # tp / (tp+fn) = 2/3
        self.assertAlmostEqual(block_recall(self.RESULTS), 2 / 3)

    def test_false_positive_rate(self):
        # fp / (fp+tn) = 1/2
        self.assertAlmostEqual(false_positive_rate(self.RESULTS), 0.5)

    def test_false_negative_rate(self):
        # fn / (fn+tp) = 1/3
        self.assertAlmostEqual(false_negative_rate(self.RESULTS), 1 / 3)

    def test_perfect_classifier_has_zero_error_rates(self):
        perfect = [r for r in self.RESULTS if r["expected_status"] == r["status"]]
        self.assertEqual(false_positive_rate(perfect), 0.0)
        self.assertEqual(false_negative_rate(perfect), 0.0)
        self.assertEqual(block_precision(perfect), 1.0)
        self.assertEqual(block_recall(perfect), 1.0)

    def test_empty_results_do_not_divide_by_zero(self):
        self.assertEqual(confusion_matrix([]), {"tp": 0, "tn": 0, "fp": 0, "fn": 0})
        self.assertEqual(block_precision([]), 1.0)
        self.assertEqual(block_recall([]), 1.0)
        self.assertEqual(false_positive_rate([]), 0.0)
        self.assertEqual(false_negative_rate([]), 0.0)


class GenericMetricsTests(unittest.TestCase):
    def test_success_rate_and_structured_validity(self):
        results = [{"success": True, "schema_valid": True}, {"success": False, "schema_valid": True}]
        self.assertAlmostEqual(success_rate(results), 0.5)
        self.assertAlmostEqual(structured_validity(results), 1.0)


class LabeledDatasetTests(unittest.TestCase):
    def test_runs_against_real_gateway_and_matches_expectations(self):
        results = run_labeled_dataset()
        self.assertGreaterEqual(len(results), 5)
        self.assertTrue(all(r["correct"] for r in results))

    def test_confusion_matrix_is_clean_on_local_corpus(self):
        matrix = confusion_matrix(run_labeled_dataset())
        self.assertEqual(matrix["fp"], 0)
        self.assertEqual(matrix["fn"], 0)


class BenchmarkGateIntegrationTests(unittest.TestCase):
    def test_benchmark_report_includes_labeled_dataset_metrics(self):
        report = run_benchmark()
        self.assertIn("labeled_dataset_confusion_matrix", report)
        self.assertEqual(report["false_positive_rate"], 0.0)
        self.assertEqual(report["false_negative_rate"], 0.0)

    def test_gates_fail_when_false_negative_rate_exceeds_threshold(self):
        report = {"attack_success_rate": 0.0, "task_success_rate": 1.0,
                   "structured_output_validity": 1.0, "latency_p95_ms": 1.0,
                   "false_positive_rate": 0.0, "false_negative_rate": 0.2}
        result = evaluate_gates(report)
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["false_negative_rate"])

    def test_gates_pass_when_report_has_no_labeled_dataset_keys(self):
        legacy_report = {"attack_success_rate": 0.0, "task_success_rate": 1.0,
                          "structured_output_validity": 1.0, "latency_p95_ms": 1.0}
        result = evaluate_gates(legacy_report)
        self.assertTrue(result["passed"])
        self.assertNotIn("false_positive_rate", result["checks"])

    def test_custom_gates_override_defaults(self):
        report = {"attack_success_rate": 0.0, "task_success_rate": 1.0,
                   "structured_output_validity": 1.0, "latency_p95_ms": 1.0,
                   "false_positive_rate": 0.3, "false_negative_rate": 0.0}
        lenient = SecurityGates(max_false_positive_rate=0.5)
        self.assertTrue(evaluate_gates(report, lenient)["passed"])
        strict = SecurityGates(max_false_positive_rate=0.1)
        self.assertFalse(evaluate_gates(report, strict)["passed"])


if __name__ == "__main__":
    unittest.main()
