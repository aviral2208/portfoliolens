"""PortfolioLens Local Server.
Run: python app.py  then open http://127.0.0.1:5000
"""
import os

import analytics as qa
import db
import fx
import market_data as md
import pandas as pd
import recommendations
from flask import Flask, Response, jsonify, request, send_from_directory
from paper_trading import PaperTradingClient

app = Flask(__name__, static_folder="static")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(HERE)

# Initialize database and paper trading client
db.init_db()
paper_client = PaperTradingClient()


def symbols_arg():
    return [s.strip().upper() for s in request.args.get("symbols", "").split(",") if s.strip()]


@app.errorhandler(Exception)
def on_error(e):
    return jsonify({"error": str(e)}), 400


@app.get("/")
def home():
    return send_from_directory("static", "live.html")


@app.get("/dashboard")
def dashboard():
    target = os.path.join(HERE, "PortfolioLens_Dashboard.html")
    if not os.path.exists(target):
        target = os.path.join(ROOT_DIR, "PortfolioLens_Dashboard.html")
    return send_from_directory(os.path.dirname(target), os.path.basename(target))


@app.get("/css/<path:filename>")
def css_route(filename):
    return send_from_directory(os.path.join(HERE, "static", "css"), filename)


@app.get("/js/<path:filename>")
def js_route(filename):
    return send_from_directory(os.path.join(HERE, "static", "js"), filename)


@app.get("/fonts/<path:filename>")
def fonts_route(filename):
    return send_from_directory(os.path.join(HERE, "static", "fonts"), filename)


@app.get("/vendor/<path:filename>")
def vendor_route(filename):
    return send_from_directory(os.path.join(HERE, "static", "vendor"), filename)


# ---- Portfolio Persistence & Holdings Endpoints ----
@app.get("/api/portfolio")
def api_get_portfolio():
    if request.args.get("refresh", "").lower() in ("true", "1"):
        if hasattr(md._DEFAULT_PROVIDER, "clear_memory_cache"):
            md._DEFAULT_PROVIDER.clear_memory_cache()
    base_curr = request.args.get("base", "USD").upper()
    fx_rate, fx_as_of, fx_stale = md._DEFAULT_PROVIDER.fetch_fx_rate()
    holdings = db.get_all_holdings()

    if not holdings:
        return jsonify({
            "holdings": [],
            "base_currency": base_curr,
            "fx_rate": fx_rate,
            "fx_as_of": fx_as_of,
            "total_value": 0.0,
            "total_cost": 0.0,
            "total_unrealized_pl": 0.0,
            "total_unrealized_pl_pct": 0.0,
            "is_stale": False,
            "stale_timestamp": None,
        })

    symbols = [h["symbol"] for h in holdings]
    try:
        px_df = md.fetch_close(symbols, period="1mo")
        is_stale = getattr(px_df, "is_stale", False)
        stale_time = getattr(px_df, "stale_timestamp", None)
    except Exception:
        px_df = pd.DataFrame()
        is_stale = True
        stale_time = "Offline fallback"

    enriched = []
    total_val_base = 0.0
    total_cost_base = 0.0

    for h in holdings:
        sym = h["symbol"]
        qty = float(h["quantity"])
        avg_cost_native = float(h["avg_cost"])
        native_curr = h["currency"]

        sparkline = []
        last_price_native = avg_cost_native
        prev_price_native = avg_cost_native
        day_change_pct = 0.0

        if not px_df.empty and sym in px_df.columns:
            s_close = px_df[sym].dropna()
            if len(s_close) > 0:
                last_price_native = float(s_close.iloc[-1])
                prev_price_native = float(s_close.iloc[-2]) if len(s_close) >= 2 else last_price_native
                day_change_pct = round((last_price_native / prev_price_native - 1) * 100.0, 2) if prev_price_native > 0 else 0.0
                spark_sub = s_close.iloc[-15:]
                sparkline = [round(float(v), 2) for v in spark_sub.values]

        last_price_base = fx.convert_currency(last_price_native, native_curr, base_curr, fx_rate)
        avg_cost_base = fx.convert_currency(avg_cost_native, native_curr, base_curr, fx_rate)

        val_base = qty * last_price_base
        cost_base = qty * avg_cost_base
        unrealized_pl_base = val_base - cost_base
        unrealized_pl_pct = round((unrealized_pl_base / cost_base) * 100.0, 2) if cost_base > 0 else 0.0

        total_val_base += val_base
        total_cost_base += cost_base

        enriched.append({
            "id": h["id"],
            "symbol": sym,
            "market": h["market"],
            "quantity": qty,
            "avg_cost_native": round(avg_cost_native, 2),
            "last_price_native": round(last_price_native, 2),
            "native_currency": native_curr,
            "avg_cost": round(avg_cost_base, 2),
            "last_price": round(last_price_base, 2),
            "value": round(val_base, 2),
            "day_change_pct": day_change_pct,
            "unrealized_pl": round(unrealized_pl_base, 2),
            "unrealized_pl_pct": unrealized_pl_pct,
            "sparkline": sparkline,
            "currency": base_curr,
        })

    for item in enriched:
        item["weight_pct"] = round((item["value"] / total_val_base * 100.0), 2) if total_val_base > 0 else 0.0

    total_pl = total_val_base - total_cost_base
    total_pl_pct = round((total_pl / total_cost_base * 100.0), 2) if total_cost_base > 0 else 0.0

    return jsonify({
        "holdings": enriched,
        "base_currency": base_curr,
        "fx_rate": fx_rate,
        "fx_as_of": fx_as_of,
        "total_value": round(total_val_base, 2),
        "total_cost": round(total_cost_base, 2),
        "total_unrealized_pl": round(total_pl, 2),
        "total_unrealized_pl_pct": total_pl_pct,
        "is_stale": is_stale,
        "stale_timestamp": stale_time,
    })


