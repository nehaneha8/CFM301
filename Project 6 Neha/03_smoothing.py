"""Step 3 - Requirement 6: smoothing / appraisal bias and "unsmoothing".

Appraisal rule (slide 33):  r_rep(t) = rho * r_rep(t-1) + (1 - rho) * r_true(t)
Reversed:                   r_true(t) = [ r(t) - rho * r(t-1) ] / (1 - rho),   rho = first-order autocorrelation.

Compared, over identical months:  reported appraisal/repeat-sales indices (Teranet-NBC, CREA), the same indices
"unsmoothed", the market-based REIT series (XRE total return; REIT index built from stocks) and the S&P/TSX.

Caveats written into the output: (1) the indices are price-only, so Sharpe ratios are understated relative to a
total return that includes rent; (2) unsmoothing removes ALL autocorrelation, including genuine price momentum, so
the unsmoothed volatility is an upper bound; (3) a larger rho amplifies noise by 1/(1-rho).

Outputs: output/tbl_smoothing.csv, tbl_smoothing_acf.csv, fig_smoothing_acf.png, fig_smoothing_sharpe.png
"""
import numpy as np
import pandas as pd
from statsmodels.stats.diagnostic import acorr_ljungbox
import returns as R
from common import OUT, COLORS, ann_vol, ar1, compound, sharpe, unsmooth, setup_mpl, finish_fig

HOUSES = [("Teranet-NBC composite (SA)", "h_tnb_c11_sa", "house"),
          ("Teranet-NBC smoothed (SA)", "h_tnb_c11_smsa", "house"),
          ("CREA MLS HPI (SA)", "h_crea_aggregate_sa", "crea")]
MARKET = [("REIT ETF XRE (total return)", "reit", "reit"), ("REIT index, built from stocks (VW)", "reit_vw", "reit"),
          ("S&P/TSX Composite XIC (total return)", "tsx", "tsx")]


def variance_ratio(r, k):
    """Var of k-month (overlapping) log return / (k * Var of 1-month log return). 1 = no serial correlation."""
    x = np.log1p(r.dropna())
    return float(x.rolling(k).sum().dropna().var(ddof=1) / (k * x.var(ddof=1)))


def row_for(label, r, rf, tsx, extra=None):
    d = pd.concat([r.rename("r"), rf.rename("rf"), tsx.rename("tsx")], axis=1).dropna()
    x = d.r
    lb = acorr_ljungbox(x, lags=[3], return_df=True).lb_pvalue.iloc[0]
    xc = [d.r.corr(d.tsx.shift(k)) for k in range(0, 7)]
    out = {"series": label, "n": len(x), "mean_ann": x.mean() * 12, "vol_ann": ann_vol(x), "ar1": ar1(x),
           "ar1_95ci_halfwidth": 1.96 / np.sqrt(len(x)), "ljung_box_p_3lags": float(lb),
           "sharpe": sharpe(x, d.rf), "corr_tsx": d.r.corr(d.tsx),
           "corr_tsx_quarterly": compound(d.r, "Q").corr(compound(d.tsx, "Q")),
           "beta_tsx": np.cov(d.r, d.tsx)[0, 1] / d.tsx.var(),
           "best_lagged_corr_tsx_0to6m": max(xc, key=abs), "best_lag_months": int(np.argmax(np.abs(xc))),
           "var_ratio_3m": variance_ratio(x, 3), "var_ratio_12m": variance_ratio(x, 12)}
    if extra:
        out.update(extra)
    return out


