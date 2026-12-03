"""Step 1: (re)fetch public series if missing, clean every source, align to month-end, write data/clean/*.

Outputs (data/clean/):
    market_monthly.csv        month-end ETF/index levels, yields, CPI, earnings, oil
    housing_monthly.csv       Teranet-NBC and CREA MLS HPI, monthly
    reit_stocks_monthly.csv   security-month total returns of Canadian-listed REITs (winsorised)
    reit_constructed.csv      equal- and value-weighted REIT indices built from those securities
    sfs_clean.csv             Survey of Financial Security, tidy, numeric
output/cleaning_log.csv      number of observations touched by each cleaning step

Everything here reads data/raw/ only (after fetch_public.fetch_all(), which skips files already present).
"""
import numpy as np
import pandas as pd
from common import RAW, CLEAN, OUT, CleaningLog, winsorize, WINSOR
from fetch_public import fetch_all

LAST_FULL_MONTH = "2026-11"          # data run to 2026-12-01/02, so December is partial and is dropped
log = CleaningLog()


def me(x):
    """Month-end timestamp for any date-like."""
    return pd.DatetimeIndex(pd.to_datetime(x)).to_period("M").to_timestamp("M")


def month_end_last(s, name, dataset):
    """Last available observation in each calendar month; logs how many daily/weekly rows were collapsed."""
    s = s.dropna().sort_index()
    out = s.groupby(me(s.index)).last()
    log.add(dataset, f"{name}: daily/weekly -> month-end (last obs)", len(s), len(s) - len(out), len(out))
    return out


# ============================================================================= 1. WRDS index prices
def clean_index_prices():
    ds = "Compustat index daily (S&P/TSX)"
    d = pd.read_csv(RAW / "compustat_index_daily.csv", dtype={"gvkeyx": str}, parse_dates=["datadate"])
    n0 = len(d)
    k = d.duplicated(["gvkeyx", "datadate"]).sum(); d = d.drop_duplicates(["gvkeyx", "datadate"])
    log.add(ds, "duplicate (gvkeyx, date) rows dropped", n0, k)
    n = len(d); k = d.prccd.isna().sum(); d = d.dropna(subset=["prccd"])
    log.add(ds, "missing price dropped", n, k)
    n = len(d); k = (d.prccd <= 0).sum(); d = d[d.prccd > 0]
    log.add(ds, "non-positive price dropped", n, k)
    div_cols = ["dvpsxd", "prccddiv", "prccddivn"]
    log.add(ds, "dividend fields populated (dvpsxd, prccddiv, prccddivn)", len(d), int(d[div_cols].notna().any(axis=1).sum()),
            note="all blank -> index is PRICE-ONLY; total return built from XIC.TO / XRE.TO close + dividends")
    out = {}
    for name, tag in [("S&P/TSX Composite Index", "tsx_px_idx"), ("S&P/TSX Capped REIT Index", "reit_px_idx")]:
        s = d[d.conm == name].set_index("datadate").prccd.sort_index()
        r = s.pct_change()
        log.add(ds, f"{tag}: daily |return|>20% flagged (kept, genuine moves)", len(s), int((r.abs() > .2).sum()))
        out[tag] = month_end_last(s, tag, ds)
    return pd.DataFrame(out)


