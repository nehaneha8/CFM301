"""Step 6 - Requirement 11: how sensitive are the conclusions to the assumptions?

One generic analyser re-runs the hedge test, the smoothing/unsmoothing comparison and the factor regression for
every alternative assumption:
    sub-periods (pre/post 2008, 2021-23 inflation surge, post-2022 rate hikes)      different real-estate index
    (CREA, smoothed Teranet, NSA, city indices)                                      data frequency (monthly / quarterly / annual)
    inflation measure (headline, core ex food & energy, CPI-trim, NSA)               rho used to unsmooth (own, 0.3, 0.7, 0.86)
    RRB maturity assumption; leverage: down payment, rent carry, mortgage-rate proxy, sub-period.
It then flags which of the five headline conclusions differ from the base case.

Outputs: output/tbl_sensitivity.csv (every scenario), tbl_sensitivity_conclusions.csv (compact), tbl_sensitivity_leverage.csv
"""
import importlib
import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
import returns as R
from common import OUT, COLORS, SAMPLE_START, SAMPLE_END, ann_vol, ar1, unsmooth, compound, setup_mpl, finish_fig

L = importlib.import_module("05_lifecycle_leverage")


# ----------------------------------------------------------------------------- frequency conversion
def to_freq(df, flow_cols, f):
    """Monthly -> calendar quarter ('Q') / year ('A'): returns are compounded, `flow_cols` (yield changes) are summed.
    Only complete periods are kept."""
    if f == "M":
        return df, 12
    need = {"Q": 3, "A": 12}[f]
    per = df.index.to_period({"Q": "Q", "A": "Y"}[f])
    out = {}
    for c in df.columns:
        g = df[c].groupby(per)
        out[c] = g.sum() if c in flow_cols else (1 + df[c]).groupby(per).prod() - 1
    out = pd.DataFrame(out)
    out = out[df.iloc[:, 0].groupby(per).size() == need]
    out.index = out.index.to_timestamp(how="end").normalize()
    return out, {"Q": 4, "A": 1}[f]


def nw_t(x, lags):
    x = x.dropna()
    m = sm.OLS(x, np.ones(len(x))).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    return float(m.params.iloc[0]), float(m.tvalues.iloc[0])


def analyse(d, k, rho="own"):
    """d: columns house, reit, tsx, rf, pi, d10 at frequency k per year (12 / 4 / 1)."""
    d = d.dropna(subset=["house", "reit", "tsx", "rf", "pi", "d10"])
    n = len(d)
    out = {"n_obs": n}
    # --- hedge vs beat
    c, pv = stats.pearsonr(d.house, d.pi) if n > 6 else (np.nan, np.nan)
    ex, t = nw_t(d.house - d.pi, max(1, 3 if k == 12 else 1))
    out.update(house_corr_infl=c, house_corr_infl_p=pv, house_excess_over_infl_ann=ex * k, house_excess_t=t,
               house_beats_infl=bool(ex > 0 and t > 1.96), house_hedges_infl=bool(c > 0 and pv < 0.10))
    # --- smoothing
    r_hat = ar1(d.house)
    rho_used = r_hat if rho == "own" else float(rho)
    un = (d.house - rho_used * d.house_prev) / (1 - rho_used) if "house_prev" in d else unsmooth(d.house, rho_used)
    idx = d.index.intersection(un.dropna().index)
    sh = lambda x, rf: ((x - rf).mean() / (x - rf).std(ddof=1)) * np.sqrt(k)
    out.update(house_ar1=r_hat, rho_used=rho_used, house_sharpe_reported=sh(d.house.loc[idx], d.rf.loc[idx]),
               house_sharpe_unsmoothed=sh(un.loc[idx], d.rf.loc[idx]), reit_sharpe=sh(d.reit.loc[idx], d.rf.loc[idx]),
               tsx_sharpe=sh(d.tsx.loc[idx], d.rf.loc[idx]), house_vol_reported=d.house.loc[idx].std() * np.sqrt(k),
               house_vol_unsmoothed=un.loc[idx].std() * np.sqrt(k))
    # --- factor regression
    X = sm.add_constant(pd.DataFrame({"tsx_ex": (d.tsx - d.rf).loc[idx], "d10": d.d10.loc[idx]}))
    for lab, y in (("house_unsm", un.loc[idx] - d.rf.loc[idx]), ("house_rep", d.house.loc[idx] - d.rf.loc[idx]),
                   ("reit", d.reit.loc[idx] - d.rf.loc[idx])):
        m = sm.OLS(y, X).fit()
        out.update({f"{lab}_beta_tsx": m.params["tsx_ex"], f"{lab}_t_tsx": m.tvalues["tsx_ex"], f"{lab}_beta_d10": m.params["d10"],
                    f"{lab}_t_d10": m.tvalues["d10"], f"{lab}_alpha_ann": m.params["const"] * k, f"{lab}_t_alpha": m.tvalues["const"],
                    f"{lab}_r2": m.rsquared})
    return out


