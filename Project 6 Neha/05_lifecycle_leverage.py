"""Step 5 - Requirements 8, 9, 10: life-cycle check, human capital & housing, leverage.

8  Life cycle   Survey of Financial Security (Statistics Canada 11-10-0016-01): do older households run down housing equity?
               Plus a retirement-income comparison: downsizing vs reverse mortgage vs annuitising financial assets.
9  Human capital correlations of house-price growth with earnings growth, TSX returns (and Calgary vs oil), and a
               worked "stock or bond?" example in the style of slide 47 (the slide text itself is not in the course file,
               so the example follows the assignment's description; every assumption is in PARAMS).
10 Leverage    5% / 10% / 20% down, mortgage interest included, vs the unlevered price index and the REIT ETF.

ALL ASSUMPTIONS THAT ARE NOT DATA ARE IN `PARAMS` BELOW and are saved to output/params_lifecycle_leverage.json.
Canadian insured-mortgage rules used (in force since Dec 2024; verify before relying on them):
  minimum down payment 5% of the first $500,000 + 10% of the part from $500,000 to $1.5 million + 20% above $1.5M;
  insured-mortgage premium 4.00% (5-9.99% down), 3.10% (10-14.99%), 2.80% (15-19.99%), none at >=20% down.
"""
import json
import numpy as np
import pandas as pd
from scipy import stats
import returns as R
from common import OUT, CLEAN, COLORS, compound, ann_vol, sharpe, setup_mpl, finish_fig

PARAMS = dict(
    # --- retirement income comparison (65+ household)
    downsize_price_fraction=0.70,      # buy a home worth 70% of the one sold
    selling_cost=0.05,                 # agent commission + legal on sale
    buying_cost=0.015,                 # land transfer tax + legal on purchase
    reverse_mortgage_ltv=0.35,         # share of home value lent (lenders cap at ~55% depending on age/location)
    reverse_mortgage_fixed_cost=2500,  # appraisal + legal, C$
    reverse_mortgage_spread=0.015,     # rate = 5-year conventional posted mortgage rate + spread
    expected_inflation=0.02,           # Bank of Canada target, used to deflate the reverse-mortgage balance
    income_horizon_years=20,           # released equity is paid out as an inflation-indexed income over 20 years
    # --- human capital worked example
    hc_age=30, hc_retire_age=65, hc_income=100_000, hc_real_wage_growth=0.01, hc_financial_assets=50_000,
    hc_down_payment_share=0.10, risk_aversion=4.0, stylised_stock_like_beta=0.6,   # risk aversion 4 as in the course deck (slide 46)
    # --- slides 46-47 of the course deck, used exactly (human capital: 3 investors with C$2m of savings)
    slide_savings=2_000_000, slide_pay=100_000, slide_years=30, slide_discount=0.03,
    slide_equity_premium=0.058, slide_equity_vol=0.17, slide_risk_aversion=4.0,
    # --- slide 42 (leveraged home) and the mortgage rules
    slide42_price=800_000, slide42_down=0.10,
    amortization_years=30,             # first-time buyers may use 30 years since 15-Dec-2024 (Finance Canada)
    amortization_surcharge=0.002,      # CMHC: +0.20% premium when amortization exceeds 25 years
    qualifying_rate_floor=0.0525, qualifying_rate_add=0.02,   # slide 42: qualify at the higher of 5.25% or contract rate + 2% (deck's figure, NOT independently verified)
    # --- leverage illustration
    down_payments=[0.05, 0.06875, 0.10, 0.20],   # 6.875% = the minimum down payment on the deck's C$800k home

    mortgage_spread_over_gb5y=0.015,   # contract-rate proxy = 5-year GoC yield + 1.5pp
    net_housing_carry=0.02,            # net imputed rent after property tax/maintenance/insurance, per year (carry case)
    holding_years=5,                   # mortgage term for the buy-and-hold cohort exercise
)

AGES = ["Under 35 years", "35 to 44 years", "45 to 54 years", "55 to 64 years", "65 years and older", "All ages"]


