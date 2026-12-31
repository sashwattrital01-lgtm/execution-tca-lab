from decimal import Decimal

def compute_shortfall_bps(
    arrival_price_cents: int,
    exec_price_cents: int,
    shares: int,
    fee_cents: int = 0,
) -> int:
    if arrival_price_cents <= 0 or shares <= 0:
        raise ValueError("arrival_price_cents and shares must be positive")
    notional = Decimal(arrival_price_cents) * Decimal(shares)
    shortfall_cents = (Decimal(exec_price_cents) - Decimal(arrival_price_cents)) * Decimal(shares) + Decimal(fee_cents)
    return int(((shortfall_cents / notional) * Decimal("10000")).quantize(Decimal("1")))
