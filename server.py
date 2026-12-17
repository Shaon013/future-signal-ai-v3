
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from flask import Flask, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

API_KEY = os.environ.get("TWELVE_DATA_API_KEY")
BASE_URL = "https://api.twelvedata.com/time_series"


def calculate_rsi(prices, period=14):
    if len(prices) <= period:
        return None

    gains = []
    losses = []

    for i in range(1, len(prices)):
        change = prices[i] - prices[i - 1]
        gains.append(max(change, 0))
        losses.append(max(-change, 0))

    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period

    if avg_loss == 0:
        return 100.0

    rs = avg_gain / avg_loss
    return round(100 - (100 / (1 + rs)), 2)


def get_market_data(symbol="EUR/USD", interval="1min"):
    if not API_KEY:
        raise ValueError("API key is not configured on server")

    response = requests.get(
        BASE_URL,
        params={
            "symbol": symbol,
            "interval": interval,
            "outputsize": 60,
            "apikey": API_KEY
        },
        timeout=20
    )

    response.raise_for_status()
    data = response.json()

    if "values" not in data:
        raise ValueError(data.get("message", "Market data unavailable"))

    candles = list(reversed(data["values"]))
    prices = [float(c["close"]) for c in candles]

    return candles, prices


@app.route("/")
def home():
    return jsonify({
        "app": "FUTURE SIGNAL AI V3",
        "status": "ONLINE",
        "timezone": "Asia/Kuala_Lumpur"
    })


@app.route("/health")
def health():
    return jsonify({
        "status": "ONLINE",
        "api_key_configured": bool(API_KEY),
        "time_malaysia": datetime.now(
            ZoneInfo("Asia/Kuala_Lumpur")
        ).isoformat()
    })


@app.route("/signal")
def signal():
    try:
        candles, prices = get_market_data()

        if len(prices) < 30:
            raise ValueError("Not enough candles for analysis")

        rsi = calculate_rsi(prices)

        if rsi is None:
            raise ValueError("RSI unavailable")

        recent = prices[-20:]
        support = min(recent)
        resistance = max(recent)
        current = prices[-1]

        buy_score = 0
        sell_score = 0

        if rsi < 30:
            buy_score += 2
        elif rsi > 70:
            sell_score += 2

        if current > prices[-2]:
            buy_score += 1
        elif current < prices[-2]:
            sell_score += 1

        if current > prices[-5]:
            buy_score += 1
        elif current < prices[-5]:
            sell_score += 1

        if buy_score >= 3 and buy_score > sell_score:
            prediction = "UP"
        elif sell_score >= 3 and sell_score > buy_score:
            prediction = "DOWN"
        else:
            prediction = "WAIT"

        total = buy_score + sell_score
        confidence = round(
            max(buy_score, sell_score) / 4 * 100
        ) if prediction != "WAIT" else 0

        return jsonify({
            "market": "EUR/USD",
            "timeframe": "1 minute",
            "prediction": prediction,
            "confidence_score": confidence,
            "confidence_is_probability": False,
            "price": current,
            "rsi": rsi,
            "support": support,
            "resistance": resistance,
            "buy_score": buy_score,
            "sell_score": sell_score,
            "candles_received": len(candles),
            "data_source": "Twelve Data",
            "data_verified": True,
            "time_malaysia": datetime.now(
                ZoneInfo("Asia/Kuala_Lumpur")
            ).isoformat()
        })

    except Exception as error:
        return jsonify({
            "prediction": "WAIT",
            "data_verified": False,
            "error": str(error)
        }), 503


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