# ============================================================================= 8. life cycle
def sfs_housing():
    d = pd.read_csv(CLEAN / "sfs_clean.csv")
    g = lambda stat, item: d[(d.stat == stat) & (d.item == item)].set_index(["age", "wave"]).value
    AV, PC, NUM, SH = ("Average value for those holding asset or debt", "Percentage holding asset or debt",
                       "Number holding asset or debt", "Percentage of total assets or total debts")
    PR, MG, NW, FA = "Principal residence", "Mortgage on principal residence", "Net worth (total assets less total debt)", \
        "Financial assets, non pension"
    t = pd.DataFrame({
        "owner_rate_pct": g(PC, PR), "avg_home_value_owner": g(AV, PR), "median_home_value_owner": g("Median value for those holding asset or debt", PR),
        "mortgage_holders_pct_of_all": g(PC, MG), "avg_mortgage_mortgagor": g(AV, MG),
        "n_owners": g(NUM, PR), "n_mortgagors": g(NUM, MG), "avg_net_worth": g(AV, NW), "home_share_of_total_assets_pct": g(SH, PR),
        "avg_fin_assets_nonpension_holder": g(AV, FA), "median_fin_assets_nonpension_holder": g("Median value for those holding asset or debt", FA),
        "fin_assets_holder_pct": g(PC, FA)})
    t["share_owners_with_mortgage"] = t.n_mortgagors / t.n_owners
    t["mortgage_free_share_of_owners"] = 1 - t.share_owners_with_mortgage
    t["avg_mortgage_per_owner"] = t.avg_mortgage_mortgagor * t.share_owners_with_mortgage
    t["avg_housing_equity_per_owner"] = t.avg_home_value_owner - t.avg_mortgage_per_owner
    t["housing_equity_per_family"] = t.avg_housing_equity_per_owner * t.owner_rate_pct / 100      # incl. non-owners
    t["housing_equity_share_of_net_worth"] = t.housing_equity_per_family / t.avg_net_worth
    t = t.reset_index()
    t["age"] = pd.Categorical(t.age, AGES, ordered=True)
    return t.sort_values(["wave", "age"]).reset_index(drop=True)


def annuity_payment(pv, real_rate, n):
    return pv * real_rate / (1 - (1 + real_rate) ** (-n))


def retirement_income(sfs, mkt, params=PARAMS, wave=2023):
    """Income that downsizing, a reverse mortgage, or annuitising financial assets could provide to the 65+ household."""
    row = sfs[(sfs.wave == wave) & (sfs.age == "65 years and older")].iloc[0]
    P_mean, M = row.avg_home_value_owner, row.avg_mortgage_per_owner
    r_real = mkt.rrb_real.dropna().iloc[-1] / 100                       # latest RRB real yield, risk-free real rate
    mort_rate = mkt.mortgage5y.dropna().iloc[-1] / 100 + params["reverse_mortgage_spread"]
    n = params["income_horizon_years"]
    out = []
    real_i = (1 + mort_rate) / (1 + params["expected_inflation"]) - 1           # real rate on the reverse mortgage
    years_to_exhaust = np.log(1 / params["reverse_mortgage_ltv"]) / np.log(1 + real_i)
    # average owner: SFS average home value, average mortgage per owner, average financial assets of holders.
    # median owner: SFS median home value; the median 65+ owner is MORTGAGE-FREE (>50% of owners have no mortgage);
    #               median financial assets of holders.
    cases = (("average owner", P_mean, M, row.avg_fin_assets_nonpension_holder),
             ("median owner", row.median_home_value_owner, 0.0 if row.mortgage_free_share_of_owners > 0.5 else M,
              row.median_fin_assets_nonpension_holder))
    for lab, P, Mx, fin in cases:
        sell = P * (1 - params["selling_cost"])
        new = P * params["downsize_price_fraction"] * (1 + params["buying_cost"])
        down = max(sell - Mx - new, 0)
        rm = max(P * params["reverse_mortgage_ltv"] - Mx - params["reverse_mortgage_fixed_cost"], 0)
        bal = P * params["reverse_mortgage_ltv"] * (1 + real_i) ** n                 # real balance after n years
        out.append({"household": f"65+ {lab} (SFS {wave})", "home_value": P, "mortgage_outstanding": Mx,
                    "released_by_downsizing": down, "income_downsizing_per_yr": annuity_payment(down, r_real, n),
                    "released_by_reverse_mortgage": rm, "income_reverse_mortgage_per_yr": annuity_payment(rm, r_real, n),
                    "reverse_mortgage_real_balance_after_horizon": bal, "home_equity_left_after_horizon": P - bal,
                    "years_until_reverse_mortgage_exceeds_home_value": years_to_exhaust,
                    "financial_assets_nonpension": fin, "income_annuitising_financial_assets_per_yr": annuity_payment(fin, r_real, n),
                    "real_rate_used": r_real, "reverse_mortgage_rate": mort_rate})
    return pd.DataFrame(out)


