import unittest
from unittest.mock import patch

import features
from model import SymbolModel


class PredictionPipelineTests(unittest.TestCase):
    def test_features_end_before_future_target(self):
        samples = features.build_training_samples(list(range(1, 101)), 20, 5)
        self.assertTrue(samples)
        self.assertTrue(all(sample["feature_end"] < sample["target_index"] for sample in samples))
        self.assertEqual(samples[0]["feature_end"], 20)
        self.assertEqual(samples[0]["target_index"], 25)

    def test_chronological_backtest_boundary_has_no_leakage(self):
        prices = list(range(1, 201))
        samples = features.build_training_samples(prices, 20, 5)
        cutoff = int(len(prices) * 0.8)
        train = [sample for sample in samples if sample["target_index"] < cutoff]
        test = [sample for sample in samples if sample["feature_end"] >= cutoff]
        self.assertLess(max(sample["target_index"] for sample in train), cutoff)
        self.assertGreaterEqual(min(sample["feature_end"] for sample in test), cutoff)

    def test_metrics_and_zero_safe_mape(self):
        metrics = SymbolModel._metrics(
            actual=[110.0, 90.0, 0.0],
            predicted=[105.0, 95.0, 1.0],
            baseline=[100.0, 100.0, 0.0],
        )
        self.assertEqual(metrics["mae"], 3.6667)
        self.assertEqual(metrics["rmse"], 4.1231)
        self.assertEqual(metrics["mape"], 5.0505)
        self.assertEqual(metrics["direction_accuracy"], 66.67)
        self.assertEqual(metrics["baseline_mae"], 6.6667)
        self.assertTrue(metrics["model_beats_baseline"])

    def test_demo_backtest_never_reports_real_metrics(self):
        result = SymbolModel("TEST").backtest(list(range(1, 201)), "demo")
        self.assertEqual(result["status"], "insufficient_real_data")
        self.assertEqual(result["data_source"], "demo")
        self.assertIsNone(result["mae"])
        self.assertIsNone(result["baseline_mae"])

    def test_training_history_requests_one_source_only(self):
        import config
        import data_loader

        with patch.object(config, "HISTORICAL_DATA_SOURCE", "demo"), patch(
            "database.get_snapshot_records", return_value=[]
        ) as get_records:
            data_loader.load_training_records("TEST")
        get_records.assert_called_once_with("TEST", source="demo")

    def test_performance_api_returns_source_safe_metric_contract(self):
        from app import app

        payload = app.test_client().get("/api/performance/NABIL").get_json()
        self.assertEqual(
            set(payload),
            {
                "symbol", "data_source", "status", "sufficient_data",
                "evaluated_predictions", "mae", "rmse", "mape",
                "direction_accuracy", "baseline_mae", "model_beats_baseline",
            },
        )
        self.assertEqual(payload["status"], "insufficient_real_data")
        self.assertIsNone(payload["rmse"])


if __name__ == "__main__":
    unittest.main()
