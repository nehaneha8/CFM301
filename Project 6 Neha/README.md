# Project 6: Is Canadian housing an inflation hedge, or a leveraged bet on equities and interest rates?

**Question.** Is Canadian housing the inflation hedge households think it is, or is it really a leveraged bet on equities and interest rates?
**Audience.** Young / first-time Canadian buyers and the financial planners who advise them.

Sub-questions (each maps to assignment requirements 5-12):
1. Does housing *beat* inflation and *hedge* it, compared with T-bills and Real Return Bonds? Break-even vs realised inflation. (Req. 5, `02_hedge.py`)
2. How much of the repeat-sales Sharpe ratio is a smoothing artefact? (Req. 6, `03_smoothing.py`)
3. After unsmoothing, how much is TSX beta and 10-year-yield beta, and is there alpha? (Req. 7, `04_factors.py`)
4. Do older households run down housing equity (life-cycle model) or not (Poterba-Venti-Wise)? Retirement income from downsizing / a reverse mortgage. (Req. 8, `05_lifecycle_leverage.py`)
5. Is a house a stock or a bond for a young household (human capital)? (Req. 9, `05_lifecycle_leverage.py`)
6. How much does mortgage leverage (5-20% down) inflate risk compared with a REIT ETF? (Req. 10, `05_lifecycle_leverage.py`)
7. Which conclusions survive alternative samples, indices, frequencies, inflation measures, rho and loan-to-value? (Req. 11, `06_sensitivity.py`)

## How to run (offline, no WRDS login, about 15 seconds)

Tested with **Python 3.13.0** on macOS. Package versions are in `requirements.txt`.

**The notebook `Project6_Canadian_Real_Estate.ipynb` is the main deliverable**: all code, results and interpretation in one file, with figures inline. The scripts `01_…` to `06_…` contain the same code and give identical tables (`python run_all.py`).

```bash
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt
python -m ipykernel install --sys-prefix --name python3 --display-name "Python 3"
# Execute the notebook (run from this folder). JUPYTER_PATH makes Jupyter use THIS environment's kernel;
# without it, a machine that also has Anaconda can silently start a different Python for the "python3" kernel.
JUPYTER_PATH="$(python -c 'import sys; print(sys.prefix)')/share/jupyter" \
  python -m jupyter nbconvert --to notebook --execute --inplace Project6_Canadian_Real_Estate.ipynb
# or, without Jupyter:
python run_all.py
```

In Jupyter, choose this environment's kernel and *Restart & Run All*. The first code cell prints the Python and package versions actually used.

| Order | Script | What it does | Main outputs (`output/`) |
|---|---|---|---|
| 1 | `01_download_clean.py` | Cleans every source in `data/raw/`, aligns to month-ends, builds the REIT index from stocks, writes `data/clean/` | `cleaning_log.csv` (observations touched by each step) |
| 2 | `02_hedge.py` | Hedge vs inflation-beating; T-bill, RRB, break-even | `tbl_hedge_*.csv`, `tbl_breakeven.csv`, `fig_hedge_*.png` |
| 3 | `03_smoothing.py` | Volatility, AR(1), unsmoothing, Sharpe and correlation with equities | `tbl_smoothing*.csv`, `tbl_slide33_check.csv`, `fig_smoothing_*.png` |
| 4 | `04_factors.py` | REIT / unsmoothed / reported regressions on TSX and change in the 10-year yield | `tbl_factors*.csv`, `fig_factors_beta.png` |
| 5 | `05_lifecycle_leverage.py` | SFS life cycle, retirement income, human capital, worked example, leverage | `tbl_lifecycle_sfs.csv`, `tbl_retirement_income.csv`, `tbl_humancapital_*.csv`, `tbl_slide42_example.csv`, `tbl_slide47_example.csv`, `tbl_leverage*.csv`, `fig_lifecycle_housing.png`, `fig_leverage.png` |
| 6 | `06_sensitivity.py` | Every analysis re-run under alternative assumptions | `tbl_sensitivity*.csv`, `fig_sensitivity_rho.png` |

Shared code: `common.py` (paths, statistics, cleaning log, figure style), `returns.py` (return construction), `fetch_public.py` (public downloads, skipped when `data/raw/` is populated). The notebook contains this code inline; it does not import the scripts.
Every table and figure in the report is written to `output/` by this code. All assumptions that are not data are in the `PARAMS` dictionary (Section 8 of the notebook / top of `05_lifecycle_leverage.py`), saved to `output/params_lifecycle_leverage.json`.

### Optional steps (not needed to reproduce the results)
* `python fetch_public.py --refresh` re-downloads the Bank of Canada, Statistics Canada, Yahoo and FRED series (needs internet and `yfinance`).
* `python 00_prepare_raw.py` rebuilds `data/raw/` from the original hand downloads in `data_raw/` (WRDS extracts, Teranet, CREA, SFS; needs `openpyxl`). The raw WRDS security file (318 MB, 3.1M rows) is not submitted; `data/raw/` holds only the 287,912 Canadian-dollar rows actually used.

## Data
See `data/README_data.md` for source, URL/table, retrieval date, frequency and seasonal adjustment of every file, and for how each return series is built.