# ============================================================================= 9. human capital
def human_capital_corr(p):
    w = p.loc["2002-11":"2026-09"]
    pairs = [("National: house prices vs average weekly earnings", "h_tnb_c11_sa", "awe_canada"),
             ("National: house prices vs S&P/TSX total return", "h_tnb_c11_sa", "tsx"),
             ("National: earnings vs S&P/TSX total return", "awe_canada", "tsx"),
             ("Toronto: house prices vs Ontario earnings", "h_tnb_on_toronto_sa", "awe_ontario"),
             ("Vancouver: house prices vs B.C. earnings", "h_tnb_bc_vancouver_sa", "awe_british_columbia"),
             ("Calgary: house prices vs Alberta earnings", "h_tnb_ab_calgary_sa", "awe_alberta"),
             ("Calgary: house prices vs WTI oil", "h_tnb_ab_calgary_sa", "wti"),
             ("Calgary: house prices vs S&P/TSX total return", "h_tnb_ab_calgary_sa", "tsx"),
             ("Alberta earnings vs WTI oil", "awe_alberta", "wti"),
             ("Alberta earnings vs S&P/TSX total return", "awe_alberta", "tsx")]
    rows = []
    for lab, a, b in pairs:
        for fl, f in (("quarterly", "Q"), ("annual", "A")):
            x = pd.concat([compound(w[a], f), compound(w[b], f)], axis=1).dropna()
            r, pv = stats.pearsonr(x.iloc[:, 0], x.iloc[:, 1])
            slope = np.polyfit(x.iloc[:, 1], x.iloc[:, 0], 1)[0]
            rows.append({"pair": lab, "frequency": fl, "n": len(x), "corr": r, "p_value": pv, "beta_first_on_second": slope})
    return pd.DataFrame(rows)


def merton_example(p, mkt, hcb, price, params=PARAMS):
    """Slide-47-style 'stock or bond?' example.  Human capital H = PV of future earnings, discounted at the real risk-free
    rate plus beta_H x equity premium.  Optimal equity exposure = (mu - rf)/(gamma sigma^2) x total wealth (Merton)."""
    w = p.loc["2002-11":"2026-10"]
    ex = (w.tsx - w.tbill)
    erp, sig = ex.mean() * 12, ann_vol(w.tsx)
    rf = mkt.rrb_real.dropna().iloc[-1] / 100
    g, n = params["hc_real_wage_growth"], params["hc_retire_age"] - params["hc_age"]
    down = params["hc_down_payment_share"]
    beta_house = hcb.loc[("National: house prices vs S&P/TSX total return", "annual"), "beta_first_on_second"]
    rows = []
    for lab, bH in (("Safe human capital (national wage beta to TSX)", max(hcb.loc[("National: earnings vs S&P/TSX total return", "annual"), "beta_first_on_second"], 0)),
                    ("Risky human capital (Alberta wage beta to TSX)", max(hcb.loc[("Alberta earnings vs S&P/TSX total return", "annual"), "beta_first_on_second"], 0)),
                    ("Stylised stock-like human capital (assumed beta)", params["stylised_stock_like_beta"])):
        disc = rf + bH * erp
        H = sum(params["hc_income"] * (1 + g) ** t / (1 + disc) ** t for t in range(1, n + 1))
        house_equity = price * down
        total = H + params["hc_financial_assets"] + house_equity    # NET wealth: human capital + financial assets + house equity
        target = erp / (params["risk_aversion"] * sig ** 2) * total   # Merton: optimal equity exposure on net wealth
        hc_exp, house_exp = bH * H, beta_house * price
        direct = target - hc_exp - house_exp
        rows.append({"case": lab, "beta_human_capital": bH, "discount_rate": disc, "human_capital_PV": H,
                     "house_price": price, "house_equity": house_equity, "financial_assets": params["hc_financial_assets"],
                     "total_wealth": total, "merton_equity_exposure_total": target, "equity_exposure_of_human_capital": hc_exp,
                     "equity_exposure_of_house_unlevered": house_exp, "required_direct_equity": direct,
                     "required_direct_equity_over_financial_assets": direct / params["hc_financial_assets"],
                     "equity_premium_used": erp, "equity_vol_used": sig, "risk_aversion": params["risk_aversion"],
                     "house_levered_exposure_to_housing_x_financial_assets": price / params["hc_financial_assets"]})
    return pd.DataFrame(rows)


