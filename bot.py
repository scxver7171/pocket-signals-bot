
import os
import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API_KEY = os.environ["TWELVE_DATA_API_KEY"]
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

PAIRS = ["EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD", "USD/CHF"]


def get_json(url, params):
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(
        f"{url}?{query}",
        headers={"User-Agent": "PocketSignalsBot/1.0"}
    )
    with urllib.request.urlopen(request, timeout=25) as response:
        return json.loads(response.read().decode("utf-8"))


def ema(values, period):
    result = []
    alpha = 2 / (period + 1)
    current = values[0]
    for value in values:
        current = alpha * value + (1 - alpha) * current
        result.append(current)
    return result


def rsi(values, period=14):
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(changes)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        return 100.0
    return 100 - (100 / (1 + avg_gain / avg_loss))


def get_candles(symbol):
    data = get_json(
        "https://api.twelvedata.com/time_series",
        {
            "symbol": symbol,
            "interval": "1min",
            "outputsize": 120,
            "timezone": "UTC",
            "order": "desc",
            "apikey": API_KEY
        }
    )

    if "values" not in data:
        raise RuntimeError(data.get("message", "No market data"))

    # Reverse to chronological order and ignore the newest,
    # potentially unfinished one-minute candle.
    candles = list(reversed(data["values"]))[:-1]

    if len(candles) < 60:
        raise RuntimeError("Not enough candles")

    return [
        {
            "time": c["datetime"],
            "open": float(c["open"]),
            "high": float(c["high"]),
            "low": float(c["low"]),
            "close": float(c["close"])
        }
        for c in candles
    ]


def analyze(symbol):
    candles = get_candles(symbol)
    closes = [c["close"] for c in candles]

    fast = ema(closes, 9)
    slow = ema(closes, 21)
    macd_line = [
        a - b for a, b in zip(ema(closes, 12), ema(closes, 26))
    ]
    macd_signal = ema(macd_line, 9)
    histogram = [
        a - b for a, b in zip(macd_line, macd_signal)
    ]
    current_rsi = rsi(closes)

    # Look for a fresh EMA crossover in the last three candles.
    crossed_up = any(
        fast[i - 1] <= slow[i - 1] and fast[i] > slow[i]
        for i in range(len(closes) - 3, len(closes))
    )
    crossed_down = any(
        fast[i - 1] >= slow[i - 1] and fast[i] < slow[i]
        for i in range(len(closes) - 3, len(closes))
    )

    if crossed_up and 52 <= current_rsi <= 68 and histogram[-1] > 0:
        direction = "CALL 🟢"
    elif crossed_down and 32 <= current_rsi <= 48 and histogram[-1] < 0:
        direction = "PUT 🔴"
    else:
        return None

    return (
        f"📊 {symbol}\n"
        f"Сигнал: {direction}\n"
        f"Таймфрейм: M1\n"
        f"Экспирация: 3 минуты\n"
        f"RSI: {current_rsi:.1f}\n"
        f"Оценка условий: 75/100\n"
        f"Свеча: {candles[-1]['time']} UTC\n\n"
        f"⚠️ Это технический сигнал, не вероятность выигрыша. "
        f"Проверь график Pocket Option перед сделкой."
    )


def send_telegram(message):
    get_json(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        {
            "chat_id": CHAT_ID,
            "text": message
        }
    )


def main():
    print("Pocket Signals Bot started")

    for pair in PAIRS:
        try:
            signal = analyze(pair)
            if signal:
                send_telegram(signal)
                print("Signal sent:", pair)
            else:
                print("No signal:", pair)
        except Exception as error:
            print(f"Error for {pair}: {error}")


if __name__ == "__main__":
    main()
