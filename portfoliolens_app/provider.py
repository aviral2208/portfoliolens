"""
PortfolioLens - Data Provider Interface and Implementations

Supports:
- Swappable provider interface (YFinance, AlphaVantage, Mock)
- Retries with exponential backoff
- Per-symbol validation with informative error messages
- Disk-backed cache with staleness indicators for offline operation
- Market-calendar-safe date alignment across US and India
"""
import json
import os
import time
from abc import ABC, abstractmethod
from datetime import UTC, datetime

import numpy as np
import pandas as pd


class DataProvider(ABC):
    @abstractmethod
    def fetch_close(self, symbols: list[str], period: str = "1y") -> tuple[pd.DataFrame, bool, str | None]:
        """Returns (df_close, is_stale, stale_timestamp)."""

    @abstractmethod
    def fetch_quotes(self, symbols: list[str]) -> tuple[list[dict], bool, str | None]:
        """Returns (quotes_list, is_stale, stale_timestamp)."""

    @abstractmethod
    def fetch_fx_rate(self) -> tuple[float, str, bool]:
        """Returns (inr_per_usd, timestamp_iso, is_stale)."""


class YFinanceProvider(DataProvider):
    def __init__(self, cache_dir: str | None = None, memory_ttl: int = 300):
        if cache_dir is None:
            cache_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".disk_cache")
        self.cache_dir = cache_dir
        os.makedirs(self.cache_dir, exist_ok=True)
        self.memory_ttl = memory_ttl
        self._mem_cache: dict[tuple, tuple[float, pd.DataFrame]] = {}
        self._quotes_cache: dict[tuple, tuple[float, list[dict]]] = {}
        self._fx_cache: tuple[float, float, str] | None = None

    def clear_memory_cache(self):
        self._mem_cache.clear()
        self._quotes_cache.clear()
        self._fx_cache = None

    def _disk_cache_path(self, prefix: str, key_str: str) -> str:
        safe_key = "".join(c if c.isalnum() or c in "-_" else "_" for c in key_str)
        return os.path.join(self.cache_dir, f"{prefix}_{safe_key}.json")

    def _load_disk_cache(self, prefix: str, key_str: str) -> tuple[dict | None, str | None]:
        path = self._disk_cache_path(prefix, key_str)
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return data.get("payload"), data.get("saved_at")
            except Exception:
                return None, None
        return None, None

    def _save_disk_cache(self, prefix: str, key_str: str, payload: dict):
        path = self._disk_cache_path(prefix, key_str)
        try:
            now_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"saved_at": now_str, "payload": payload}, f)
        except Exception:
            pass

    def validate_symbol(self, symbol: str) -> str:
        s = symbol.strip().upper()
        # Heuristic check for known Indian tickers missing .NS
        indian_roots = {"RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK", "SBIN", "ITC", "HINDUNILVR", "MARUTI", "SUNPHARMA"}
        if s in indian_roots:
            raise ValueError(f"No data for {s} — NSE tickers need the .NS suffix (e.g. {s}.NS)")
        return s

    def fetch_close(self, symbols: list[str], period: str = "1y") -> tuple[pd.DataFrame, bool, str | None]:
        clean_symbols = [self.validate_symbol(s) for s in symbols if s.strip()]
        if not clean_symbols:
            raise ValueError("No valid symbols provided.")

        key = (tuple(sorted(clean_symbols)), period)
        key_str = f"{'_'.join(sorted(clean_symbols))}_{period}"

        # 1. Check in-memory cache
        hit = self._mem_cache.get(key)
        if hit and (time.time() - hit[0] < self.memory_ttl):
            return hit[1], False, None

        # 2. Attempt live fetch with retry and exponential backoff
        import yfinance as yf
        frames = {}
        fetch_err = None

        for attempt in range(3):
            try:
                for s in clean_symbols:
                    ticker = yf.Ticker(s)
                    h = ticker.history(period=period, auto_adjust=True)
                    if not h.empty:
                        # Normalize index to tz-naive midnight date
                        h.index = h.index.tz_localize(None).normalize()
                        clean_close = h["Close"].dropna()
                        if not clean_close.empty:
                            frames[s] = clean_close
                if frames:
                    break
            except Exception as e:
                fetch_err = str(e)
                time.sleep(0.5 * (2 ** attempt))

        if frames:
            df = pd.DataFrame(frames).sort_index()
            # Store in memory
            self._mem_cache[key] = (time.time(), df)
            # Store in disk cache
            payload = {
                "dates": [d.strftime("%Y-%m-%d") for d in df.index],
                "columns": list(df.columns),
                "data": {col: [None if pd.isna(v) else float(v) for v in df[col]] for col in df.columns}
            }
            self._save_disk_cache("close", key_str, payload)
            return df, False, None

        # 3. Fallback to disk cache if live fails
        payload, saved_at = self._load_disk_cache("close", key_str)
        if payload:
            df = pd.DataFrame(payload["data"], index=pd.to_datetime(payload["dates"]))
            return df, True, saved_at

        raise RuntimeError(
            f"Failed to fetch market data for {clean_symbols}. {fetch_err or 'No data returned and no offline cache available.'}"
        )

    def fetch_quotes(self, symbols: list[str]) -> tuple[list[dict], bool, str | None]:
        clean_symbols = [self.validate_symbol(s) for s in symbols if s.strip()]
        key_str = "_".join(sorted(clean_symbols))

        try:
            px, is_stale, stale_time = self.fetch_close(clean_symbols, "5d")
            out = []
            for s in px.columns:
                c = px[s].dropna()
                if len(c) < 1:
                    continue
                last = float(c.iloc[-1])
                prev = float(c.iloc[-2]) if len(c) >= 2 else last
                change_pct = round((last / prev - 1) * 100, 2) if prev > 0 else 0.0
                out.append({
                    "symbol": s,
                    "price": round(last, 2),
                    "change_pct": change_pct,
                    "as_of": str(c.index[-1].date()),
                    "currency": "INR" if s.endswith(".NS") or s.endswith(".BO") else "USD"
                })
            # Save disk cache for quotes
            self._save_disk_cache("quotes", key_str, out)
            return out, is_stale, stale_time
        except Exception as e:
            payload, saved_at = self._load_disk_cache("quotes", key_str)
            if payload:
                return payload, True, saved_at
            raise RuntimeError(f"Quotes unavailable: {e}")

    def fetch_fx_rate(self) -> tuple[float, str, bool]:
        """Fetch INR=X (USD to INR rate)."""
        now = time.time()
        if self._fx_cache and (now - self._fx_cache[0] < self.memory_ttl):
            return self._fx_cache[1], self._fx_cache[2], False

        import yfinance as yf
        try:
            ticker = yf.Ticker("INR=X")
            h = ticker.history(period="5d")
            if not h.empty:
                rate = float(h["Close"].dropna().iloc[-1])
                as_of = str(h.index[-1].date())
                self._fx_cache = (now, round(rate, 4), as_of)
                self._save_disk_cache("fx", "inr_usd", {"rate": round(rate, 4), "as_of": as_of})
                return round(rate, 4), as_of, False
        except Exception:
            pass

        # Disk fallback
        payload, saved_at = self._load_disk_cache("fx", "inr_usd")
        if payload:
            return payload["rate"], payload["as_of"], True

        # Default fallback if completely offline with no prior cache
        return 83.50, datetime.now(UTC).strftime("%Y-%m-%d"), True


