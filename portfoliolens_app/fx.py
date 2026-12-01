"""
PortfolioLens - Foreign Exchange (FX) Conversion Engine
Provides live USD/INR conversions with timestamped rates.
"""


def convert_currency(amount: float, from_curr: str, to_curr: str, inr_per_usd: float) -> float:
    from_curr = from_curr.upper()
    to_curr = to_curr.upper()

    if from_curr == to_curr:
        return amount

    if from_curr == "USD" and to_curr == "INR":
        return amount * inr_per_usd
    elif from_curr == "INR" and to_curr == "USD":
        return amount / inr_per_usd if inr_per_usd > 0 else 0.0
    else:
        # Pass-through if unknown
        return amount