@app.post("/api/portfolio")
def api_add_holding():
    data = request.get_json(force=True)
    sym = data.get("symbol", "").strip().upper()
    qty = float(data.get("quantity", 0))
    avg_cost = float(data.get("avg_cost", 0))
    market = data.get("market")
    currency = data.get("currency")

    if avg_cost <= 0:
        try:
            q_list, _, _ = md._DEFAULT_PROVIDER.fetch_quotes([sym])
            if q_list and len(q_list) > 0 and q_list[0].get("price"):
                avg_cost = float(q_list[0]["price"])
        except Exception:
            pass

    item = db.add_or_update_holding(sym, qty, avg_cost, market=market, currency=currency)
    return jsonify(item), 201


@app.put("/api/portfolio/<int:holding_id>")
def api_update_holding(holding_id):
    data = request.get_json(force=True)
    qty = data.get("quantity")
    avg_cost = data.get("avg_cost")
    qty_val = float(qty) if qty is not None else None
    cost_val = float(avg_cost) if avg_cost is not None else None
    item = db.update_holding(holding_id, qty_val, cost_val)
    return jsonify(item)


@app.delete("/api/portfolio/<int:holding_id>")
def api_delete_holding(holding_id):
    success = db.delete_holding(holding_id)
    return jsonify({"success": success})


@app.post("/api/portfolio/import")
def api_import_portfolio():
    if "file" in request.files:
        csv_text = request.files["file"].read().decode("utf-8")
    else:
        csv_text = request.get_data(as_text=True)
    count = db.import_holdings_csv(csv_text)
    return jsonify({"imported": count})


@app.get("/api/portfolio/export")
def api_export_portfolio():
    csv_str = db.export_holdings_csv()
    return Response(
        csv_str,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment;filename=portfoliolens_holdings.csv"}
    )


@app.get("/api/recommendations")
def api_recommendations():
    base_curr = request.args.get("base", "USD").upper()
    holdings = db.get_all_holdings()
    recs = recommendations.get_market_recommendations(
        holdings=holdings,
        base_currency=base_curr,
        provider=md._DEFAULT_PROVIDER,
    )
    return jsonify(recs)


# ---- Market Data Quotes & History ----
@app.get("/api/quotes")
def api_quotes():
    syms = symbols_arg()
    if not syms:
        holdings = db.get_all_holdings()
        syms = [h["symbol"] for h in holdings]
    q = md.quotes(syms)
    return jsonify(q)