# ============================================================================= 10. leverage
def min_down_payment(price):
    return 0.05 * min(price, 500_000) + 0.10 * max(min(price, 1_500_000) - 500_000, 0) + 0.20 * max(price - 1_500_000, 0)


def premium_rate(down_share, surcharge=0.0):
    """CMHC premium on the insured loan: 4.00% (LTV 90.01-95%), 3.10% (85.01-90%), 2.80% (80.01-85%), none at 20%+ down.
    `surcharge` is the +0.20% added when the amortization exceeds 25 years (not charged when there is no premium)."""
    base = 0.04 if down_share < 0.10 else 0.031 if down_share < 0.15 else 0.028 if down_share < 0.20 else 0.0
    return base + surcharge if base > 0 else 0.0


def amortization_surcharge(params=PARAMS):
    return params["amortization_surcharge"] if params["amortization_years"] > 25 else 0.0


def qualifying_rate(contract_rate, params=PARAMS):
    """Stress-test rate: higher of the floor (5.25%) and the contract rate + 2 percentage points (slide 42; unverified)."""
    return max(params["qualifying_rate_floor"], contract_rate + params["qualifying_rate_add"])


def slide47_example(params=PARAMS, exact=False):
    """Slides 46-47 of the course deck. Three investors, each with C$2m of savings. Human capital (HC) = C$100,000 a year for
    30 years discounted at 3% (the deck rounds the C$1.96m annuity to C$2m). Target stock share = equity premium / (risk
    aversion x variance) = 5.8% / (4 x 0.17^2) = about 50% of TOTAL wealth (savings + HC).
        stocks to buy with savings = target share x (savings + HC) - stock-like HC;  share of savings in stocks = that / savings.
    exact=False reproduces the deck (HC = C$2m, share = 50%); exact=True uses the exact annuity and the exact share."""
    S, n, r = params["slide_savings"], params["slide_years"], params["slide_discount"]
    hc = params["slide_pay"] * (1 - (1 + r) ** -n) / r if exact else 2_000_000.0
    share = params["slide_equity_premium"] / (params["slide_risk_aversion"] * params["slide_equity_vol"] ** 2) if exact else 0.50
    rows = []
    for lab, hc_i, stock_like in (("No human capital", 0.0, 0.0), ("+ safe human capital", hc, 0.0), ("+ risky (stock-like) human capital", hc, hc)):
        total = S + hc_i
        target = share * total
        buy = target - stock_like
        rows.append({"investor": lab, "savings": S, "human_capital": hc_i, "total_wealth": total, "target_stock_share": share,
                     "target_in_stocks": target, "stocks_already_held_via_job": stock_like, "stocks_to_buy_with_savings": buy,
                     "share_of_savings_in_stocks": buy / S, "version": "exact annuity and share" if exact else "deck (rounded)"})
    return pd.DataFrame(rows)


def slide42_example(params=PARAMS):
    """Slide 42: a C$800,000 home with 10% down is 10x leverage: +5% price -> +50% on equity, -10% -> -100% (interest and costs ignored).
    The same home when the CMHC insurance premium is added to the loan (the premium is a one-time cost, so debt is higher than the
    slide shows), with and without the 0.20% surcharge for a 30-year amortization, and at the minimum down payment (6.875%)."""
    P0, d = params["slide42_price"], params["slide42_down"]
    sur = amortization_surcharge(params)
    dmin = min_down_payment(P0) / P0
    cases = [("Slide 42 as shown (no interest, no premium)", d, 0.0),
             ("10% down, premium added to loan, 25-year amortization", d, premium_rate(d, 0.0)),
             ("10% down, premium added to loan, 30-year amortization", d, premium_rate(d, sur)),
             (f"Minimum down payment ({dmin:.3%}), 30-year amortization", dmin, premium_rate(dmin, sur))]
    rows = []
    for lab, dd, prem in cases:
        cash = dd * P0
        loan = P0 - cash
        premium = prem * loan
        debt = loan + premium
        row = {"scenario": lab, "price": P0, "down_payment_share": dd, "cash_invested": cash, "loan_before_premium": loan,
               "premium_rate": prem, "premium_added_to_loan": premium, "debt": debt, "leverage_price_over_cash": P0 / cash,
               "equity_on_day_one": P0 - debt}
        for lbl, mv in (("up5", 0.05), ("down10", -0.10)):
            pnl = P0 * mv - premium
            row[f"return_on_cash_price_{'+5%' if mv > 0 else '-10%'}"] = pnl / cash
            row[f"equity_after_price_{'+5%' if mv > 0 else '-10%'}"] = P0 * (1 + mv) - debt
        rows.append(row)
    return pd.DataFrame(rows)