## Assumptions and limitations a reader should know

* **House-price indices are price-only.** No rent, maintenance, property tax or financing cost. Housing returns and Sharpe ratios are therefore understated relative to a total return that includes rent; a net-rent case (2% a year) is shown separately in the leverage section. The ETF and REIT-stock series are total returns.
* **Equity and REIT legs use ETF total returns built from close + dividends (XIC.TO, XRE.TO)** (distributions reinvested on the ex-date; Yahoo's own adjusted close omits two year-end distributions, in Dec 2003 and Dec 2004, so it is not used), because the Compustat index file has no dividend data (all dividend fields blank). They are net of ETF fees (~0.06% and ~0.6%). They track the official price indices closely (monthly return correlation 0.995 and 0.997; the total-minus-price gap is about 2.5% and 5.2% a year).
* **Real Return Bonds: approximate return.** Only a yield series exists, so the return is built from yield changes and an assumed duration (25-year par bond; 15 and 35 tested in `tbl_sensitivity_rrb.csv`).
* **Seasonal adjustment.** The main analysis pairs seasonally adjusted HPIs with seasonally adjusted CPI. Market series (ETFs, yields) are not adjusted. NSA-with-NSA is a sensitivity case, and it produces a *spurious* positive house-inflation correlation from shared seasonality.
* **Teranet.** Both the raw (repeat-sales) and Teranet's smoothed (3-month-average) versions are in the file for the whole sample, so there is no splice in the data. The raw composite still has a first-order autocorrelation of about 0.5, so "unsmoothing" with an AR(1) rho removes true price momentum as well as appraisal smoothing: unsmoothed risk is an upper bound. A national composite also diversifies away the idiosyncratic risk of a single house, so index volatility understates the risk of owning one home.
* **Sample.** Main window November 2002 to October 2026 (288 monthly returns), set by the REIT ETF start and the end of the HPI and CPI data. CREA starts January 2005. Earnings end September 2026. The period contains the 2002-2021 boom with falling rates, then the 2022 rate hikes; results differ sharply between the two (see sub-period rows in the sensitivity table).
* **REIT index built from stocks.** Uses Compustat security-day data filtered to Canadian-dollar common/units (warrants, preferreds, debentures, non-REIT SIC 6798 firms and secondary share lines removed; prior price below C$1 excluded; monthly returns winsorised at 1%/99%). Includes delisted REITs; survivors-only versions are saved (`ew_surv`, `vw_surv`) to measure survivorship bias. `secstat` was not in the extract, so "survivor" means still trading at the end of November 2026. Tickers with a ".U" suffix are quoted in CAD per Compustat's currency field; not independently verified.
* **Survey of Financial Security.** Statistics Canada publishes only the five age groups in table 11-10-0016-01 (65+ is not split), five waves (2005-2023, all in 2023 constant dollars). Averages are over holders of the asset; household-level averages are derived with the holder counts. These are cross-sections of different households, not a panel: "retirees keep their housing equity" is a cross-sectional comparison of age groups, not a within-household observation.
* **Mortgage rules.** The insured-mortgage rules used are those in force since 15 December 2024, checked by the group against CMHC and Finance Canada: minimum down payment 5% of the first $500,000 and 10% of the part to $1.5 million (no mortgage insurance at $1.5 million or more); premium added to the loan of 4.00% / 3.10% / 2.80% at loan-to-value 90.01-95% / 85.01-90% / 80.01-85%; a 0.20% surcharge when the amortization exceeds 25 years (30 years is now allowed for first-time buyers and new builds, so the 90%-LTV premium is 3.30%). The stress-test rule on slide 42 (qualify at the higher of 5.25% or the contract rate + 2 percentage points) is the deck's figure and was **not independently verified**; it is displayed but not used in any return calculation. Mortgage interest uses the 5-year GoC yield plus 1.5 percentage points as a contract-rate proxy (the Bank of Canada posted rate is a sensitivity case). Interest-only loan, constant loan-to-value rebalanced monthly in the monthly illustration; the five-year cohort exercise capitalises the premium; no principal repayment, transaction costs or taxes.
* **Other assumptions, not data** (see `PARAMS`): reverse-mortgage and downsizing terms, the Canadian-data human-capital inputs (income, growth, stock-like beta), and net imputed rent of 2% a year. The deck's own examples (slides 33, 42, 47) use only the deck's numbers.
* **Course slides.** Slides 33 (appraisal smoothing, rho = 1/2), 42 (leveraged C$800,000 home) and 47 (human capital: three investors with C$2m of savings) are reproduced exactly from their contents as supplied by the group (notebook Sections 6.1, 10.1 and 9; tables `tbl_slide33_check.csv`, `tbl_slide42_example.csv`, `tbl_slide47_example.csv`). The remaining slides were not available, so those methods follow the assignment's description. The deck uses a risk aversion of 4, which the Canadian-data human-capital example also uses.
* **Statistical power.** Annual regressions have 23 observations; sub-period regressions as few as 36. Overlapping-window break-even comparisons are strongly autocorrelated, so their sample sizes overstate independent information.
