"""
PortfolioLens - SQLite Persistence Layer
Handles holdings and transaction records with full CRUD and CSV import/export.
"""
import io
import os
import sqlite3
from datetime import UTC, datetime

import pandas as pd

DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "portfolio.db")


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    if db_path is None:
        db_path = DB_FILE
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str | None = None):
    if db_path is None:
        db_path = DB_FILE
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS holdings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL UNIQUE,
                market TEXT NOT NULL,
                quantity REAL NOT NULL,
                avg_cost REAL NOT NULL,
                currency TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                type TEXT NOT NULL,
                quantity REAL NOT NULL,
                price REAL NOT NULL,
                currency TEXT NOT NULL,
                timestamp TEXT NOT NULL
            )
        """)
        conn.commit()

        # Seed default holdings if empty
        cursor.execute("SELECT COUNT(*) FROM holdings")
        count = cursor.fetchone()[0]
        if count == 0:
            now = datetime.now(UTC).isoformat()
            default_holdings = [
                ("AAPL", "US", 10.0, 175.50, "USD", now, now),
                ("MSFT", "US", 8.0, 395.00, "USD", now, now),
                ("NVDA", "US", 15.0, 122.00, "USD", now, now),
                ("RELIANCE.NS", "India", 20.0, 2850.00, "INR", now, now),
                ("TCS.NS", "India", 15.0, 3920.00, "INR", now, now),
                ("HDFCBANK.NS", "India", 30.0, 1640.00, "INR", now, now),
            ]
            cursor.executemany("""
                INSERT INTO holdings (symbol, market, quantity, avg_cost, currency, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, default_holdings)
            conn.commit()


def get_all_holdings(db_path: str | None = None) -> list[dict]:
    if db_path is None:
        db_path = DB_FILE
    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM holdings ORDER BY market DESC, symbol ASC")
        rows = cursor.fetchall()
        return [dict(r) for r in rows]


def add_or_update_holding(symbol: str, quantity: float, avg_cost: float, market: str | None = None, currency: str | None = None, db_path: str | None = None) -> dict:
    if db_path is None:
        db_path = DB_FILE
    init_db(db_path)
    sym = symbol.strip().upper()
    if not sym:
        raise ValueError("Symbol is required.")
    if quantity <= 0:
        raise ValueError("Quantity must be greater than zero.")
    if avg_cost < 0:
        raise ValueError("Average cost cannot be negative.")

    if market is None:
        market = "India" if sym.endswith(".NS") or sym.endswith(".BO") else "US"
    if currency is None:
        currency = "INR" if market == "India" else "USD"

    now = datetime.now(UTC).isoformat()
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM holdings WHERE symbol = ?", (sym,))
        row = cursor.fetchone()
        if row:
            cursor.execute("""
                UPDATE holdings
                SET quantity = ?, avg_cost = ?, market = ?, currency = ?, updated_at = ?
                WHERE id = ?
            """, (quantity, avg_cost, market, currency, now, row[0]))
            holding_id = row[0]
        else:
            cursor.execute("""
                INSERT INTO holdings (symbol, market, quantity, avg_cost, currency, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (sym, market, quantity, avg_cost, currency, now, now))
            holding_id = cursor.lastrowid

        # Log transaction
        cursor.execute("""
            INSERT INTO transactions (symbol, type, quantity, price, currency, timestamp)
            VALUES (?, 'SET', ?, ?, ?, ?)
        """, (sym, quantity, avg_cost, currency, now))
        conn.commit()

        cursor.execute("SELECT * FROM holdings WHERE id = ?", (holding_id,))
        return dict(cursor.fetchone())


def update_holding(holding_id: int, quantity: float | None = None, avg_cost: float | None = None, db_path: str | None = None) -> dict:
    if db_path is None:
        db_path = DB_FILE
    init_db(db_path)
    now = datetime.now(UTC).isoformat()
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM holdings WHERE id = ?", (holding_id,))
        row = cursor.fetchone()
        if not row:
            raise KeyError(f"Holding with id {holding_id} not found.")

        curr = dict(row)
        new_qty = float(quantity) if quantity is not None else float(curr["quantity"])
        new_cost = float(avg_cost) if avg_cost is not None else float(curr["avg_cost"])

        if new_qty <= 0:
            raise ValueError("Quantity must be greater than zero.")
        if new_cost < 0:
            raise ValueError("Average cost cannot be negative.")

        cursor.execute("""
            UPDATE holdings
            SET quantity = ?, avg_cost = ?, updated_at = ?
            WHERE id = ?
        """, (new_qty, new_cost, now, holding_id))
        conn.commit()
        cursor.execute("SELECT * FROM holdings WHERE id = ?", (holding_id,))
        return dict(cursor.fetchone())


def delete_holding(holding_id: int, db_path: str | None = None) -> bool:
    if db_path is None:
        db_path = DB_FILE
    init_db(db_path)
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM holdings WHERE id = ?", (holding_id,))
        conn.commit()
        return cursor.rowcount > 0


def import_holdings_csv(csv_text: str, db_path: str | None = None) -> int:
    if db_path is None:
        db_path = DB_FILE
    init_db(db_path)
    df = pd.read_csv(io.StringIO(csv_text))
    # Required columns: symbol, quantity, avg_cost
    cols = {c.lower(): c for c in df.columns}
    if "symbol" not in cols or "quantity" not in cols or "avg_cost" not in cols:
        raise ValueError("CSV must contain columns: symbol, quantity, avg_cost")

    count = 0
    for _, row in df.iterrows():
        sym = str(row[cols["symbol"]]).strip().upper()
        qty = float(row[cols["quantity"]])
        cost = float(row[cols["avg_cost"]])
        add_or_update_holding(sym, qty, cost, db_path=db_path)
        count += 1
    return count


def export_holdings_csv(db_path: str | None = None) -> str:
    if db_path is None:
        db_path = DB_FILE
    holdings = get_all_holdings(db_path)
    df = pd.DataFrame(holdings)
    if df.empty:
        df = pd.DataFrame(columns=["symbol", "market", "quantity", "avg_cost", "currency"])
    cols = [c for c in ["symbol", "market", "quantity", "avg_cost", "currency"] if c in df.columns]
    return df[cols].to_csv(index=False)