# ============================================================================= 2. Yahoo ETFs
def clean_etfs():
    """ETF TOTAL return index = price plus distributions reinvested on the ex-date: r(t) = (close(t) + dividend(t)) / close(t-1) - 1.
    Yahoo's own 'Adj Close' is NOT used: it omits the distributions of 29-Dec-2003 and 29-Dec-2004 (logged below)."""
    ds = "Yahoo ETFs (XIC.TO, XRE.TO, XCS.TO)"
    d = pd.read_csv(RAW / "yahoo_etf_daily.csv", parse_dates=["date"])
    n0 = len(d)
    k = d.duplicated(["ticker", "date"]).sum(); d = d.drop_duplicates(["ticker", "date"])
    log.add(ds, "duplicate (ticker, date) rows dropped", n0, k)
    n = len(d); k = d[["close", "adj_close"]].isna().any(axis=1).sum(); d = d.dropna(subset=["close", "adj_close"])
    log.add(ds, "missing close / adjusted close dropped", n, k)
    n = len(d); k = ((d.close <= 0) | (d.adj_close <= 0)).sum(); d = d[(d.close > 0) & (d.adj_close > 0)]
    log.add(ds, "non-positive close dropped", n, k)
    n = len(d); k = d.dividends.isna().sum(); d = d.assign(dividends=d.dividends.fillna(0))
    log.add(ds, "missing dividend field set to 0", n, k, n_after=n)
    out = {}
    for t, tag in [("XIC.TO", "tsx_tr_idx"), ("XRE.TO", "reit_tr_idx"), ("XCS.TO", "small_tr_idx")]:
        s = d[d.ticker == t].set_index("date").sort_index()
        r = (s.close + s.dividends) / s.close.shift(1) - 1
        tr = (1 + r.fillna(0)).cumprod()
        log.add(ds, f"{tag}: daily |return|>20% flagged (kept)", len(s), int((r.abs() > .2).sum()))
        out[tag] = month_end_last(tr, tag, ds)
        gap = (tr.groupby(me(tr.index)).last().pct_change(fill_method=None)
               - s.adj_close.groupby(me(s.index)).last().pct_change(fill_method=None)).abs().dropna()
        bad = gap[gap > 0.003]
        log.add(ds, f"{tag}: months where Yahoo adjusted close differs from price+dividends by more than 0.3%", len(gap), len(bad), n_after=len(gap),
                note="months: " + (", ".join(f"{m:%Y-%m}" for m in bad.index) or "none") + " (price+dividends reconstruction is used)")
    return pd.DataFrame(out)


# ============================================================================= 3. Bank of Canada
def clean_boc():
    ds = "Bank of Canada Valet"
    d = pd.read_csv(RAW / "boc_valet_daily.csv", parse_dates=["date"])
    n0 = len(d)
    k = d.duplicated(["name", "date"]).sum(); d = d.drop_duplicates(["name", "date"])
    log.add(ds, "duplicate (series, date) rows dropped", n0, k)
    n = len(d); k = d.value.isna().sum(); d = d.dropna(subset=["value"])
    log.add(ds, "missing values dropped", n, k)
    out = {}
    for name, g in d.groupby("name"):
        out[name] = month_end_last(g.set_index("date").value.sort_index(), name, ds)
    return pd.DataFrame(out)


# ============================================================================= 4. Statistics Canada monthly
def clean_statcan():
    ds = "Statistics Canada (CPI, earnings)"
    d = pd.read_csv(RAW / "statcan_monthly.csv")
    n0 = len(d)
    k = d.duplicated(["series", "ref_date"]).sum(); d = d.drop_duplicates(["series", "ref_date"])
    log.add(ds, "duplicate (series, month) rows dropped", n0, k)
    n = len(d); k = d.value.isna().sum(); d = d.dropna(subset=["value"])
    log.add(ds, "missing values dropped", n, k)
    d["date"] = me(pd.to_datetime(d.ref_date))
    w = d.pivot(index="date", columns="series", values="value").sort_index()
    log.add(ds, "series pivoted to common month-end index", len(d), 0, len(w),
            note="earnings end 2026-09 (Oct not yet published); CPI end 2026-10")
    return w


# ============================================================================= 5. WTI (FRED)
def clean_wti():
    ds = "FRED WTI"
    d = pd.read_csv(RAW / "fred_wti_daily.csv", parse_dates=["date"])
    n = len(d); k = d.wti_usd.isna().sum(); d = d.dropna(subset=["wti_usd"])
    log.add(ds, "missing (holiday) days dropped", n, k)
    n = len(d); k = (d.wti_usd <= 0).sum(); d = d[d.wti_usd > 0]
    log.add(ds, "non-positive price (Apr-2020 negative WTI) dropped from daily series", n, k,
            note="month-end value used, so the negative print does not enter")
    return month_end_last(d.set_index("date").wti_usd, "wti_usd", ds).to_frame()


# ============================================================================= 6. Teranet-NBC
TNB_VARS = {"Index": "idx", "SA Index": "sa", "Smoothed Index": "sm", "Smoothed SA Index": "smsa", "Sales Pair Count": "pairs"}


