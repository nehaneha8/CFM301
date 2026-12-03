"""Step 4 - Requirement 7: factor exposures and alpha.

    r_i(t) - rf(t) = alpha + beta_E * [ r_TSX(t) - rf(t) ] + beta_Y * d10(t) + e(t)

d10 = monthly change of the 10-year Government of Canada yield in percentage points (a +1pp rise => beta_Y x 1pp
change in the return).  Implied duration = -100 * beta_Y years.  Tracking error = annualised std of the residual,
information ratio = annualised alpha / tracking error.  t-stats are reported both classical and Newey-West (3 lags).

Estimated for: REIT ETF, REIT index built from stocks, unsmoothed real estate, and the REPORTED (smoothed) indices.
The reported indices' betas are small because of smoothing (slide 34); two corrections are shown: (i) Dimson sum-of-lag
betas and (ii) quarterly returns.  Size / value factors: no Canadian size/value factor series is available in the
submitted data; the only proxy is the small-cap ETF XCS.TO minus XIC (2007-), added as a robustness regression.

Outputs: output/tbl_factors.csv, tbl_factors_dimson.csv, tbl_factors_variance.csv, fig_factors_beta.png
"""
import numpy as np
import pandas as pd
import statsmodels.api as sm
import returns as R
from common import OUT, COLORS, compound, factor_table, setup_mpl, unsmooth, ar1, finish_fig


def regress_set(p, start, end, houses, label_suffix="", rho="own", with_size=False):
    """Run the factor regression for REIT and real-estate series over the same months.  `p` is the FULL return panel: the window
    [start, end] is selected here, and the unsmoothing lag r(t-1) is taken from before the window."""
    w = p.loc[start:end].copy()
    X = pd.DataFrame({"tsx_ex": w.tsx - w.tbill, "d10": w.d10})
    if with_size:
        X["small_minus_tsx"] = w.small - w.tsx
    series = {"REIT ETF XRE": w.reit, "REIT index (VW, built from stocks)": w.reit_vw}
    for lab, col in houses:
        rho_i = ar1(w[col]) if rho == "own" else float(rho)
        series[f"{lab} - unsmoothed (rho={rho_i:.2f})"] = unsmooth(p[col], rho_i).loc[start:end]
        series[f"{lab} - reported"] = w[col]
    idx = X.dropna().index
    for s in series.values():
        idx = idx.intersection(s.dropna().index)
    rows = []
    for lab, s in series.items():
        y = s.loc[idx] - w.tbill.loc[idx]
        r = factor_table(lab + label_suffix, y, X.loc[idx])
        r["implied_duration_yrs"] = -100 * r["beta_d10"]
        r["window"] = f"{idx.min():%Y-%m}..{idx.max():%Y-%m}"
        # variance contribution of each factor: beta_k * cov(x_k, y) / var(y)  (sums to R^2)
        for c in X.columns:
            r[f"var_share_{c}"] = r[f"beta_{c}"] * np.cov(X.loc[idx, c], y)[0, 1] / y.var()
        rows.append(r)
    return pd.DataFrame(rows)


def dimson(p, start, end, cols, L=6):
    """Sum of contemporaneous + L lagged betas on the TSX excess return (and on d10), HAC t-stats of the sums.
    Lags are taken from the full panel, so months before `start` supply the lags of the first months in the sample."""
    tsx_ex = p.tsx - p.tbill
    rows = []
    for lab, col in cols:
        d = pd.DataFrame({"y": p[col] - p.tbill})
        for k in range(L + 1):
            d[f"tsx_L{k}"] = tsx_ex.shift(k)
            d[f"d10_L{k}"] = p.d10.shift(k)
        d = d.loc[start:end].dropna()
        m = sm.OLS(d.y, sm.add_constant(d.drop(columns="y"))).fit(cov_type="HAC", cov_kwds={"maxlags": L})
        for fac in ("tsx", "d10"):
            names = [f"{fac}_L{k}" for k in range(L + 1)]
            c = np.zeros(len(m.params)); c[[list(m.params.index).index(n) for n in names]] = 1
            tt = m.t_test(c)
            rows.append({"series": lab, "factor": fac, "lags": L, "n": int(m.nobs), "beta_contemporaneous": m.params[f"{fac}_L0"],
                         "beta_sum_lags": float(tt.effect[0]), "t_sum_NW": float(tt.tvalue[0][0])})
    return pd.DataFrame(rows)


def quarterly_regression(p, start, end, cols):
    w = p.loc[start:end]
    q = pd.DataFrame({"tsx_ex": compound(w.tsx - w.tbill, "Q")})
    dq = w.d10.groupby(w.index.to_period("Q")).agg(["sum", "count"])       # quarterly change = sum of monthly changes
    dq = dq[dq["count"] == 3]["sum"]
    dq.index = dq.index.to_timestamp(how="end").normalize()
    q["d10"] = dq
    rows = []
    for lab, col in cols:
        y = compound(w[col] - w.tbill, "Q")
        rows.append(factor_table(lab + " (quarterly)", y, q[["tsx_ex", "d10"]], hac_lags=2))
    return pd.DataFrame(rows)