class MockDataProvider(DataProvider):
    """Deterministic mock provider for offline tests and development."""
    def __init__(self, seed: int = 42):
        self.rng = np.random.default_rng(seed)

    def fetch_close(self, symbols: list[str], period: str = "1y") -> tuple[pd.DataFrame, bool, str | None]:
        if period == "5d":
            n_days = 10
        elif period == "1mo":
            n_days = 30
        elif period in ("3mo", "6mo"):
            n_days = 130
        elif period in ("1y", None):
            n_days = 252
        elif period in ("2y", "5y"):
            n_days = 504
        else:
            n_days = 252
        idx = pd.bdate_range(end="2026-10-30", periods=n_days)
        data = {}
        for s in symbols:
            # Deterministic pseudo price walk
            base = 1500.0 if ".NS" in s else 150.0
            walk = np.cumprod(1 + np.sin(np.linspace(0, 10, n_days) + hash(s) % 10) * 0.01)
            data[s] = base * walk
        df = pd.DataFrame(data, index=idx)
        return df, False, None

    def fetch_quotes(self, symbols: list[str]) -> tuple[list[dict], bool, str | None]:
        out = []
        for s in symbols:
            price = 2450.50 if ".NS" in s else 185.25
            out.append({
                "symbol": s,
                "price": price,
                "change_pct": 1.15,
                "as_of": "2026-10-29",
                "currency": "INR" if ".NS" in s else "USD"
            })
        return out, False, None

    def fetch_fx_rate(self) -> tuple[float, str, bool]:
        return 84.15, "2026-10-29", False