def clean_teranet():
    ds = "Teranet-National Bank HPI"
    raw = pd.read_csv(RAW / "teranet_nbc_hpi.csv", header=None, dtype=str)
    geo = raw.iloc[0].ffill().iloc[1:]
    var = raw.iloc[1].iloc[1:]
    t = raw.iloc[2:].copy()
    t.columns = ["date"] + [f"tnb_{g}_{TNB_VARS[v]}" for g, v in zip(geo, var)]
    n0 = len(t)
    ok = t.date.str.match(r"^[A-Z][a-z]{2}-\d{4}$", na=False)
    log.add(ds, "non-date rows dropped (header remnants / footers)", n0, (~ok).sum()); t = t[ok]
    t["date"] = me(pd.to_datetime(t.date, format="%b-%Y"))
    n = len(t); k = t.duplicated("date").sum(); t = t.drop_duplicates("date")
    log.add(ds, "duplicate months dropped", n, k)
    t = t.set_index("date").sort_index().apply(pd.to_numeric, errors="coerce")
    nonpair = [c for c in t.columns if not c.endswith("_pairs")]
    bad = int((t[nonpair] <= 0).sum().sum())
    t[nonpair] = t[nonpair].where(t[nonpair] > 0)
    log.add(ds, "non-positive index values set to missing", t[nonpair].notna().sum().sum() + bad, bad,
            note="one 0.00 in Quebec City smoothed SA, 1990 (outside the sample)")
    full = pd.date_range(t.index.min(), t.index.max(), freq="ME")
    log.add(ds, "calendar months missing between first and last date", len(full), len(full.difference(t.index)), len(t))
    c11 = t[[c for c in t.columns if c.startswith("tnb_c11_") and not c.endswith("pairs")]]
    log.add(ds, "composite-11 months with a value (1999-02 onwards; earlier months do not exist)", len(t),
            len(t) - c11.tnb_c11_sa.notna().sum(), int(c11.tnb_c11_sa.notna().sum()))
    r = np.log(t[nonpair]).diff()
    log.add(ds, "city-series monthly |log change|>10% flagged (kept; all but 3 pre-date the sample)", int(r.notna().sum().sum()),
            int((r.abs() > .10).sum().sum()), note="index-level series are NOT winsorised: moves are genuine "
            "and winsorising an index distorts compounding / autocorrelation")
    r11 = r["tnb_c11_sa"]
    log.add(ds, "composite-11 SA: |monthly log change|>10%", int(r11.notna().sum()), int((r11.abs() > .10).sum()))
    return t.loc["1999-01":]


# ============================================================================= 7. CREA MLS HPI
def clean_crea():
    ds = "CREA MLS HPI (Nov-2026 vintage)"
    d = pd.read_csv(RAW / "crea_mls_hpi.csv", dtype={"period": str})
    n0 = len(d)
    k = d.duplicated(["freq", "sa", "region", "period"]).sum(); d = d.drop_duplicates(["freq", "sa", "region", "period"])
    log.add(ds, "duplicate rows dropped", n0, k)
    n = len(d); k = d[["hpi", "benchmark_price"]].isna().any(axis=1).sum()
    log.add(ds, "rows with missing HPI / benchmark price", n, k)
    m = d[d.freq == "M"].copy()
    m["date"] = me(pd.to_datetime(m.period))
    m["col"] = "crea_" + m.region.str.lower() + "_" + m.sa.str.lower()
    w = m.pivot(index="date", columns="col", values="hpi").sort_index()
    bm = m[(m.region == "AGGREGATE")].pivot(index="date", columns="col", values="benchmark_price")
    bm.columns = [c.replace("crea_aggregate", "crea_benchmark_price") for c in bm.columns]
    # cross-check: the published quarterly composite equals the average of the three monthly NSA values?
    q = d[(d.freq == "Q") & (d.region == "AGGREGATE")].set_index("period").hpi
    mq = w["crea_aggregate_nsa"].groupby(w.index.to_period("Q")).mean()
    mq.index = mq.index.astype(str).str.replace("Q", "Q")
    common = q.index.intersection(mq.index)
    diff = (q.loc[common] - mq.loc[common]).abs()
    log.add(ds, "check: published quarterly NSA composite vs mean of 3 monthly NSA values (|diff|>0.5 index pts)",
            len(common), int((diff > .5).sum()), len(common),
            note=f"published quarterly series = quarterly AVERAGE of the monthly HPI (mean |diff| {diff.mean():.2f}, "
                 f"max {diff.max():.2f}); the quarterly sensitivity here uses end-of-quarter levels instead")
    return pd.concat([w, bm], axis=1)