def slide33_check(rho=0.5, n=200_000, seed=301):
    """Slide 33: reported(t) = (1 - rho) * true(t) + rho * reported(t-1), rho = 1/2 in the deck.  Checks, on a long simulated series
    (the deck's 20-quarter example gives volatility 8.1% -> 4.7% and serial correlation 0.05 -> 0.53):
      (i)  the unsmoothing formula is the exact inverse (at rho = 1/2 it is 2 r(t) - r(t-1));
      (ii) smoothing cuts volatility by sqrt((1 - rho) / (1 + rho)), about 42% at rho = 1/2;
      (iii) reported returns have first-order autocorrelation rho while the true returns have none."""
    from scipy.signal import lfilter
    rng = np.random.default_rng(seed)
    true = pd.Series(rng.normal(0.02, 0.081, n))
    rep = pd.Series(lfilter([1 - rho], [1, -rho], true.values))          # the appraisal rule
    rec = unsmooth(rep, rho)
    two = 2 * rep - rep.shift(1)
    out = pd.DataFrame({"series": ["True", "Reported (smoothed)"], "mean": [true.mean(), rep.mean()], "volatility": [true.std(), rep.std()],
                        "serial_correlation": [true.autocorr(1), rep.autocorr(1)]})
    out.attrs.update(vol_ratio=rep.std() / true.std(), vol_ratio_theory=np.sqrt((1 - rho) / (1 + rho)),
                     max_inversion_error=float((rec.iloc[2:] - true.iloc[2:]).abs().max()),
                     max_diff_vs_2r_minus_r_lag=float((rec - two).abs().max()) if rho == 0.5 else np.nan)
    return out


def smoothing_table(p, start, end, houses=HOUSES, market=MARKET, rho="own", label_suffix=""):
    """Reported / unsmoothed / market series over identical months.  rho: 'own' (each index's own AR(1)) or a number.
    `p` is the FULL return panel: the window [start, end] is selected here, but the unsmoothing lag r(t-1) is taken from before
    the window, so the first month of the window is kept whenever the index has a prior return (Teranet yes; CREA starts
    2005-01 so its first unsmoothed month is one later).  'own' rho = first-order autocorrelation of the reported series over
    [start, end]; the table's `ar1` column uses the months common to all rows, so for CREA the two differ in the 4th decimal."""
    w = p.loc[start:end]
    rf, tsx = w.tbill, w.tsx
    series = {}
    for lab, col, _ in houses:
        rep = w[col].dropna()
        rho_i = ar1(rep) if rho == "own" else float(rho)
        series[lab + " - reported"] = (w[col], {"rho_used": np.nan})
        series[lab + " - unsmoothed"] = (unsmooth(p[col], rho_i).loc[start:end], {"rho_used": rho_i})
    for lab, col, _ in market:
        series[lab] = (w[col], {"rho_used": np.nan})
    idx = None
    for s, _ in series.values():                       # identical months for every series in the table
        idx = s.dropna().index if idx is None else idx.intersection(s.dropna().index)
    rows = []
    for lab, (s, extra) in series.items():
        r = row_for(lab + label_suffix, s.loc[idx], rf.loc[idx], tsx.loc[idx], extra)
        r["window"] = f"{idx.min():%Y-%m}..{idx.max():%Y-%m}"
        rows.append(r)
    return pd.DataFrame(rows)


def fig_acf(p):
    plt = setup_mpl()
    w = p.loc["2002-11":"2026-10"]                                   # p is the full panel; lags for unsmoothing come from before the window
    rho_t = ar1(w.h_tnb_c11_sa)
    un = unsmooth(p.h_tnb_c11_sa, rho_t).loc["2002-11":"2026-10"]
    acf = pd.DataFrame({
        "Teranet reported": [w.h_tnb_c11_sa.autocorr(k) for k in range(1, 13)],
        "Teranet unsmoothed": [un.autocorr(k) for k in range(1, 13)],
        "REIT ETF (XRE)": [w.reit.autocorr(k) for k in range(1, 13)],
        "S&P/TSX (XIC)": [w.tsx.autocorr(k) for k in range(1, 13)]}, index=range(1, 13))
    acf.index.name = "lag_months"; acf.to_csv(OUT / "tbl_smoothing_acf.csv")
    fig, ax = plt.subplots(figsize=(6.6, 3.6))
    st = {"Teranet reported": (COLORS["house"], "-", "o"), "Teranet unsmoothed": (COLORS["house"], (0, (5, 2)), "o"),
          "REIT ETF (XRE)": (COLORS["reit"], "-", "s")}
    for k, (c, ls, m) in st.items():
        ax.plot(acf.index, acf[k], color=c, ls=ls, marker=m, ms=4.5, mfc=c if ls == "-" else COLORS["surface"], label=k)
    n = len(w); ax.axhspan(-1.96 / np.sqrt(n), 1.96 / np.sqrt(n), color=COLORS["grid"], alpha=0.6, lw=0, zorder=0)
    ax.axhline(0, color=COLORS["ink2"], lw=0.7)
    ax.set_xticks(range(1, 13)); ax.set_xlim(0.7, 12.3); ax.set_xlabel("Lag, months"); ax.set_ylabel("Autocorrelation")
    ax.set_title(f"Return autocorrelation by lag (Teranet rho = {rho_t:.2f}; shaded = 95% band)")
    ax.legend(loc="upper right", fontsize=8)
    finish_fig(fig, "fig_smoothing_acf.png")


