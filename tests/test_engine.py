from execution_tca_lab.engine import compute_shortfall_bps

def test_compute_shortfall_bps() -> None:
    assert compute_shortfall_bps(10000, 10025, 1000, fee_cents=500) == 25
