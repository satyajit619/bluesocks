from __future__ import annotations
"""
scanner.py — Indian Stock Scanner
Detects:
  1. EMA 50/200 Golden Cross (bullish) and Death Cross (bearish)
  2. Price breakouts (close > 52-week high with volume surge)
"""

import json
import os
import time
import logging
from datetime import datetime, date

from typing import Optional
import numpy as np
import pandas as pd
import yfinance as yf

from config import (
    EMA_SHORT, EMA_LONG, EMA_CROSS_LOOKBACK,
    BREAKOUT_VOLUME_MULTIPLIER, DATA_PERIOD, DATA_INTERVAL,
    RESULTS_FILE, NIFTY_50
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def fetch_data(ticker: str) -> Optional[pd.DataFrame]:
    """Download OHLCV data for a ticker. Returns None on failure."""
    try:
        df = yf.download(ticker, period=DATA_PERIOD, interval=DATA_INTERVAL,
                         progress=False, auto_adjust=True)
        if df is None or len(df) < EMA_LONG + 10:
            return None
        df.index = pd.to_datetime(df.index)
        # Flatten MultiIndex columns if present
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        return df
    except Exception as e:
        logger.warning(f"Failed to fetch {ticker}: {e}")
        return None


def compute_emas(df: pd.DataFrame) -> pd.DataFrame:
    """Add EMA50 and EMA200 columns to the dataframe."""
    df = df.copy()
    df["EMA50"] = df["Close"].ewm(span=EMA_SHORT, adjust=False).mean()
    df["EMA200"] = df["Close"].ewm(span=EMA_LONG, adjust=False).mean()
    return df


def detect_ema_crossover(df: pd.DataFrame) -> Optional[str]:
    """
    Returns:
      'golden'  — EMA50 crossed above EMA200 within last EMA_CROSS_LOOKBACK days
      'death'   — EMA50 crossed below EMA200 within last EMA_CROSS_LOOKBACK days
      None      — no recent crossover
    """
    if len(df) < EMA_LONG + EMA_CROSS_LOOKBACK:
        return None

    recent = df.tail(EMA_CROSS_LOOKBACK + 1)
    ema50 = recent["EMA50"].values
    ema200 = recent["EMA200"].values

    for i in range(1, len(recent)):
        prev_diff = ema50[i - 1] - ema200[i - 1]
        curr_diff = ema50[i] - ema200[i]
        if prev_diff < 0 and curr_diff >= 0:
            return "golden"
        if prev_diff > 0 and curr_diff <= 0:
            return "death"
    return None


def detect_breakout(df: pd.DataFrame) -> Optional[dict]:
    """
    Breakout: today's close > highest close of the previous 252 trading days
    AND today's volume > BREAKOUT_VOLUME_MULTIPLIER × 20-day avg volume.
    Returns dict with details or None.
    """
    if len(df) < 252:
        return None

    # Exclude the last row (today) when computing 52-week high
    prev = df.iloc[:-1]
    today = df.iloc[-1]

    high_52w = prev["Close"].max()
    avg_vol_20 = prev["Volume"].tail(20).mean()

    close_today = float(today["Close"])
    vol_today = float(today["Volume"])

    if close_today > high_52w and avg_vol_20 > 0 and vol_today >= BREAKOUT_VOLUME_MULTIPLIER * avg_vol_20:
        return {
            "close": round(close_today, 2),
            "high_52w": round(float(high_52w), 2),
            "pct_above_52w": round((close_today - high_52w) / high_52w * 100, 2),
            "volume": int(vol_today),
            "avg_volume_20d": int(avg_vol_20),
            "volume_ratio": round(vol_today / avg_vol_20, 2),
        }
    return None


def get_chart_data(ticker: str) -> Optional[dict]:
    """Return OHLCV + EMA data for charting a single ticker."""
    df = fetch_data(ticker)
    if df is None:
        return None
    df = compute_emas(df)

    # Keep last 200 rows for chart
    df = df.tail(200).copy()
    df = df.where(pd.notnull(df), None)

    dates = [d.strftime("%Y-%m-%d") for d in df.index]
    return {
        "ticker": ticker,
        "dates": dates,
        "open":   [round(float(v), 2) if v is not None else None for v in df["Open"]],
        "high":   [round(float(v), 2) if v is not None else None for v in df["High"]],
        "low":    [round(float(v), 2) if v is not None else None for v in df["Low"]],
        "close":  [round(float(v), 2) if v is not None else None for v in df["Close"]],
        "volume": [int(v) if v is not None else None for v in df["Volume"]],
        "ema50":  [round(float(v), 2) if v is not None else None for v in df["EMA50"]],
        "ema200": [round(float(v), 2) if v is not None else None for v in df["EMA200"]],
    }


def scan_stocks(stock_list, progress_callback=None) -> dict:
    """
    Scan all stocks and return categorised results.
    progress_callback(done, total) is called after each stock if provided.
    """
    golden_crosses = []
    death_crosses = []
    breakouts = []
    errors = []
    total = len(stock_list)

    for idx, ticker in enumerate(stock_list, 1):
        logger.info(f"[{idx}/{total}] Scanning {ticker}")
        try:
            df = fetch_data(ticker)
            if df is None:
                errors.append(ticker)
                if progress_callback:
                    progress_callback(idx, total)
                continue

            df = compute_emas(df)

            # Latest price info
            latest = df.iloc[-1]
            close = round(float(latest["Close"]), 2)
            date_str = df.index[-1].strftime("%Y-%m-%d")

            # EMA crossover
            cross = detect_ema_crossover(df)
            ema50_val = round(float(df["EMA50"].iloc[-1]), 2)
            ema200_val = round(float(df["EMA200"].iloc[-1]), 2)

            if cross == "golden":
                golden_crosses.append({
                    "ticker": ticker,
                    "close": close,
                    "ema50": ema50_val,
                    "ema200": ema200_val,
                    "signal_date": date_str,
                    "type": "Golden Cross 🟡",
                })
            elif cross == "death":
                death_crosses.append({
                    "ticker": ticker,
                    "close": close,
                    "ema50": ema50_val,
                    "ema200": ema200_val,
                    "signal_date": date_str,
                    "type": "Death Cross 💀",
                })

            # Breakout
            bo = detect_breakout(df)
            if bo:
                bo["ticker"] = ticker
                bo["signal_date"] = date_str
                breakouts.append(bo)

        except Exception as e:
            logger.error(f"Error scanning {ticker}: {e}")
            errors.append(ticker)

        if progress_callback:
            progress_callback(idx, total)

        # Polite delay to avoid rate limiting
        time.sleep(0.3)

    results = {
        "scanned": total,
        "scan_time": datetime.now().isoformat(),
        "golden_crosses": golden_crosses,
        "death_crosses": death_crosses,
        "breakouts": breakouts,
        "errors": errors,
    }
    return results


def save_results(results: dict):
    """Persist results to JSON file."""
    os.makedirs("data", exist_ok=True)
    with open(RESULTS_FILE, "w") as f:
        json.dump(results, f, indent=2, default=str)
    logger.info(f"Results saved to {RESULTS_FILE}")


def load_results() -> Optional[dict]:
    """Load cached results from JSON file."""
    if not os.path.exists(RESULTS_FILE):
        return None
    with open(RESULTS_FILE) as f:
        return json.load(f)


if __name__ == "__main__":
    print("Starting stock scan...")
    results = scan_stocks(NIFTY_50)
    save_results(results)
    print(f"\n✅ Scan complete!")
    print(f"   Scanned:        {results['scanned']} stocks")
    print(f"   Golden Crosses: {len(results['golden_crosses'])}")
    print(f"   Death Crosses:  {len(results['death_crosses'])}")
    print(f"   Breakouts:      {len(results['breakouts'])}")
    print(f"   Errors:         {len(results['errors'])}")
