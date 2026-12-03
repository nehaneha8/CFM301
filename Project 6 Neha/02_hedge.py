"""Step 2 - Requirement 5: inflation HEDGE vs inflation-BEATING; T-bills, Real Return Bonds, break-even inflation.

Definitions (slides 13-14):
    inflation-beating : average return exceeds average inflation  (tested: mean(r - pi) > 0, Newey-West t > 1.96)
    inflation hedge   : returns move with inflation              (tested: corr(r, pi) > 0, p < 0.10)
Correlations are reported at three horizons because monthly house-price changes are very noisy:
monthly, calendar-quarter and calendar-year (non-overlapping compounded returns).

Outputs: output/tbl_hedge_summary.csv, tbl_hedge_periods.csv, tbl_breakeven.csv, fig_hedge_*.png
"""
import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
import returns as R
from common import OUT, COLORS, LINESTYLE, compound, ann_vol, setup_mpl, finish_fig

INFL = "pi_headline_sa"          # main inflation measure; alternatives are tested in step 6
ASSETS = {                        # label -> (column, colour key)
    "House: Teranet-NBC (SA, price-only)": ("h_tnb_c11_sa", "house"),
    "House: CREA MLS HPI (SA, price-only)": ("h_crea_aggregate_sa", "crea"),
    "REIT ETF XRE (total return)": ("reit", "reit"),
    "REIT index, built from stocks (VW)": ("reit_vw", "reit"),
    "S&P/TSX Composite XIC (total return)": ("tsx", "tsx"),
    "T-bill, 3-month": ("tbill", "tbill"),
    "Real Return Bond (approx. return)": ("rrb", "rrb"),
    "WTI crude oil (spot, price-only)": ("wti", "ink2"),
}


def mean_excess_t(x, lags=3):
    """mean of x and its Newey-West t-statistic."""
    x = x.dropna()
    m = sm.OLS(x, np.ones(len(x))).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    return float(m.params.iloc[0]), float(m.tvalues.iloc[0])


def corr_p(a, b):
    d = pd.concat([a, b], axis=1).dropna()
    if len(d) < 8:
        return np.nan, np.nan, len(d)
    r, p = stats.pearsonr(d.iloc[:, 0], d.iloc[:, 1])
    return float(r), float(p), len(d)


def hedge_table(p, infl_col=INFL, assets=ASSETS):
    pi = p[infl_col]
    rows = []
    for label, (col, _) in assets.items():
        r = p[col].dropna()
        pi_r = pi.reindex(r.index)
        ok = pi_r.notna()
        r, pi_r = r[ok], pi_r[ok]
        real = (1 + r) / (1 + pi_r) - 1
        ex_m, ex_t = mean_excess_t(r - pi_r)
        cm, pm, _ = corr_p(r, pi_r)
        cq, pq, nq = corr_p(compound(r, "Q"), compound(pi_r, "Q"))
        ca, pa, na_ = corr_p(compound(r, "A"), compound(pi_r, "A"))
        ra, pia = compound(r, "A"), compound(pi_r, "A")
        dd = pd.concat([ra, pia], axis=1).dropna()
        beta_a = np.polyfit(dd.iloc[:, 1], dd.iloc[:, 0], 1)[0] if len(dd) > 8 else np.nan
        roll12 = (1 + real).rolling(12).apply(np.prod, raw=True) - 1
        beat = (ex_m > 0) and (ex_t > 1.96)
        hedge = (not np.isnan(ca)) and (ca > 0) and (pa < 0.10)
        rows.append({
            "asset": label, "n_months": len(r), "start": f"{r.index.min():%Y-%m}",
            "mean_return_ann": r.mean() * 12, "cagr": (1 + r).prod() ** (12 / len(r)) - 1, "vol_ann": ann_vol(r),
            "mean_inflation_ann": pi_r.mean() * 12, "excess_over_inflation_ann": ex_m * 12, "excess_t_NW": ex_t,
            "corr_monthly": cm, "p_monthly": pm, "corr_quarterly": cq, "p_quarterly": pq, "n_q": nq,
            "corr_annual": ca, "p_annual": pa, "n_years": na_, "beta_on_inflation_annual": beta_a,
            "real_mean_ann": real.mean() * 12, "real_vol_ann": ann_vol(real), "corr_real_ret_vs_infl_annual": corr_p(
                compound(real, "A"), compound(pi_r, "A"))[0],
            "share_12m_windows_losing_purchasing_power": float((roll12.dropna() < 0).mean()),
            "worst_12m_real_return": float(roll12.min()),
            "beats_inflation": beat, "hedges_inflation": hedge,
            "verdict": "both" if beat and hedge else "inflation-beating only" if beat else "hedge only" if hedge else "neither",
        })
    return pd.DataFrame(rows)