def fig_beta(B, dm, qr):
    plt = setup_mpl()
    b = {"Teranet-NBC": (COLORS["house"], ["Teranet-NBC (SA) - reported", "Teranet-NBC (SA) - unsmoothed"], "Teranet-NBC (SA) reported"),
         "CREA MLS HPI": (COLORS["crea"], ["CREA MLS HPI (SA) - reported", "CREA MLS HPI (SA) - unsmoothed"], "CREA MLS HPI (SA) reported")}
    Bt = B.set_index("series"); Bt.index = Bt.index.str.replace(r" \(rho=.*\)", "", regex=True)
    meth = ["Reported\n(monthly)", "Unsmoothed\n(monthly)", "Dimson sum\n(6 lags)", "Reported\n(quarterly)"]
    fig, ax = plt.subplots(figsize=(6.8, 3.6)); wdt = 0.36
    for j, (nm, (c, keys, dkey)) in enumerate(b.items()):
        vals = [Bt.loc[keys[0], "beta_tsx_ex"], Bt.loc[keys[1], "beta_tsx_ex"],
                dm[(dm.series == dkey) & (dm.factor == "tsx")].beta_sum_lags.iloc[0],
                qr[qr.series == dkey + " (quarterly)"].beta_tsx_ex.iloc[0]]
        xs = np.arange(4) + (j - 0.5) * wdt
        ax.bar(xs, vals, width=wdt - 0.03, color=c, label=nm)
        for x, v in zip(xs, vals):
            ax.text(x, v + 0.006, f"{v:.2f}", ha="center", fontsize=8, color=COLORS["ink"])
    ref = Bt.loc["REIT ETF XRE", "beta_tsx_ex"]
    ax.axhline(ref, color=COLORS["reit"], lw=1.4, ls="--"); ax.text(3.45, ref + 0.012, f"REIT ETF (XRE): {ref:.2f}", ha="right", fontsize=8, color=COLORS["ink2"])
    ax.set_xticks(range(4)); ax.set_xticklabels(meth); ax.grid(axis="x", visible=False)
    ax.set_ylabel("Beta to S&P/TSX excess return"); ax.set_title("Reported house-price betas are tiny; Dimson lags recover some, not most")
    ax.legend(loc="center left", bbox_to_anchor=(0.0, 0.55), fontsize=8)
    finish_fig(fig, "fig_factors_beta.png")


def main():
    panel = R.build(); p = R.window(panel)
    A = regress_set(panel, "2002-11", "2026-10", [("Teranet-NBC (SA)", "h_tnb_c11_sa")])
    B = regress_set(panel, "2005-02", "2026-10", [("Teranet-NBC (SA)", "h_tnb_c11_sa"), ("CREA MLS HPI (SA)", "h_crea_aggregate_sa")])
    C = regress_set(panel, "2007-06", "2026-10", [("Teranet-NBC (SA)", "h_tnb_c11_sa")], with_size=True, label_suffix=" +size")
    A.insert(0, "panel", "A: 2002-11.. (market, d10)"); B.insert(0, "panel", "B: 2005-02.. (incl. CREA)")
    C.insert(0, "panel", "C: 2007-06.. incl. small-cap spread")
    tab = pd.concat([A, B, C], ignore_index=True)
    tab.to_csv(OUT / "tbl_factors.csv", index=False)

    dm = dimson(panel, "2005-02", "2026-10", [("Teranet-NBC (SA) reported", "h_tnb_c11_sa"), ("CREA MLS HPI (SA) reported", "h_crea_aggregate_sa"),
                                          ("REIT ETF XRE", "reit")])
    dm.to_csv(OUT / "tbl_factors_dimson.csv", index=False)
    qr = quarterly_regression(p, "2005-02", "2026-10", [("Teranet-NBC (SA) reported", "h_tnb_c11_sa"), ("CREA MLS HPI (SA) reported", "h_crea_aggregate_sa"),
                                                       ("REIT ETF XRE", "reit")])
    qr.to_csv(OUT / "tbl_factors_quarterly.csv", index=False)

    pd.set_option("display.width", 260, "display.max_columns", 40, "display.float_format", lambda v: f"{v:,.3f}")
    show = ["series", "n", "alpha_ann", "alpha_t", "alpha_t_NW", "beta_tsx_ex", "t_tsx_ex", "beta_d10", "t_d10", "implied_duration_yrs",
            "r2", "tracking_error", "info_ratio"]
    print(A[show].to_string(index=False)); print(); print(B[show].to_string(index=False)); print(); print(C[show + ["beta_small_minus_tsx", "t_small_minus_tsx"]].to_string(index=False))
    print("\nDimson (6 lags):"); print(dm.to_string(index=False))
    print("\nQuarterly:"); print(qr[["series", "n", "beta_tsx_ex", "t_tsx_ex", "beta_d10", "t_d10", "r2", "alpha_ann", "alpha_t"]].to_string(index=False))
    A[["series", "var_share_tsx_ex", "var_share_d10", "r2"]].to_csv(OUT / "tbl_factors_variance.csv", index=False)

    fig_beta(B, dm, qr)
    print("\nfigure written")


if __name__ == "__main__":
    main()