def build_frame(p, house_col, infl_col, start, end, freq="M", reit_col="reit"):
    w = p.loc[start:end]
    d = pd.DataFrame({"house": w[house_col], "reit": w[reit_col], "tsx": w.tsx, "rf": w.tbill, "pi": w[infl_col], "d10": w.d10})
    prev = p[house_col].shift(1).loc[start:end]                 # prior-month return, taken from before the window start
    d, k = to_freq(d, ["d10"], freq)
    if freq == "M":
        d["house_prev"] = prev
    return d, k


def scenario_rows(p):
    base = dict(house_col="h_tnb_c11_sa", infl_col="pi_headline_sa", start=SAMPLE_START, end=SAMPLE_END, freq="M")
    S = []

    def add(group, label, rho="own", p_=None, **kw):
        cfg = {**base, **kw}
        d, k = build_frame(p if p_ is None else p_, **cfg)
        S.append({"group": group, "scenario": label, **analyse(d, k, rho)})

    add("0 Base case", "Teranet SA, 2002-11..2026-10, monthly, headline SA CPI, rho = own AR(1)")
    # --- sub-periods
    for lab, a, b in (("Pre-2008: 2002-11..2007-12", "2002-11", "2007-12"), ("Post-2008: 2008-01..2026-10", "2008-01", "2026-10"),
                      ("Inflation surge: 2021-01..2023-12", "2021-01", "2023-12"), ("Rate hikes and after: 2022-03..2026-10", "2022-03", "2026-10")):
        add("1 Sample period", lab, start=a, end=b)
    # --- index
    add("2 Real-estate index", "CREA MLS HPI composite (SA), 2005-02..", house_col="h_crea_aggregate_sa", start="2005-02")
    add("2 Real-estate index", "Teranet smoothed (SA) = what was published to Aug-2022", house_col="h_tnb_c11_smsa")
    add("2 Real-estate index", "Teranet NSA with NSA headline CPI", house_col="h_tnb_c11_idx", infl_col="pi_headline_nsa")
    for lab, col in (("Toronto", "on_toronto"), ("Vancouver", "bc_vancouver"), ("Calgary", "ab_calgary"), ("Montreal", "qc_montreal")):
        add("2 Real-estate index", f"Teranet {lab} (SA) instead of national", house_col=f"h_tnb_{col}_sa")
    add("2 Real-estate index", "REIT leg = REIT index built from stocks (VW) instead of XRE", reit_col="reit_vw")
    # --- frequency
    add("3 Frequency", "Quarterly (calendar quarters)", freq="Q")
    add("3 Frequency", "Annual (calendar years)", freq="A")
    # --- inflation measure
    add("4 Inflation measure", "Core CPI excl. food & energy (SA)", infl_col="pi_core_xfe_sa")
    add("4 Inflation measure", "CPI-trim", infl_col="pi_cpi_trim")
    add("4 Inflation measure", "CPI-median", infl_col="pi_cpi_median")
    # --- rho
    for r_ in (0.3, 0.7, 0.86):
        add("5 Unsmoothing rho", f"rho fixed at {r_}", rho=r_)
    return pd.DataFrame(S)