def mortgage_rate_monthly(mkt, kind="gb5y_spread", spread=PARAMS["mortgage_spread_over_gb5y"]):
    if kind == "posted":
        y = mkt.mortgage5y
    else:
        y = mkt.gb5y + spread * 100
    return (y / 100).shift(1) / 12        # rate set at start of the month


def levered_equity_returns(p, mkt, d, carry=0.0, kind="gb5y_spread", house_col="h_tnb_c11_sa"):
    """Monthly return on the down payment with constant leverage: R = (r_house + carry/12 - (1-d) * i/12) / d."""
    i = mortgage_rate_monthly(mkt, kind).reindex(p.index)      # rate set at the start of the month (prior month-end yield)
    return (p[house_col] + carry / 12 - (1 - d) * i) / d


def leverage_table(p, mkt, params=PARAMS, start="2002-11", end="2026-10", kind="gb5y_spread", house_col="h_tnb_c11_sa",
                   carries=(0.0, PARAMS["net_housing_carry"]), house_label="Unlevered house (Teranet price index)"):
    w = p.loc[start:end]
    rf = w.tbill
    rows = [{"position": house_label, "down_payment": 1.0, "carry": 0.0, "mean_ann": w[house_col].mean() * 12,
             "vol_ann": ann_vol(w[house_col]), "sharpe": sharpe(w[house_col], rf), "worst_12m": ((1 + w[house_col]).rolling(12).apply(np.prod, raw=True) - 1).min()}]
    for carry in carries:
        for d in params["down_payments"]:
            r = levered_equity_returns(w, mkt, d, carry, kind, house_col).dropna()
            r1 = r.clip(lower=-1)         # equity cannot lose more than 100% in a month
            rows.append({"position": f"Homeowner, {round(d * 100, 1):g}% down" + (" + net rent" if carry else " (price only)"),
                         "down_payment": d, "carry": carry, "mean_ann": r.mean() * 12, "vol_ann": ann_vol(r), "sharpe": sharpe(r, rf.loc[r.index]),
                         "worst_12m": ((1 + r1).rolling(12).apply(np.prod, raw=True) - 1).min(),
                         "months_with_equity_loss_over_50pct": int((r < -0.5).sum())})
    for lab, col in (("REIT ETF XRE (total return)", "reit"), ("S&P/TSX (XIC, total return)", "tsx")):
        rows.append({"position": lab, "down_payment": np.nan, "carry": np.nan, "mean_ann": w[col].mean() * 12, "vol_ann": ann_vol(w[col]),
                     "sharpe": sharpe(w[col], rf), "worst_12m": ((1 + w[col]).rolling(12).apply(np.prod, raw=True) - 1).min()})
    return pd.DataFrame(rows)


def holding_period_table(p, mkt, params=PARAMS, carry=0.0, kind="gb5y_spread", house_col="h_tnb_c11_sa"):
    """Buy-and-hold cohorts: buy in each month, interest-only mortgage (premium capitalised), sell after `holding_years`."""
    Hm = params["holding_years"] * 12
    px = (1 + p[house_col].fillna(0)).cumprod()
    i = mortgage_rate_monthly(mkt, kind).reindex(px.index)
    rows = []
    sur = amortization_surcharge(params)
    for d in params["down_payments"]:
        loan = (1 - d) * (1 + premium_rate(d, sur))
        res = []
        for k in range(len(px) - Hm):
            if px.index[k] < pd.Timestamp("2002-11-30"):
                continue
            P0, PT = px.iloc[k], px.iloc[k + Hm]
            interest = (i.iloc[k + 1:k + Hm + 1] * loan).sum()
            equity_T = PT / P0 - loan
            net_gain = equity_T - d + carry * params["holding_years"] - interest
            res.append(net_gain / d)
        r = pd.Series(res)
        rows.append({"down_payment": d, "premium_rate": premium_rate(d, sur), "carry": carry, "cohorts": len(r),
                     "median_total_return_on_down_payment": r.median(), "p10": r.quantile(.1), "worst": r.min(), "best": r.max(),
                     "share_losing_money": float((r < 0).mean()), "share_losing_all_down_payment": float((r <= -1).mean()),
                     "price_fall_that_wipes_out_equity": 1 - loan})
    return pd.DataFrame(rows)


