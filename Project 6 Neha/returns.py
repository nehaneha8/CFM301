"""Return construction shared by every analysis script.  Reads data/clean/ only.

What each series is (see README_data.md for sources):
    house prices   Teranet-NBC / CREA MLS HPI are PRICE-ONLY repeat-sales / hedonic indices: no rent, no maintenance,
                   no property tax, no financing cost.  "Return" = percentage change of the index.
    tsx            XIC.TO total return = S&P/TSX Composite, price plus distributions reinvested on the ex-date (net of a ~0.06% fee)
    reit           XRE.TO total return = S&P/TSX Capped REIT, same construction (net of a ~0.6% fee)
    reit_vw/ew     REIT index built from individual Canadian REIT total returns (Compustat), no fee, includes delisted REITs
    tbill          3-month GoC T-bill: month t return = (1 + y(t-1))^(1/12) - 1   (yield known at the start of the month)
    rrb            APPROXIMATE Real Return Bond total return from the BoC long real yield (no RRB return index is available):
                   (1 + y(t-1)/12 - D(t-1) * dy(t)) * (1 + CPI inflation(t)) - 1,
                   D = modified duration of a par bond of maturity `rrb_maturity` years (semi-annual).
    inflation      monthly % change of the CPI.  Main: all-items, seasonally adjusted; alternatives in INFL_COLS.
    d10            monthly change of the 10-year GoC yield, in percentage points.
"""
import numpy as np
import pandas as pd
from common import CLEAN, SAMPLE_START, SAMPLE_END

CITIES_TNB = ["c11", "bc_victoria", "bc_vancouver", "ab_calgary", "ab_edmonton", "mb_winnipeg", "on_hamilton",
              "on_toronto", "on_ottawa", "qc_montreal", "qc_quebec_city", "ns_halifax"]
INFL_COLS = {"headline_sa": "cpi_all_sa", "headline_nsa": "cpi_all_nsa", "core_xfe_sa": "cpi_xfe_sa",
             "core_xfe_nsa": "cpi_xfe_nsa", "cpi_trim": "cpi_trim_idx", "cpi_median": "cpi_median_idx"}


def load():
    mkt = pd.read_csv(CLEAN / "market_monthly.csv", index_col=0, parse_dates=True)
    hous = pd.read_csv(CLEAN / "housing_monthly.csv", index_col=0, parse_dates=True)
    con = pd.read_csv(CLEAN / "reit_constructed.csv", index_col=0, parse_dates=True)
    return mkt, hous, con


def mod_duration(y_pct, maturity):
    """Modified duration of a par bond (coupon = yield), semi-annual coupons, y in percent."""
    y = np.asarray(y_pct, dtype=float) / 100
    return (1 - (1 + y / 2) ** (-2 * maturity)) / y


def tbill_monthly(mkt):
    return (1 + mkt.tbill3m.shift(1) / 100) ** (1 / 12) - 1


def rrb_return(mkt, maturity=25.0):
    y = mkt.rrb_real
    infl = mkt.cpi_all_nsa.pct_change(fill_method=None)          # RRB principal is indexed to the NSA all-items CPI
    carry = y.shift(1) / 100 / 12
    price = -mod_duration(y.shift(1), maturity) * (y - y.shift(1)) / 100
    return (1 + carry + price) * (1 + infl) - 1


def build(rrb_maturity=25.0):
    """Monthly return / change panel over the whole available span (not yet cut to the analysis window)."""
    mkt, hous, con = load()
    p = pd.DataFrame(index=mkt.index.union(hous.index))
    p["tbill"] = tbill_monthly(mkt)
    p["tsx"] = mkt.tsx_tr_idx.pct_change(fill_method=None)
    p["reit"] = mkt.reit_tr_idx.pct_change(fill_method=None)
    p["small"] = mkt.small_tr_idx.pct_change(fill_method=None)
    p["reit_vw"] = con.vw
    p["reit_ew"] = con.ew
    p["reit_vw_surv"] = con.vw_surv
    p["reit_ew_surv"] = con.ew_surv
    p["tsx_px"] = mkt.tsx_px_idx.pct_change(fill_method=None)
    p["reit_px"] = mkt.reit_px_idx.pct_change(fill_method=None)
    p["rrb"] = rrb_return(mkt, rrb_maturity)
    p["d10"] = mkt.gb10y.diff()
    p["dlong"] = mkt.gblong.diff()
    for k, c in INFL_COLS.items():
        p[f"pi_{k}"] = mkt[c].pct_change(fill_method=None)
    for k in ("canada", "alberta", "ontario", "british_columbia"):
        p[f"awe_{k}"] = mkt[f"awe_{k}"].pct_change(fill_method=None)
    p["wti"] = mkt.wti_usd.pct_change(fill_method=None)
    for c in hous.columns:
        if c.endswith("pairs") or c.startswith("crea_benchmark"):
            continue
        p[f"h_{c}"] = hous[c].pct_change(fill_method=None)          # h_tnb_c11_sa, h_crea_aggregate_sa, ...
    return p.loc[:SAMPLE_END]


def window(df, start=SAMPLE_START, end=SAMPLE_END):
    return df.loc[start:end]


if __name__ == "__main__":
    b = build()
    b.to_csv(CLEAN / "monthly_returns.csv")
    w = window(b)
    core = ["tbill", "tsx", "reit", "rrb", "d10", "pi_headline_sa", "h_tnb_c11_sa", "h_tnb_c11_smsa", "h_crea_aggregate_sa"]
    print(f"window {w.index.min():%Y-%m}..{w.index.max():%Y-%m}, {len(w)} months")
    print(w[core].describe().T[["count", "mean", "std", "min", "max"]].round(4))