def rrb_sensitivity():
    rows = []
    for T in (15, 25, 35):
        p = R.window(R.build(rrb_maturity=T))
        pi = compound(p.pi_headline_sa, "A")
        rr = compound(p.rrb, "A")
        c, pv = stats.pearsonr(rr, pi)
        rows.append({"rrb_assumed_maturity_years": T, "rrb_mean_return_ann": p.rrb.mean() * 12, "rrb_vol_ann": ann_vol(p.rrb),
                     "rrb_corr_with_inflation_annual": c, "p_value": pv})
    return pd.DataFrame(rows)


def leverage_sensitivity(p, mkt):
    rho = ar1(p.loc[SAMPLE_START:SAMPLE_END].h_tnb_c11_sa)       # p is the full panel: windows are selected by leverage_table
    pu = p.assign(h_unsm=unsmooth(p.h_tnb_c11_sa, rho))
    rows = []
    for per, a, b in (("full 2002-11..2026-10", "2002-11", "2026-10"), ("2002-11..2021-12", "2002-11", "2021-12"),
                      ("2022-01..2026-10 (rate hikes)", "2022-01", "2026-10")):
        for series, col in (("reported", "h_tnb_c11_sa"), ("unsmoothed", "h_unsm")):
            for kind in ("gb5y_spread", "posted"):
                for carry in (0.0, L.PARAMS["net_housing_carry"]):
                    t = L.leverage_table(pu, mkt, start=a, end=b, kind=kind, house_col=col, carries=(carry,))
                    reit_sh = t[t.position.str.startswith("REIT")].sharpe.iloc[0]
                    for _, r in t[t.position.str.startswith("Homeowner")].iterrows():
                        rows.append({"period": per, "house_series": series, "mortgage_rate": "5y GoC + 1.5pp" if kind == "gb5y_spread" else "5y posted rate",
                                     "net_rent_carry": carry, "down_payment": r.down_payment, "mean_ann": r.mean_ann, "vol_ann": r.vol_ann,
                                     "sharpe": r.sharpe, "reit_sharpe_same_window": reit_sh, "beats_reit_sharpe": bool(r.sharpe > reit_sh)})
    return pd.DataFrame(rows)


def conclusions(df):
    """Five headline conclusions, each True/False, and whether it matches the base case."""
    c = pd.DataFrame({
        "C1 house is NOT an inflation hedge (corr n.s.)": ~df.house_hedges_infl,
        "C2 house beats inflation": df.house_beats_infl,
        "C3 unsmoothed Sharpe below reported": df.house_sharpe_unsmoothed < df.house_sharpe_reported,
        "C4 unsmoothed house equity beta n.s. (|t|<2)": df.house_unsm_t_tsx.abs() < 2,
        "C5 REIT has no significant alpha (|t|<2)": df.reit_t_alpha.abs() < 2})
    c.insert(0, "scenario", df.group.str[2:] + ": " + df.scenario)
    base = c.iloc[0, 1:]
    c["conclusions_changed_vs_base"] = (c.iloc[:, 1:6] != base).sum(axis=1)
    return c


def rho_curve(p):
    """Sharpe ratio of the unsmoothed Teranet index as a function of the assumed rho."""
    w = p.loc[SAMPLE_START:SAMPLE_END]
    rows = []
    for rho in np.arange(0, 0.91, 0.05):
        un = unsmooth(p.h_tnb_c11_sa, rho).loc[SAMPLE_START:SAMPLE_END].dropna()
        x = un - w.tbill.loc[un.index]
        rows.append({"rho": round(float(rho), 2), "sharpe_unsmoothed": x.mean() / x.std(ddof=1) * np.sqrt(12), "vol_ann": un.std() * np.sqrt(12)})
    return pd.DataFrame(rows)


