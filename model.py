"""
One model per symbol. Predicts the % return N steps ahead from the
current feature vector; the app converts that back to a price.

Uses a GradientBoostingRegressor by default — robust on small/medium
tabular data and doesn't need a GPU. Swap in something heavier (LSTM,
etc.) later by keeping the same save/load/predict interface.

When no trained model exists yet (or too little history), falls back to
a naive baseline (last price, i.e. "no change") so the API always has
something sensible to return, clearly labeled as such.
"""
import os
import joblib
import numpy as np
from sklearn.ensemble import GradientBoostingRegressor

import config
import features
import sanitize


class SymbolModel:
    def __init__(self, symbol: str):
        self.symbol = symbol
        self.model = None
        self.trained = False
        self.source = None
        self._path = os.path.join(config.MODEL_DIR, f"{symbol}.joblib")
        self._try_load()

    def _try_load(self):
        if os.path.exists(self._path):
            try:
                artifact = joblib.load(self._path)
                if not isinstance(artifact, dict) or "model" not in artifact or "source" not in artifact:
                    return
                if artifact.get("feature_names") != features.FEATURE_NAMES:
                    return
                self.model = artifact["model"]
                self.source = artifact["source"]
                self.trained = True
            except Exception:
                self.trained = False

    def train(self, prices: list[float], source: str = "demo") -> dict:
        prices = sanitize.sanitize_price_series(prices, config.MAX_RELATIVE_PRICE_JUMP)
        X, y = features.build_training_dataset(
            prices, config.LOOKBACK_WINDOW, config.PREDICTION_HORIZON_STEPS
        )
        if len(X) < 20:
            return {"symbol": self.symbol, "status": "skipped", "reason": f"only {len(X)} training rows"}

        model = self._fit_model(X, y)
        backtest = self.backtest(prices, source)

        os.makedirs(config.MODEL_DIR, exist_ok=True)
        joblib.dump({"model": model, "source": source, "feature_names": features.FEATURE_NAMES}, self._path)
        self.model = model
        self.source = source
        self.trained = True

        return {
            "symbol": self.symbol,
            "status": "trained",
            "rows": len(X),
            "backtest": backtest,
        }

    @staticmethod
    def _fit_model(X, y):
        model = GradientBoostingRegressor(
            n_estimators=150, max_depth=3, learning_rate=0.05, random_state=42
        )
        model.fit(X, y)
        return model

    def backtest(self, prices: list[float], source: str) -> dict:
        prices = sanitize.sanitize_price_series(prices, config.MAX_RELATIVE_PRICE_JUMP)
        samples = features.build_training_samples(
            prices, config.LOOKBACK_WINDOW, config.PREDICTION_HORIZON_STEPS
        )
        result = {
            "symbol": self.symbol,
            "data_source": source,
            "status": "insufficient_real_data" if source != "live" else "insufficient_data",
            "sufficient_data": False,
            "evaluated_predictions": 0,
            "mae": None,
            "rmse": None,
            "mape": None,
            "direction_accuracy": None,
            "baseline_mae": None,
            "model_beats_baseline": None,
        }
        if source != "live":
            return result

        cutoff = int(len(prices) * 0.8)
        train_samples = [s for s in samples if s["target_index"] < cutoff]
        test_samples = [s for s in samples if s["feature_end"] >= cutoff]
        if len(train_samples) < config.MIN_HISTORY_FOR_MODEL or len(test_samples) < config.MIN_EVALUATION_SAMPLES:
            return result

        train_X = np.array([s["features"] for s in train_samples])
        train_y = np.array([s["target_return"] for s in train_samples])
        test_X = np.array([s["features"] for s in test_samples])
        test_model = self._fit_model(train_X, train_y)
        predicted_prices = np.array([
            s["current_price"] * (1 + float(predicted_return))
            for s, predicted_return in zip(test_samples, test_model.predict(test_X))
        ])
        actual_prices = np.array([s["future_price"] for s in test_samples])
        baseline_prices = np.array([s["current_price"] for s in test_samples])
        metrics = self._metrics(actual_prices, predicted_prices, baseline_prices)
        result.update(metrics)
        result["status"] = "evaluated"
        result["sufficient_data"] = True
        result["evaluated_predictions"] = len(test_samples)
        return result

    @staticmethod
    def _metrics(actual, predicted, baseline) -> dict:
        actual = np.asarray(actual, dtype=float)
        predicted = np.asarray(predicted, dtype=float)
        baseline = np.asarray(baseline, dtype=float)
        errors = actual - predicted
        baseline_errors = actual - baseline
        nonzero = actual != 0
        direction_correct = (
            np.sign(predicted - baseline) == np.sign(actual - baseline)
        )
        return {
            "mae": round(float(np.mean(np.abs(errors))), 4),
            "rmse": round(float(np.sqrt(np.mean(errors ** 2))), 4),
            "mape": round(float(np.mean(np.abs(errors[nonzero] / actual[nonzero])) * 100), 4) if np.any(nonzero) else None,
            "direction_accuracy": round(float(np.mean(direction_correct) * 100), 2),
            "baseline_mae": round(float(np.mean(np.abs(baseline_errors))), 4),
            "model_beats_baseline": bool(np.mean(np.abs(errors)) < np.mean(np.abs(baseline_errors))),
        }

    def predict_next_price(self, recent_prices: list[float]) -> dict:
        """
        Returns {"predicted_price": float, "model_type": "trained"|"baseline"}
        """
        recent_prices = sanitize.sanitize_price_series(recent_prices, config.MAX_RELATIVE_PRICE_JUMP)
        last_price = recent_prices[-1]

        if self.trained and len(recent_prices) >= config.LOOKBACK_WINDOW:
            feats = features.build_feature_vector(recent_prices[-config.LOOKBACK_WINDOW :])
            if feats is not None:
                pred_return = float(self.model.predict(np.array([feats]))[0])
                # clip to a sane range so a noisy model can't output a wild spike
                pred_return = max(min(pred_return, 0.05), -0.05)
                return {
                    "predicted_price": round(last_price * (1 + pred_return), 2),
                    "model_type": "trained",
                }

        # Baseline: gentle extrapolation of the recent trend (exponential
        # moving average slope), used until a real model is trained.
        return {
            "predicted_price": self._baseline_predict(recent_prices),
            "model_type": "baseline",
        }

    @staticmethod
    def _baseline_predict(recent_prices: list[float]) -> float:
        if len(recent_prices) < 3:
            return round(recent_prices[-1], 2)
        window = recent_prices[-5:]
        avg_step = (window[-1] - window[0]) / max(len(window) - 1, 1)
        last = recent_prices[-1]
        # damp the extrapolated step, then clip relative to last price so a
        # noisy short window can't extrapolate into an implausible number
        proposed = last + avg_step * 0.5
        max_move = last * 0.05
        proposed = max(min(proposed, last + max_move), last - max_move)
        return round(proposed, 2)
