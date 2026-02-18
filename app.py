"""
app.py — Flask web server for the Indian Stock Tracker dashboard
"""

import json
import os
import threading
import logging
from datetime import datetime

from flask import Flask, jsonify, render_template, request

from config import (
    FLASK_HOST, FLASK_PORT, FLASK_DEBUG,
    UNIVERSE_MAP, INDEX_MAP, DEFAULT_UNIVERSE, DEFAULT_INDEX
)
from scanner import scan_stocks, save_results, load_results, get_chart_data

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Track scan status
scan_status = {
    "running": False,
    "progress": 0,
    "total": 0,
    "message": "Idle",
    "universe": DEFAULT_UNIVERSE,
    "index": DEFAULT_INDEX,
}


def run_scan_background(universe_key: str, index_key: str):
    """Run the scan in a background thread."""
    global scan_status
    stock_list = UNIVERSE_MAP.get(universe_key, UNIVERSE_MAP[DEFAULT_UNIVERSE])
    scan_status["running"] = True
    scan_status["progress"] = 0
    scan_status["total"] = len(stock_list)
    scan_status["message"] = f"Scanning {len(stock_list)} stocks…"
    scan_status["universe"] = universe_key
    scan_status["index"] = index_key

    def progress_cb(done, total):
        scan_status["progress"] = done
        scan_status["total"] = total

    try:
        results = scan_stocks(stock_list, progress_callback=progress_cb)
        results["universe"] = universe_key
        results["index"] = index_key
        save_results(results)
        scan_status["message"] = (
            f"Done! Scanned {results['scanned']} stocks "
            f"({universe_key.upper()}) at {datetime.now().strftime('%H:%M:%S')}"
        )
    except Exception as e:
        logger.error(f"Scan failed: {e}")
        scan_status["message"] = f"Error: {str(e)}"
    finally:
        scan_status["running"] = False


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/results", methods=["GET"])
def api_results():
    """Return cached scan results."""
    results = load_results()
    if results is None:
        return jsonify({
            "scanned": 0,
            "scan_time": None,
            "universe": DEFAULT_UNIVERSE,
            "index": DEFAULT_INDEX,
            "golden_crosses": [],
            "death_crosses": [],
            "breakouts": [],
            "errors": [],
            "message": "No scan results yet. Click 'Run Scan' to start."
        })
    return jsonify(results)


@app.route("/api/scan", methods=["POST"])
def api_scan():
    """Trigger a fresh scan in the background."""
    if scan_status["running"]:
        return jsonify({"status": "already_running", "message": "Scan is already in progress."}), 409

    body = request.get_json(silent=True) or {}
    universe_key = body.get("universe", DEFAULT_UNIVERSE)
    index_key    = body.get("index",    DEFAULT_INDEX)

    # Validate
    if universe_key not in UNIVERSE_MAP:
        universe_key = DEFAULT_UNIVERSE
    if index_key not in INDEX_MAP:
        index_key = DEFAULT_INDEX

    thread = threading.Thread(
        target=run_scan_background,
        args=(universe_key, index_key),
        daemon=True
    )
    thread.start()
    return jsonify({
        "status": "started",
        "message": f"Scan started: {universe_key.upper()} ({len(UNIVERSE_MAP[universe_key])} stocks)",
        "universe": universe_key,
        "index": index_key,
    })


@app.route("/api/scan/status", methods=["GET"])
def api_scan_status():
    """Return current scan progress."""
    return jsonify(scan_status)


@app.route("/api/chart/<ticker>", methods=["GET"])
def api_chart(ticker):
    """Return OHLCV + EMA data for a specific stock ticker."""
    ticker = ticker.upper()
    if not ticker.endswith(".NS"):
        ticker += ".NS"
    data = get_chart_data(ticker)
    if data is None:
        return jsonify({"error": f"Could not fetch data for {ticker}"}), 404
    return jsonify(data)


@app.route("/api/index/<index_key>", methods=["GET"])
def api_index(index_key):
    """Return OHLCV + EMA data for a market index (nifty or sensex)."""
    index_key = index_key.lower()
    ticker = INDEX_MAP.get(index_key)
    if not ticker:
        return jsonify({"error": f"Unknown index: {index_key}. Use 'nifty' or 'sensex'."}), 404
    data = get_chart_data(ticker)
    if data is None:
        return jsonify({"error": f"Could not fetch data for index {index_key}"}), 404
    data["index_name"] = index_key.upper()
    return jsonify(data)


@app.route("/api/universes", methods=["GET"])
def api_universes():
    """Return available universes and their stock counts."""
    return jsonify({
        k: len(v) for k, v in UNIVERSE_MAP.items()
    })


if __name__ == "__main__":
    os.makedirs("data", exist_ok=True)
    print(f"\n🚀 Indian Stock Tracker running at http://localhost:{FLASK_PORT}\n")
    app.run(host=FLASK_HOST, port=FLASK_PORT, debug=FLASK_DEBUG)