def period_table(p, assets=ASSETS):
    periods = {"Full sample 2002-11..2026-10": ("2002-11", "2026-10"),
               "Pre-GFC 2002-11..2007-12": ("2002-11", "2007-12"),
               "Post-GFC 2009-01..2019-12": ("2009-01", "2019-12"),
               "Inflation surge 2021-01..2023-12": ("2021-01", "2023-12"),
               "Rate-hike phase 2022-03..2023-10": ("2022-03", "2023-10")}
    rows = []
    for plab, (a, b) in periods.items():
        w = p.loc[a:b]
        cpi = (1 + w[INFL]).prod() - 1
        row = {"period": plab, "months": len(w), "cum_inflation": cpi}
        for label, (col, _) in assets.items():
            x = w[col].dropna()
            if len(x) == len(w):
                nom = (1 + x).prod() - 1
                row[f"{label} | nominal"] = nom
                row[f"{label} | real"] = (1 + nom) / (1 + cpi) - 1
        rows.append(row)
    return pd.DataFrame(rows)


def breakeven_table():
    mkt, _, _ = R.load()
    cpi = mkt.cpi_all_nsa
    d = pd.DataFrame({"be_long": mkt.gblong - mkt.rrb_real, "be_10y": mkt.gb10y - mkt.rrb_real}).dropna()
    rows = []
    for h in (3, 5, 10):
        d[f"realized_next_{h}y"] = ((cpi.shift(-12 * h) / cpi) ** (1 / h) - 1) * 100   # annualised CPI inflation that followed
    segs = {"All dates": ("2001-01", "2026-11"), "Issued 2001-2010": ("2001-01", "2010-12"),
            "Issued 2011-2019": ("2011-01", "2019-12"), "Issued 2020-2026": ("2020-01", "2026-11")}
    for be in ("be_long", "be_10y"):
        for h in (3, 5, 10):
            col = f"realized_next_{h}y"
            for seg, (a, b) in segs.items():
                x = d.loc[a:b, [be, col]].dropna()
                if len(x) < 24:
                    continue
                rows.append({"breakeven_measure": "long nominal - long RRB" if be == "be_long" else "10y nominal - long RRB",
                             "horizon_years": h, "sample": seg, "n_months": len(x), "mean_breakeven_pct": x[be].mean(),
                             "mean_realized_pct": x[col].mean(), "realized_minus_breakeven_pct": (x[col] - x[be]).mean(),
                             "corr_breakeven_vs_realized": x.corr().iloc[0, 1],
                             "share_months_realized_above_breakeven": float((x[col] > x[be]).mean())})
    latest = d.dropna(subset=["be_long"]).iloc[-1]
    return pd.DataFrame(rows), d, latest


def fig_real_growth(p):
    plt = setup_mpl()
    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    base = {"House (Teranet-NBC)": ("h_tnb_c11_sa", "house"), "REIT ETF (XRE)": ("reit", "reit"),
            "S&P/TSX (XIC)": ("tsx", "tsx"), "T-bill 3m": ("tbill", "tbill"), "Real Return Bond (approx.)": ("rrb", "rrb")}
    for lab, (col, key) in base.items():
        real = (1 + p[col]) / (1 + p[INFL]) - 1
        s = 100 * (1 + real).cumprod()
        ax.plot(s.index, s, color=COLORS[key], ls=LINESTYLE[key], label=lab)
        ax.annotate(f"{lab.split(' (')[0]}  {s.iloc[-1]:.0f}", (s.index[-1], s.iloc[-1]), xytext=(4, 0),
                    textcoords="offset points", va="center", fontsize=8, color=COLORS["ink2"], annotation_clip=False)
    from matplotlib.ticker import NullFormatter
    ax.set_yscale("log"); ax.set_yticks([50, 100, 200, 400, 800]); ax.set_yticklabels(["50", "100", "200", "400", "800"])
    ax.yaxis.set_minor_formatter(NullFormatter())
    ax.set_title("Growth of C$100 in real terms (SA headline CPI), Nov 2002 - Oct 2026")
    ax.set_ylabel("Real value, log scale"); ax.legend(loc="upper left", ncol=2, fontsize=8)
    ax.set_xlim(p.index.min(), p.index.max() + pd.Timedelta(days=900))
    finish_fig(fig, "fig_hedge_real_growth.png")