# ============================================================================= 8. REIT securities (Compustat)
NON_REIT_NAMES = ["ROYAL HOST", "TRIZEC", "ROSE CORP", "RFA FINANCIAL", "HUNTINGDON", "GAZIT AMERICA", "CPII",
                  "STARLIGHT U"]  # hotel operator, US corp, finance co., LP funds: SIC 6798 but not Canadian REITs
SURVIVOR_CUTOFF = pd.Timestamp("2026-11-01")


def clean_reits():
    ds = "Compustat REIT securities (CAD)"
    d = pd.read_csv(RAW / "compustat_secd_reit_cad.csv.gz", dtype={"gvkey": str, "iid": str, "sic": str},
                    parse_dates=["datadate"])
    log.add(ds, "rows loaded (CAD-quoted SIC 6798 rows; USD rows removed in step 0)", len(d), 0,
            note=f"{d[['gvkey','iid']].drop_duplicates().shape[0]} securities, {d.gvkey.nunique()} issuers; "
                 f"exchg {sorted(d.exchg.unique())}")
    n = len(d); k = d.duplicated(["gvkey", "iid", "datadate"]).sum(); d = d.drop_duplicates(["gvkey", "iid", "datadate"])
    log.add(ds, "duplicate (gvkey, iid, date) rows dropped", n, k)
    n = len(d); k = d[["prccd", "ajexdi"]].isna().any(axis=1).sum(); d = d.dropna(subset=["prccd", "ajexdi"])
    log.add(ds, "missing price / adjustment factor dropped", n, k)
    n = len(d); k = d.trfd.isna().sum(); d = d.dropna(subset=["trfd"])
    log.add(ds, "missing total-return factor (trfd) dropped", n, k, note="all REE.IR in 1999, no later effect")
    n = len(d); k = (d.prccd <= 0).sum(); d = d[d.prccd > 0]
    log.add(ds, "non-positive price dropped", n, k)

    typ = d.tic.fillna("").str.contains(r"\.(?:WT|WS|PR|PF|DB|DEB)", regex=True)
    n = len(d); d = d[~typ]
    log.add(ds, "warrants / preferreds / debentures dropped", n, int(typ.sum()),
            note=f"{d.gvkey.nunique()} issuers remain")
    nonreit = d.conm.str.contains("|".join(NON_REIT_NAMES), regex=True)
    n = len(d); names = sorted(d.loc[nonreit, "conm"].unique()); d = d[~nonreit]
    log.add(ds, "non-REIT operating companies in SIC 6798 dropped", n, int(nonreit.sum()), note="; ".join(names))
    cnt = d.groupby(["gvkey", "iid"]).size().rename("n").reset_index()
    keep = cnt.sort_values("n", ascending=False).drop_duplicates("gvkey")[["gvkey", "iid"]]
    n = len(d); d = d.merge(keep, on=["gvkey", "iid"])
    log.add(ds, "secondary share lines dropped (keep line with most history per issuer)", n, n - len(d),
            note=f"{d.gvkey.nunique()} issuers kept")

    d = d.sort_values(["gvkey", "datadate"])
    d["ti"] = d.prccd / d.ajexdi * d.trfd                       # total-return index: dividends reinvested
    d["month"] = d.datadate.dt.to_period("M")
    last_obs = d.groupby("gvkey").datadate.max()
    m = d.groupby(["gvkey", "month"]).agg(tic=("tic", "last"), conm=("conm", "last"), ti=("ti", "last"), prc=("prccd", "last"),
                                          cshoc=("cshoc", "last"), last_day=("datadate", "last")).reset_index()
    log.add(ds, "daily -> month-end security-months", len(d), len(d) - len(m), len(m))
    n = len(m); k = int((m.month > pd.Period(LAST_FULL_MONTH)).sum()); m = m[m.month <= pd.Period(LAST_FULL_MONTH)]
    log.add(ds, f"partial final month (after {LAST_FULL_MONTH}) dropped BEFORE winsorising", n, k)
    m = m.sort_values(["gvkey", "month"])
    prev_ok = m.groupby("gvkey").month.shift(1) == (m.month - 1)
    m["ret_raw"] = (m.ti / m.groupby("gvkey").ti.shift(1) - 1).where(prev_ok)
    m["prc_lag"] = m.groupby("gvkey").prc.shift(1).where(prev_ok)
    m["mcap_lag"] = (m.groupby("gvkey").prc.shift(1) * m.groupby("gvkey").cshoc.shift(1)).where(prev_ok)
    n = len(m); k = m.ret_raw.isna().sum(); m = m.dropna(subset=["ret_raw"])
    log.add(ds, "security-months without a consecutive prior month-end (first month / gaps)", n, k)
    n = len(m); k = (m.prc_lag < 1).sum(); m = m[m.prc_lag >= 1]
    log.add(ds, "prior month-end price < C$1 dropped (illiquid / pre-listing quotes)", n, k)
    n = len(m); k = (m.ret_raw.abs() > 1.0).sum()
    log.add(ds, "monthly |raw return| > 100% flagged before winsorising", n, int(k))
    m["ret"], nw, (lo, hi) = winsorize(m.ret_raw)
    log.add(ds, f"winsorised at {WINSOR[0]:.0%}/{WINSOR[1]:.0%} (pooled; cut-offs {lo:.3f} / {hi:.3f})", len(m), nw)
    m["survivor"] = m.gvkey.map(last_obs) >= SURVIVOR_CUTOFF
    m["date"] = m.month.dt.to_timestamp("M")

    def index_from(df, tag):
        g = df.groupby("date")
        ew = g.ret.mean().where(g.size() >= 3)
        w = df.dropna(subset=["mcap_lag"]).assign(w=lambda x: x.mcap_lag)
        gw = w.groupby("date")
        vw = (gw.apply(lambda x: np.average(x.ret, weights=x.w), include_groups=False)).where(gw.size() >= 3)
        return pd.DataFrame({f"ew{tag}": ew, f"vw{tag}": vw})

    con = pd.concat([index_from(m, ""), index_from(m[m.survivor], "_surv"), m.groupby("date").size().rename("n_all"),
                     m[m.survivor].groupby("date").size().rename("n_surv")], axis=1)
    log.add(ds, "months with >=3 REITs (index constructible)", len(con), int(con.ew.isna().sum()), int(con.ew.notna().sum()),
            note="value-weights use prior month-end price x shares (cshoc); missing cshoc -> excluded from VW only")
    log.add(ds, "issuers: total / still trading at 2026-11 (survivors)", m.gvkey.nunique(), 0,
            note=f"{m.gvkey.nunique()} / {m[m.survivor].gvkey.nunique()}")
    keep_cols = ["gvkey", "tic", "conm", "date", "ret_raw", "ret", "mcap_lag", "survivor"]
    return m[keep_cols], con


