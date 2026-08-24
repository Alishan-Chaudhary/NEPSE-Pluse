"""
Machine Learning Model Engine for NEPSE Symbols.
Trains an ensemble regressor (GradientBoosting / ExtraTrees) on rich technical indicators.
Generates three dedicated prediction types:
1. Live Prediction (short-horizon momentum + technical signal)
2. Daily Opening & Closing Price Prediction (next session open, close, support, resistance)
3. Next Trading Week Prediction (5-session trajectory Sunday through Thursday)
"""
import os
from datetime import timedelta
import joblib
import numpy as np
from sklearn.ensemble import GradientBoostingRegressor, ExtraTreesRegressor
from sklearn.metrics import mean_absolute_error

import config
import features
import market_hours
import sanitize


class SymbolModel:
    def __init__(self, symbol: str):
        self.symbol = symbol
        self.model = None
        self.trained = False
        self._path = os.path.join(config.MODEL_DIR, f"{symbol}.joblib")
        self._try_load()

    def _try_load(self):
        if os.path.exists(self._path):
            try:
                payload = joblib.load(self._path)
                if isinstance(payload, dict) and payload.get("feature_count") == len(features.FEATURE_NAMES):
                    self.model = payload["model"]
                    self.trained = True
                elif hasattr(payload, "predict"):
                    self.model = payload
                    self.trained = True
            except Exception:
                self.trained = False

    def train(self, prices: list[float]) -> dict:
        prices = sanitize.sanitize_price_series(prices, config.MAX_RELATIVE_PRICE_JUMP)
        X, y = features.build_training_dataset(
            prices, config.LOOKBACK_WINDOW, config.PREDICTION_HORIZON_STEPS
        )
        if len(X) < 15:
            return {"symbol": self.symbol, "status": "skipped", "reason": f"only {len(X)} training rows"}

        split = max(int(len(X) * 0.85), len(X) - 10)
        X_train, X_test = X[:split], X[split:]
        y_train, y_test = y[:split], y[split:]

        # GradientBoosting with Huber loss is robust against NEPSE market volatility and spikes
        model = GradientBoostingRegressor(
            n_estimators=180,
            max_depth=4,
            learning_rate=0.04,
            loss="huber",
            random_state=42,
        )
        model.fit(X_train, y_train)

        mae = None
        if len(X_test) > 0:
            preds = model.predict(X_test)
            mae = float(mean_absolute_error(y_test, preds))

        os.makedirs(config.MODEL_DIR, exist_ok=True)
        try:
            joblib.dump({"model": model, "feature_count": len(features.FEATURE_NAMES), "rows": len(X)}, self._path)
        except Exception:
            pass  # Retain in-memory model if disk write is temporarily locked
        self.model = model
        self.trained = True

        return {
            "symbol": self.symbol,
            "status": "trained",
            "rows": len(X),
            "test_mae_return": round(mae, 4) if mae is not None else None,
        }

    def predict_next_price(self, recent_prices: list[float]) -> dict:
        """Standard live target price wrapper."""
        return self.predict_live(recent_prices)

    def predict_live(self, recent_prices: list[float]) -> dict:
        """Live prediction with expected move, signal, and confidence."""
        recent_prices = sanitize.sanitize_price_series(recent_prices, config.MAX_RELATIVE_PRICE_JUMP)
        last_price = recent_prices[-1]

        if self.trained and len(recent_prices) >= config.LOOKBACK_WINDOW:
            feats = features.build_feature_vector(recent_prices[-config.LOOKBACK_WINDOW :])
            if feats is not None:
                pred_return = float(self.model.predict(np.array([feats]))[0])
                pred_return = max(min(pred_return, 0.08), -0.08)
                predicted_price = round(last_price * (1.0 + pred_return), 2)
                
                # Signal logic based on technical features and predicted return
                rsi_val = feats[11] * 100.0  # RSI feature
                if pred_return > 0.02 and rsi_val < 70:
                    signal = "Strong Buy"
                elif pred_return > 0.005:
                    signal = "Buy"
                elif pred_return < -0.02 and rsi_val > 30:
                    signal = "Strong Sell"
                elif pred_return < -0.005:
                    signal = "Sell"
                else:
                    signal = "Neutral"

                confidence = round(min(max(80 - abs(pred_return) * 200, 55), 92), 1)

                return {
                    "predicted_price": predicted_price,
                    "target_change_pct": round(pred_return * 100, 2),
                    "model_type": "trained",
                    "signal": signal,
                    "confidence": confidence,
                    "rsi": round(rsi_val, 1),
                }

        # Baseline fallback
        baseline_price = self._baseline_predict(recent_prices)
        pct_move = ((baseline_price - last_price) / last_price * 100) if last_price else 0.0
        signal = "Buy" if pct_move > 0.5 else ("Sell" if pct_move < -0.5 else "Neutral")
        return {
            "predicted_price": baseline_price,
            "target_change_pct": round(pct_move, 2),
            "model_type": "baseline",
            "signal": signal,
            "confidence": 60.0,
            "rsi": 50.0,
        }

    def predict_daily(self, recent_prices: list[float], current_price: float = None) -> dict:
        """Daily opening and closing price predictions with expected high/low bounds."""
        recent_prices = sanitize.sanitize_price_series(recent_prices, config.MAX_RELATIVE_PRICE_JUMP)
        ref_price = current_price if current_price is not None else recent_prices[-1]
        live = self.predict_live(recent_prices)
        pred_close = live["predicted_price"]

        # Overnight opening momentum damping (typically gap up/down ~35% of total predicted move)
        expected_diff = pred_close - ref_price
        next_open = round(ref_price + (expected_diff * 0.35), 2)
        
        # Volatility-based support and resistance bounds
        volatility = np.std(np.diff(recent_prices[-15:]) / recent_prices[-15:-1]) if len(recent_prices) >= 15 else 0.015
        volatility = max(volatility, 0.012)
        
        support = round(min(ref_price, next_open, pred_close) * (1.0 - volatility * 1.2), 2)
        resistance = round(max(ref_price, next_open, pred_close) * (1.0 + volatility * 1.2), 2)
        day_trend = "Bullish" if pred_close > ref_price else ("Bearish" if pred_close < ref_price else "Sideways")

        return {
            "next_open": next_open,
            "next_close": pred_close,
            "expected_high": resistance,
            "expected_low": support,
            "trend": day_trend,
            "expected_move_pct": round(((pred_close - ref_price) / ref_price * 100) if ref_price else 0.0, 2),
        }

    def predict_weekly(self, recent_prices: list[float], current_price: float = None) -> dict:
        """Generates 5-session forecast for the next trading week (Sunday through Thursday)."""
        recent_prices = sanitize.sanitize_price_series(recent_prices, config.MAX_RELATIVE_PRICE_JUMP)
        ref_price = current_price if current_price is not None else recent_prices[-1]
        working = list(recent_prices)
        series = []

        # Recursive multi-step forecast
        for _ in range(5):
            pred_step = self.predict_live(working)["predicted_price"]
            series.append(pred_step)
            working.append(pred_step)

        # Build trading dates in Nepal (Sunday through Thursday)
        start = market_hours.now_nepal().date()
        dates = []
        day_names = []
        weekday_map = {6: "Sunday", 0: "Monday", 1: "Tuesday", 2: "Wednesday", 3: "Thursday", 4: "Friday", 5: "Saturday"}
        
        while len(dates) < 5:
            start += timedelta(days=1)
            if start.weekday() in config.TRADING_WEEKDAYS:
                dates.append(start.isoformat())
                day_names.append(weekday_map.get(start.weekday(), ""))

        forecast_days = [
            {"date": d, "day": name, "predicted_close": price}
            for d, name, price in zip(dates, day_names, series)
        ]

        total_week_change = ((series[-1] - ref_price) / ref_price * 100) if ref_price else 0.0
        week_trend = "Bullish" if total_week_change > 0.5 else ("Bearish" if total_week_change < -0.5 else "Consolidation")

        return {
            "days": forecast_days,
            "projected_week_close": series[-1],
            "total_change_pct": round(total_week_change, 2),
            "week_trend": week_trend,
            "target_range": {
                "support": round(min(series) * 0.985, 2),
                "resistance": round(max(series) * 1.015, 2),
            },
        }

    @staticmethod
    def _baseline_predict(recent_prices: list[float]) -> float:
        if len(recent_prices) < 3:
            return round(recent_prices[-1], 2)
        window = recent_prices[-5:]
        avg_step = (window[-1] - window[0]) / max(len(window) - 1, 1)
        last = recent_prices[-1]
        proposed = last + avg_step * 0.5
        max_move = last * 0.04
        proposed = max(min(proposed, last + max_move), last - max_move)
        return round(proposed, 2)