# ============================================================================= main
def main():
    mkt, hous, con = R.load()
    panel = R.build(); p = R.window(panel)
    json.dump(PARAMS, open(OUT / "params_lifecycle_leverage.json", "w"), indent=2)
    pd.set_option("display.width", 250, "display.max_columns", 40, "display.float_format", lambda v: f"{v:,.3f}")

    # ---------------- 8
    sfs = sfs_housing(); sfs.to_csv(OUT / "tbl_lifecycle_sfs.csv", index=False)
    show = ["wave", "age", "owner_rate_pct", "avg_home_value_owner", "mortgage_free_share_of_owners", "avg_housing_equity_per_owner",
            "housing_equity_share_of_net_worth", "home_share_of_total_assets_pct"]
    s23 = sfs[sfs.wave.isin([2005, 2023])][show]
    print("=== 8. SFS housing by age (2023 constant $)"); print(s23.to_string(index=False))
    ri = retirement_income(sfs, mkt); ri.to_csv(OUT / "tbl_retirement_income.csv", index=False)
    print("\n=== retirement income (65+, SFS 2023)"); print(ri.T.to_string())

    # ---------------- 9
    hcb = human_capital_corr(p); hcb.to_csv(OUT / "tbl_humancapital_corr.csv", index=False)
    print("\n=== 9. human capital correlations"); print(hcb.to_string(index=False))
    g = (p.loc["2002-11":"2026-09"])
    cagr = lambda s: (1 + s.dropna()).prod() ** (12 / len(s.dropna())) - 1
    print(f"\nCAGR 2002-11..2026-09: house prices (Teranet SA) {cagr(g.h_tnb_c11_sa):.3%} vs average weekly earnings {cagr(g.awe_canada):.3%}")
    hcb_i = hcb.set_index(["pair", "frequency"])
    price = float(hous.crea_benchmark_price_nsa.dropna().iloc[-1])           # CREA benchmark home price, Oct 2026 (NSA)
    mw = merton_example(p, mkt, hcb_i, price); mw.to_csv(OUT / "tbl_humancapital_example.csv", index=False)
    print("\n=== worked example"); print(mw.T.to_string())
    s47 = pd.concat([slide47_example(exact=False), slide47_example(exact=True)]); s47.to_csv(OUT / "tbl_slide47_example.csv", index=False)
    print("\n=== slide 47 (deck inputs)"); print(s47.to_string(index=False))

    # ---------------- 10
    print(f"\n=== 10. CREA benchmark price Oct-2026: ${price:,.0f}; minimum down payment ${min_down_payment(price):,.0f} ({min_down_payment(price)/price:.2%})")
    lev = leverage_table(p, mkt); lev.to_csv(OUT / "tbl_leverage.csv", index=False)
    print(lev.to_string(index=False))
    from common import ar1, unsmooth
    rho = ar1(p.h_tnb_c11_sa)
    pu = panel.assign(h_tnb_c11_unsm=unsmooth(panel.h_tnb_c11_sa, rho))      # lag for unsmoothing comes from before the window
    levu = leverage_table(pu, mkt, house_col="h_tnb_c11_unsm", house_label=f"Unlevered house (Teranet UNSMOOTHED, rho={rho:.2f})")
    levu.to_csv(OUT / "tbl_leverage_unsmoothed.csv", index=False)
    print("\n--- same, using the UNSMOOTHED index"); print(levu.to_string(index=False))
    hp = pd.concat([holding_period_table(p, mkt, carry=c) for c in (0.0, PARAMS["net_housing_carry"])])
    hp.to_csv(OUT / "tbl_leverage_holding_period.csv", index=False)
    print("\n5-year buy-and-hold cohorts:"); print(hp.to_string(index=False))
    s42 = slide42_example(); s42.to_csv(OUT / "tbl_slide42_example.csv", index=False)
    print("\n=== slide 42 (C$800k home)"); print(s42.T.to_string())
    pd.DataFrame([{"price": price, "min_down_payment": min_down_payment(price), "min_down_share": min_down_payment(price) / price,
                   "premium_at_min_down": premium_rate(min_down_payment(price) / price),
                   "premium_at_min_down_with_30y_surcharge": premium_rate(min_down_payment(price) / price, amortization_surcharge())}]).to_csv(OUT / "tbl_mortgage_rules_example.csv", index=False)
    fig_lifecycle(sfs)
    fig_leverage(lev, levu)
    print("\nfigures written")


