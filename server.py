
import os
import time
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from flask import Flask, jsonify, request
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

API_KEY = os.environ.get("TWELVE_DATA_API_KEY")
BASE_URL = "https://api.twelvedata.com/time_series"
TIMEZONE = ZoneInfo("Asia/Kuala_Lumpur")

MARKETS = [
    "EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD",
    "USD/CHF", "USD/CAD", "NZD/USD"
]

CACHE_SECONDS = 900
cache_lock = threading.Lock()

cache = {
    "signals": [],
    "last_refresh": 0,
    "time_malaysia": None
}


def malaysia_time():
    return datetime.now(TIMEZONE).isoformat()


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
        return 100.0 if avg_gain > 0 else 50.0

    rs = avg_gain / avg_loss
    return round(100 - (100 / (1 + rs)), 2)


def get_market_data(symbol):
    if not API_KEY:
        raise ValueError("API key is not configured")

    response = requests.get(
        BASE_URL,
        params={
            "symbol": symbol,
            "interval": "1min",
            "outputsize": 60,
            "apikey": API_KEY
        },
        timeout=20
    )

    if response.status_code == 429:
        raise ValueError("Twelve Data rate limit reached")

    if response.status_code != 200:
        raise ValueError(
            f"Twelve Data HTTP error: {response.status_code}"
        )

    data = response.json()

    if "values" not in data:
        raise ValueError("Market data unavailable from Twelve Data")

    candles = list(reversed(data["values"]))
    prices = [float(c["close"]) for c in candles]

    return candles, prices


def analyze_market(symbol):
    candles, prices = get_market_data(symbol)

    if len(prices) < 30:
        raise ValueError("Not enough candles")

    rsi = calculate_rsi(prices)

    if rsi is None:
        raise ValueError("RSI unavailable")

    current = prices[-1]
    recent = prices[-20:]

    support = min(recent)
    resistance = max(recent)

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
        prediction = "BUY"
    elif sell_score >= 3 and sell_score > buy_score:
        prediction = "SELL"
    else:
        prediction = "WAIT"

    confidence = (
        round(max(buy_score, sell_score) / 4 * 100)
        if prediction != "WAIT" else 0
    )

    return {
        "market": symbol,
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
        "last_candle_time": candles[-1].get("datetime"),
        "data_source": "Twelve Data",
        "data_verified": True,
        "time_malaysia": malaysia_time()
    }


def refresh_cache():
    old_results = {
        item["market"]: item
        for item in cache["signals"]
    }

    results = []

    for symbol in MARKETS:
        try:
            results.append(analyze_market(symbol))
        except Exception as error:
            old = old_results.get(symbol)

            if old and old.get("data_verified"):
                item = dict(old)
                item["cache_notice"] = str(error)
                results.append(item)
            else:
                results.append({
                    "market": symbol,
                    "prediction": "WAIT",
                    "data_verified": False,
                    "error": str(error),
                    "time_malaysia": malaysia_time()
                })

    cache["signals"] = results
    cache["last_refresh"] = time.time()
    cache["time_malaysia"] = malaysia_time()


def get_signals():
    with cache_lock:
        age = time.time() - cache["last_refresh"]

        if not cache["signals"] or age >= CACHE_SECONDS:
            refresh_cache()

        results = cache["signals"]
        age = int(time.time() - cache["last_refresh"])

    successful = sum(
        1 for item in results if item.get("data_verified")
    )

    return {
        "app": "FUTURE SIGNAL AI V3",
        "total_markets": len(MARKETS),
        "successful_markets": successful,
        "signals": results,
        "cache_age_seconds": age,
        "cache_duration_seconds": CACHE_SECONDS,
        "time_malaysia": malaysia_time()
    }


@app.route("/")
def home():
    return jsonify({
        "app": "FUTURE SIGNAL AI V3",
        "status": "ONLINE",
        "markets": MARKETS,
        "cache_minutes": 15,
        "timezone": "Asia/Kuala_Lumpur"
    })


@app.route("/health")
def health():
    return jsonify({
        "status": "ONLINE",
        "api_key_configured": bool(API_KEY),
        "cache_minutes": 15,
        "time_malaysia": malaysia_time()
    })


@app.route("/signals")
def all_signals():
    return jsonify(get_signals())


@app.route("/signal")
def single_signal():
    symbol = request.args.get("symbol", "EUR/USD").upper()

    if symbol not in MARKETS:
        return jsonify({
            "error": "Unsupported market",
            "supported_markets": MARKETS
        }), 400

    data = get_signals()

    for item in data["signals"]:
        if item["market"] == symbol:
            return jsonify(item)

    return jsonify({"error": "Market unavailable"}), 503


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