# ============================================================================= 9. SFS
def clean_sfs():
    ds = "Survey of Financial Security (11-10-0016-01)"
    d = pd.read_csv(RAW / "sfs_11100016_by_age.csv")
    n0 = len(d)
    k = d.duplicated(["REF_DATE", "GEO", "Age group", "Statistics", "Assets and debts"]).sum()
    d = d.drop_duplicates(["REF_DATE", "GEO", "Age group", "Statistics", "Assets and debts"])
    log.add(ds, "duplicate rows dropped", n0, k)
    n = len(d); k = (d["Age group"] == "Under 65 years").sum(); d = d[d["Age group"] != "Under 65 years"]
    log.add(ds, "overlapping aggregate age group 'Under 65 years' dropped", n, k, note="double counts the other groups")
    n = len(d); k = d.VALUE.isna().sum()
    log.add(ds, "missing values kept as NaN (STATUS 'F' too unreliable / '..' n.a.)", n, k,
            note="all in bonds and 2005 TFSA; none in housing rows")
    d["value"] = d.VALUE
    d.loc[d.SCALAR_FACTOR == "millions", "value"] = d.VALUE * 1e6
    d.loc[d.SCALAR_FACTOR == "thousands", "value"] = d.VALUE * 1e3
    d = d.rename(columns={"REF_DATE": "wave", "Age group": "age", "Statistics": "stat", "Assets and debts": "item",
                          "UOM": "uom", "STATUS": "status"})
    d["item"] = d["item"].str.replace(r"\s+\d+$", "", regex=True)
    house = d[d.item.isin(["Principal residence", "Mortgage on principal residence"]) & (d.stat != "Total values")]
    log.add(ds, "housing rows with missing value (principal residence, mortgage)", len(house), int(house.value.isna().sum()))
    return d[["wave", "age", "stat", "item", "uom", "value", "status"]]