def fig_sharpe(A):
    plt = setup_mpl()
    t = A.set_index("series")
    order = ["Teranet-NBC composite (SA) - reported", "Teranet-NBC composite (SA) - unsmoothed",
             "REIT ETF XRE (total return)", "S&P/TSX Composite XIC (total return)"]
    nice = ["Teranet\nreported", "Teranet\nunsmoothed", "REIT ETF\n(XRE)", "S&P/TSX\n(XIC)"]
    cols_ = [COLORS["house"], COLORS["house"], COLORS["reit"], COLORS["tsx"]]
    fig, ax = plt.subplots(figsize=(5.8, 3.5))
    for i, (o, c) in enumerate(zip(order, cols_)):
        hatch = "////" if "unsmoothed" in o else None
        ax.bar(i, t.loc[o, "sharpe"], color=COLORS["surface"] if hatch else c, edgecolor=c, hatch=hatch, linewidth=1.2, width=0.6)
        ax.text(i, t.loc[o, "sharpe"] + 0.02, f"{t.loc[o, 'sharpe']:.2f}", ha="center", fontsize=9, color=COLORS["ink"])
    ax.set_xticks(range(4)); ax.set_xticklabels(nice); ax.grid(axis="x", visible=False)
    ax.set_ylim(0, 1.5); ax.set_ylabel("Sharpe ratio (annualised)"); ax.set_title("Smoothing flatters the Sharpe ratio, Nov 2002 - Oct 2026")
    finish_fig(fig, "fig_smoothing_sharpe.png")


def main():
    panel = R.build()
    A = smoothing_table(panel, "2002-11", "2026-10", houses=HOUSES[:2])        # Teranet panel
    B = smoothing_table(panel, "2005-02", "2026-10", houses=HOUSES)             # CREA panel (shorter common window)
    A.insert(0, "panel", "A: Teranet window"); B.insert(0, "panel", "B: CREA window")
    tab = pd.concat([A, B], ignore_index=True)
    tab.to_csv(OUT / "tbl_smoothing.csv", index=False)
    pd.set_option("display.width", 250, "display.max_columns", 30, "display.float_format", lambda v: f"{v:,.3f}")
    cols = ["series", "n", "rho_used", "mean_ann", "vol_ann", "ar1", "ljung_box_p_3lags", "sharpe", "corr_tsx",
            "corr_tsx_quarterly", "beta_tsx", "best_lag_months", "var_ratio_12m"]
    for nm, t in (("A", A), ("B", B)):
        print(f"\nPanel {nm}  window {t.window.iloc[0]}")
        print(t[cols].to_string(index=False))

    s33 = slide33_check(); s33.to_csv(OUT / "tbl_slide33_check.csv", index=False)
    print("\nSlide 33 check:\n", s33.to_string(index=False), "\n", s33.attrs)
    fig_acf(panel)
    fig_sharpe(A)
    print("\nfigures written to output/")


if __name__ == "__main__":
    main()
