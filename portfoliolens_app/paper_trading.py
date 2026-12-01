"""
PortfolioLens - Alpaca Paper Trading Integration
Strictly restricted to Alpaca Paper Trading environment.
Hard refusal if any non-paper base URL is configured.
Controlled via ENABLE_PAPER_TRADING feature flag.
"""
import os

import requests

PAPER_BASE_URL = "https://paper-api.alpaca.markets"


class PaperTradingClient:
    def __init__(self):
        self.enabled = os.getenv("ENABLE_PAPER_TRADING", "false").lower() in ("true", "1", "yes")
        self.api_key = os.getenv("APCA_API_KEY_ID", "")
        self.api_secret = os.getenv("APCA_API_SECRET_KEY", "")
        self.base_url = os.getenv("APCA_API_BASE_URL", PAPER_BASE_URL).rstrip("/")

        # Hard refusal if not pointing strictly to Alpaca paper endpoint
        if not self.base_url.startswith("https://paper-api.alpaca.markets"):
            raise ValueError(
                f"SECURITY VIOLATION: Non-paper Alpaca URL detected ({self.base_url}). "
                "PortfolioLens strictly permits paper trading only at https://paper-api.alpaca.markets"
            )

    def _headers(self) -> dict:
        return {
            "APCA-API-KEY-ID": self.api_key,
            "APCA-API-SECRET-KEY": self.api_secret,
            "Content-Type": "application/json",
        }

    def get_account(self) -> dict:
        if not self.enabled:
            return {"enabled": False, "message": "Paper trading is disabled. Set ENABLE_PAPER_TRADING=true in .env to enable."}
        if not self.api_key or not self.api_secret:
            return {"enabled": True, "configured": False, "message": "Alpaca API keys are missing in .env"}

        url = f"{self.base_url}/v2/account"
        r = requests.get(url, headers=self._headers(), timeout=10)
        if not r.ok:
            raise RuntimeError(f"Alpaca API error: {r.status_code} {r.text}")
        data = r.json()
        return {
            "enabled": True,
            "configured": True,
            "account_number": data.get("account_number"),
            "status": data.get("status"),
            "currency": data.get("currency"),
            "cash": round(float(data.get("cash", 0)), 2),
            "portfolio_value": round(float(data.get("portfolio_value", 0)), 2),
            "buying_power": round(float(data.get("buying_power", 0)), 2),
        }

    def get_positions(self) -> list[dict]:
        if not self.enabled or not self.api_key:
            return []

        url = f"{self.base_url}/v2/positions"
        r = requests.get(url, headers=self._headers(), timeout=10)
        if not r.ok:
            raise RuntimeError(f"Alpaca API error: {r.status_code} {r.text}")
        positions = r.json()
        return [
            {
                "symbol": p.get("symbol"),
                "qty": float(p.get("qty", 0)),
                "market_value": round(float(p.get("market_value", 0)), 2),
                "cost_basis": round(float(p.get("cost_basis", 0)), 2),
                "unrealized_pl": round(float(p.get("unrealized_pl", 0)), 2),
                "current_price": round(float(p.get("current_price", 0)), 2),
            }
            for p in positions
        ]

    def place_order(self, symbol: str, qty: float, side: str, order_type: str = "market", time_in_force: str = "day") -> dict:
        if not self.enabled:
            raise RuntimeError("Paper trading is disabled. Set ENABLE_PAPER_TRADING=true in .env to enable.")
        if not self.api_key or not self.api_secret:
            raise RuntimeError("Missing APCA_API_KEY_ID or APCA_API_SECRET_KEY in environment.")

        # Hard guard against non-paper URLs
        if not self.base_url.startswith("https://paper-api.alpaca.markets"):
            raise ValueError("SECURITY VIOLATION: Refusing order submission outside of Alpaca paper API.")

        payload = {
            "symbol": symbol.strip().upper(),
            "qty": qty,
            "side": side.lower(),
            "type": order_type.lower(),
            "time_in_force": time_in_force.lower(),
        }
        url = f"{self.base_url}/v2/orders"
        r = requests.post(url, headers=self._headers(), json=payload, timeout=10)
        if not r.ok:
            raise RuntimeError(f"Order submission failed: {r.status_code} - {r.text}")
        return r.json()