# ============================================================================= main
def assemble_clean():
    """Clean every source and align to month-ends. Returns market, housing, REIT stocks, constructed REIT index, SFS."""
    px = clean_index_prices()
    etf = clean_etfs()
    boc = clean_boc()
    sc = clean_statcan()
    wti = clean_wti()
    tnb = clean_teranet()
    crea = clean_crea()
    stocks, con = clean_reits()
    sfs = clean_sfs()

    mkt = pd.concat([etf, px, boc, sc, wti], axis=1).sort_index()
    mkt = mkt.loc[: pd.Timestamp(LAST_FULL_MONTH) + pd.offsets.MonthEnd(0)]
    mkt = mkt.loc["1999-01":]
    hous = pd.concat([tnb, crea], axis=1).sort_index().loc["1999-01":]
    mkt.index.name = hous.index.name = con.index.name = "date"

    # ---- alignment report: where does each block start/end, and how many months does the common sample have?
    for name, s in [("XIC.TO total return", mkt.tsx_tr_idx), ("XRE.TO total return", mkt.reit_tr_idx),
                    ("GoC 10-year yield", mkt.gb10y), ("RRB real yield", mkt.rrb_real), ("CPI all-items SA", mkt.cpi_all_sa),
                    ("Avg weekly earnings, Canada", mkt.awe_canada), ("Teranet composite-11 SA", hous.tnb_c11_sa),
                    ("CREA MLS HPI composite SA", hous.crea_aggregate_sa), ("Constructed REIT index (VW)", con.vw)]:
        s = s.dropna()
        log.add("Alignment", f"{name}: first / last month", len(s), 0, len(s), note=f"{s.index.min():%Y-%m} to {s.index.max():%Y-%m}")
    common_tn = mkt.reit_tr_idx.dropna().index.intersection(hous.tnb_c11_sa.dropna().index).intersection(mkt.cpi_all_sa.dropna().index)
    common_cr = common_tn.intersection(hous.crea_aggregate_sa.dropna().index)
    log.add("Alignment", "common month-ends: Teranet + XRE + XIC + CPI + yields", len(common_tn), 0, len(common_tn),
            note=f"{common_tn.min():%Y-%m} to {common_tn.max():%Y-%m}")
    log.add("Alignment", "common month-ends incl. CREA MLS HPI", len(common_cr), 0, len(common_cr),
            note=f"{common_cr.min():%Y-%m} to {common_cr.max():%Y-%m}")
    return mkt, hous, stocks, con, sfs


def write_clean(mkt, hous, stocks, con, sfs):
    mkt.to_csv(CLEAN / "market_monthly.csv")
    hous.to_csv(CLEAN / "housing_monthly.csv")
    stocks.to_csv(CLEAN / "reit_stocks_monthly.csv", index=False)
    con.to_csv(CLEAN / "reit_constructed.csv")
    sfs.to_csv(CLEAN / "sfs_clean.csv", index=False)


def main():
    fetch_all(refresh=False)
    mkt, hous, stocks, con, sfs = assemble_clean()
    write_clean(mkt, hous, stocks, con, sfs)
    import returns
    returns.build().to_csv(CLEAN / "monthly_returns.csv")      # monthly return / change panel used by steps 2-6
    log.save(OUT / "cleaning_log.csv")
    pd.set_option("display.width", 220, "display.max_colwidth", 95, "display.max_rows", 200)
    print(log.frame()[["dataset", "step", "n_before", "n_affected", "n_after"]].to_string(index=False))
    print("\nwrote:", *[p.name for p in sorted(CLEAN.iterdir())])


if __name__ == "__main__":
    main()