def fig_scatter_annual(p):
    plt = setup_mpl()
    fig, axes = plt.subplots(1, 4, figsize=(10, 2.9), sharex=True)
    pan = [("House (Teranet-NBC)", "h_tnb_c11_sa", "house"), ("REIT ETF (XRE)", "reit", "reit"),
           ("T-bill 3m", "tbill", "tbill"), ("Real Return Bond", "rrb", "rrb")]
    pia = compound(p[INFL], "A") * 100
    for ax, (lab, col, key) in zip(axes, pan):
        ra = compound(p[col], "A") * 100
        d = pd.concat([ra, pia], axis=1).dropna(); d.columns = ["r", "pi"]
        ax.scatter(d.pi, d.r, s=22, color=COLORS[key], edgecolor=COLORS["surface"], linewidth=1, zorder=3)
        k = np.polyfit(d.pi, d.r, 1); xs = np.linspace(d.pi.min(), d.pi.max(), 20)
        ax.plot(xs, np.polyval(k, xs), color=COLORS["ink2"], lw=1, ls="--")
        c, pv, n = corr_p(d.r, d.pi)
        ax.set_title(f"{lab}\ncorr {c:+.2f} (p={pv:.2f}), n={n}", fontsize=8.5, linespacing=1.4)
        ax.set_xlabel("Annual inflation, %")
    axes[0].set_ylabel("Annual return, %")
    fig.suptitle("Calendar-year returns vs inflation (hedge test)", x=0.01, ha="left", fontsize=10, fontweight="bold")
    finish_fig(fig, "fig_hedge_scatter_annual.png")


def fig_breakeven(bed):
    plt = setup_mpl()
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    ax.plot(bed.index, bed.be_long, color="#008300", label="Break-even (long nominal - long RRB)")
    ax.plot(bed.index, bed.realized_next_10y, color=COLORS["ink2"], ls=(0, (5, 2)), label="Realized CPI inflation, next 10 yrs")
    ax.plot(bed.index, bed.realized_next_3y, color=COLORS["ink2"], lw=0.9, ls=(0, (1, 1.5)), label="Realized CPI inflation, next 3 yrs")
    ax.axhline(2, color=COLORS["ink2"], lw=0.8, alpha=0.5, label="2% inflation target")
    ax.set_ylabel("% per year"); ax.set_title("Break-even inflation vs the inflation that followed")
    ax.legend(loc="upper right", fontsize=8)
    finish_fig(fig, "fig_hedge_breakeven.png")


def main():
    p = R.window(R.build())
    tab = hedge_table(p)
    tab.to_csv(OUT / "tbl_hedge_summary.csv", index=False)
    per = period_table(p)
    per.to_csv(OUT / "tbl_hedge_periods.csv", index=False)
    be, bed, latest = breakeven_table()
    be.to_csv(OUT / "tbl_breakeven.csv", index=False)
    bed.to_csv(OUT / "tbl_breakeven_monthly.csv")

    pd.set_option("display.width", 250, "display.max_columns", 40, "display.float_format", lambda v: f"{v:,.3f}")
    print(f"window {p.index.min():%Y-%m}..{p.index.max():%Y-%m} ({len(p)} months); inflation = {INFL}")
    show = ["asset", "n_months", "mean_return_ann", "mean_inflation_ann", "excess_over_inflation_ann", "excess_t_NW",
            "corr_monthly", "corr_quarterly", "corr_annual", "p_annual", "beta_on_inflation_annual", "real_mean_ann",
            "real_vol_ann", "share_12m_windows_losing_purchasing_power", "verdict"]
    print(tab[show].to_string(index=False))
    print("\nBreak-even (long nominal - long RRB), latest:", f"{latest.be_long:.2f}%  (10y-based {latest.be_10y:.2f}%)")
    print(be[be["breakeven_measure"].str.startswith("long")].query("horizon_years==10 or horizon_years==5").to_string(index=False))

    fig_real_growth(p); fig_scatter_annual(p); fig_breakeven(bed)
    print("\nfigures written to output/")


if __name__ == "__main__":
    main()