def rho_figure(p, curve):
    plt = setup_mpl()
    w = p.loc[SAMPLE_START:SAMPLE_END]
    sh = lambda s: ((s - w.tbill).dropna().mean() / (s - w.tbill).dropna().std(ddof=1)) * np.sqrt(12)
    fig, ax = plt.subplots(figsize=(6.6, 3.7))
    ax.plot(curve.rho, curve.sharpe_unsmoothed, color=COLORS["house"], marker="o", ms=3.5, label="Teranet unsmoothed with assumed rho")
    for lab, v, key, ls in (("Teranet as reported", sh(w.h_tnb_c11_sa), "house", (0, (5, 2))), ("S&P/TSX", sh(w.tsx), "tsx", "-"), ("REIT ETF (XRE)", sh(w.reit), "reit", "-")):
        ax.axhline(v, color=COLORS[key], ls=ls, lw=1.3)
        ax.text(0.905, v + 0.03, f"{lab} {v:.2f}", ha="right", fontsize=8, color=COLORS["ink2"])
    own = ar1(w.h_tnb_c11_sa)
    ax.axvline(own, color=COLORS["ink2"], lw=0.8, alpha=0.5); ax.text(own + 0.01, 0.02, f"own AR(1) = {own:.2f}", fontsize=8, color=COLORS["ink2"], rotation=90, va="bottom")
    ax.set_xlabel("Assumed smoothing parameter rho"); ax.set_ylabel("Sharpe ratio (annualised)")
    ax.set_title("How attractive is housing after unsmoothing? It depends on rho"); ax.set_ylim(0, 1.6); ax.set_xlim(0, 0.92)
    ax.text(0.36, 1.07, "Teranet unsmoothed", color=COLORS["ink2"], fontsize=8, ha="left")
    finish_fig(fig, "fig_sensitivity_rho.png")


def main():
    mkt, hous, con = R.load()
    panel = R.build()
    sc = scenario_rows(panel)
    sc.to_csv(OUT / "tbl_sensitivity.csv", index=False)
    cc = conclusions(sc); cc.to_csv(OUT / "tbl_sensitivity_conclusions.csv", index=False)
    rr = rrb_sensitivity(); rr.to_csv(OUT / "tbl_sensitivity_rrb.csv", index=False)
    lv = leverage_sensitivity(panel, mkt); lv.to_csv(OUT / "tbl_sensitivity_leverage.csv", index=False)
    curve = rho_curve(panel); curve.to_csv(OUT / "tbl_sensitivity_rho_curve.csv", index=False); rho_figure(panel, curve)

    pd.set_option("display.width", 280, "display.max_columns", 40, "display.max_colwidth", 70, "display.float_format", lambda v: f"{v:,.2f}")
    show = ["scenario", "n_obs", "house_corr_infl", "house_corr_infl_p", "house_excess_over_infl_ann", "house_excess_t", "house_ar1", "rho_used",
            "house_sharpe_reported", "house_sharpe_unsmoothed", "reit_sharpe", "house_unsm_beta_tsx", "house_unsm_t_tsx", "house_unsm_beta_d10",
            "house_unsm_t_alpha", "reit_beta_tsx", "reit_beta_d10", "reit_t_alpha"]
    print(sc[show].to_string(index=False))
    print("\nConclusion flags (True = conclusion holds):"); print(cc.to_string(index=False))
    print("\nRRB maturity assumption:"); print(rr.to_string(index=False))
    print("\nLeverage sensitivity (10% down):"); print(lv[lv.down_payment == 0.10].to_string(index=False))


if __name__ == "__main__":
    main()