@app.get("/api/history")
def api_history():
    syms = symbols_arg()
    period = request.args.get("period", "1y")
    source = request.args.get("source", "live").lower()

    if not syms:
        holdings = db.get_all_holdings()
        syms = [h["symbol"] for h in holdings]

    if source == "historical":
        csv_path = os.path.join(ROOT_DIR, "portfoliolens_cleaned.csv")
        if not os.path.exists(csv_path):
            csv_path = "portfoliolens_cleaned.csv"
        df = pd.read_csv(csv_path, parse_dates=["Date"])
        root_syms = [s.replace(".NS", "").replace(".BO", "") for s in syms]
        df_sub = df[df["Symbol"].isin(root_syms)]
        pivot = df_sub.pivot_table(index="Date", columns="Symbol", values="Close").dropna()
        if not pivot.empty:
            norm = pivot.apply(lambda c: c / c.iloc[0] * 100.0)
            series_dict = {}
            for s in syms:
                r_s = s.replace(".NS", "").replace(".BO", "")
                if r_s in norm.columns:
                    series_dict[s] = [round(float(v), 2) for v in norm[r_s]]
            return jsonify({
                "dates": [d.strftime("%Y-%m-%d") for d in norm.index],
                "series": series_dict,
                "source": "historical_kaggle",
                "is_stale": False,
                "stale_timestamp": None,
            })

    px = md.fetch_close(syms, period)
    norm = px.apply(lambda c: c / c.dropna().iloc[0] * 100.0)
    return jsonify({
        "dates": [str(d.date()) for d in norm.index],
        "series": {s: [None if pd.isna(v) else round(float(v), 2) for v in norm[s]] for s in norm.columns},
        "source": "live_yfinance",
        "is_stale": getattr(px, "is_stale", False),
        "stale_timestamp": getattr(px, "stale_timestamp", None),
    })


# ---- Quantitative Analytics Endpoints ----
@app.post("/api/analyze")
def api_analyze():
    body = request.get_json(force=True)
    holdings = body.get("holdings", [])
    period = body.get("period", "1y")

    if not holdings:
        db_holdings = db.get_all_holdings()
        holdings = [{"symbol": h["symbol"], "amount": float(h["quantity"]) * float(h["avg_cost"])} for h in db_holdings]

    results = md.analyze(holdings, period=period)
    return jsonify(results)


@app.get("/api/rolling-corr")
def api_rolling_corr():
    s1 = request.args.get("symbol1", "AAPL")
    s2 = request.args.get("symbol2", "RELIANCE.NS")
    window = int(request.args.get("window", 60))
    px = md.fetch_close([s1, s2], period="2y")
    data = qa.calculate_rolling_correlation(px, s1, s2, window=window)
    return jsonify(data)


@app.get("/api/tail-risk")
def api_tail_risk():
    period = request.args.get("period", "1y")
    db_holdings = db.get_all_holdings()
    if not db_holdings:
        return jsonify({"error": "No holdings available."}), 400
    holdings = [{"symbol": h["symbol"], "amount": float(h["quantity"]) * float(h["avg_cost"])} for h in db_holdings]
    results = md.analyze(holdings, period=period)
    return jsonify(results.get("tail_risk", {}))


@app.get("/api/fx")
def api_fx():
    rate, as_of, is_stale = md._DEFAULT_PROVIDER.fetch_fx_rate()
    return jsonify({
        "rate": rate,
        "as_of": as_of,
        "is_stale": is_stale,
        "base_pair": "INR=X"
    })


@app.get("/api/data-quality")
def api_data_quality():
    json_path = os.path.join(ROOT_DIR, "dashboard_data.json")
    if not os.path.exists(json_path):
        json_path = os.path.join(HERE, "dashboard_data.json")
    if os.path.exists(json_path):
        import json
        with open(json_path, "r") as f:
            d = json.load(f)
        return jsonify(d.get("outliers", {}))
    return jsonify({"error": "Data quality analysis not yet generated."}), 404


# ---- Alpaca Paper Trading Endpoints ----
@app.get("/api/paper/account")
def api_paper_account():
    try:
        acc = paper_client.get_account()
        return jsonify(acc)
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.get("/api/paper/positions")
def api_paper_positions():
    try:
        pos = paper_client.get_positions()
        return jsonify({"positions": pos})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.post("/api/paper/order")
def api_paper_order():
    try:
        body = request.get_json(force=True)
        sym = body["symbol"]
        qty = float(body["quantity"])
        side = body.get("side", "buy")
        res = paper_client.place_order(sym, qty, side)
        return jsonify(res)
    except Exception as e:
        return jsonify({"error": str(e)}), 400


if __name__ == "__main__":
    app.run(debug=True, port=5000)