def fig_lifecycle(sfs):
    plt = setup_mpl()
    waves = {2005: "#86b6ef", 2016: "#2a78d6", 2023: "#104281"}        # one-hue sequential ramp (time)
    ages = AGES[:5]; short = ["<35", "35-44", "45-54", "55-64", "65+"]
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.3))
    for ax, col, ttl, f in ((axes[0], "owner_rate_pct", "Homeownership rate, %", lambda v: v),
                            (axes[1], "avg_housing_equity_per_owner", "Housing equity per owner, C\\$000 (2023 dollars)", lambda v: v / 1e3),
                            (axes[2], "mortgage_free_share_of_owners", "Owners with no mortgage, %", lambda v: v * 100)):
        for w, c in waves.items():
            s = sfs[(sfs.wave == w) & sfs.age.isin(ages)].set_index("age").loc[ages, col]
            ax.plot(short, f(s), marker="o", ms=4, color=c, label=str(w))
        ax.set_title(ttl, fontsize=9); ax.set_xlabel("Age of major income earner")
    axes[0].legend(title="SFS wave", fontsize=8, title_fontsize=8, loc="lower right")
    finish_fig(fig, "fig_lifecycle_housing.png")


def fig_leverage(lev, levu):
    plt = setup_mpl()
    def pick(t):
        keep = t.position.str.contains("Unlevered|REIT") | t.position.isin(["Homeowner, 5% down (price only)", "Homeowner, 10% down (price only)", "Homeowner, 20% down (price only)"])
        t = t[keep].copy()
        t.index = [0 if "Unlevered" in x else 1 if "20%" in x else 2 if "10%" in x else 3 if "5%" in x else 4 for x in t.position]
        return t.sort_index()
    a, b = pick(lev), pick(levu)
    names = ["Unlevered\nhouse", "20% down", "10% down", "5% down", "REIT ETF\n(XRE)"]
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 3.7))
    wd = 0.38
    for ax, key, ttl, fmt in ((axes[0], "vol_ann", "Annualised volatility", "{:.0%}"), (axes[1], "sharpe", "Sharpe ratio", "{:.2f}")):
        top = max(a[key].max(), b[key].max())
        for i in range(4):
            ax.bar(i - wd / 2, a[key][i], width=wd - 0.03, color=COLORS["house"])
            ax.bar(i + wd / 2, b[key][i], width=wd - 0.03, color=COLORS["surface"], edgecolor=COLORS["house"], hatch="////", linewidth=1.1)
            for x, v in ((i - wd / 2, a[key][i]), (i + wd / 2, b[key][i])):
                ax.text(x, v + 0.015 * top, fmt.format(v), ha="center", va="bottom", fontsize=7.5)
        ax.bar(4, a[key][4], width=0.55, color=COLORS["reit"]); ax.text(4, a[key][4] + 0.015 * top, fmt.format(a[key][4]), ha="center", va="bottom", fontsize=7.5)
        ax.set_xticks(range(5)); ax.set_xticklabels(names, fontsize=8); ax.set_title(ttl, fontsize=9.5); ax.grid(axis="x", visible=False)
        ax.set_ylim(0, top * 1.12)
    from matplotlib.patches import Patch
    axes[1].legend(handles=[Patch(facecolor=COLORS["house"], label="Teranet as reported"),
                            Patch(facecolor=COLORS["surface"], edgecolor=COLORS["house"], hatch="////", label="Teranet unsmoothed")],
                   loc="upper right", fontsize=8)
    fig.suptitle("Leverage multiplies volatility and the unsmoothed Sharpe ratio is lower (price-only, mortgage interest paid)", x=0.01, ha="left", fontsize=9.5, fontweight="bold")
    finish_fig(fig, "fig_leverage.png")





if __name__ == "__main__":
    main()
