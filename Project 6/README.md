# Project 6: The Canadian Real Estate Market

**Question:** Is Canadian housing the inflation hedge households think it is, or is it really a leveraged bet on equities and interest rates?

## Run the analysis

**Language and packages.** Python 3.13.9 (Anaconda) on macOS. The submitted notebook was last run end to end, offline, from a clean copy of this folder with: numpy 2.3.5, pandas 2.3.3, scipy 1.16.3, statsmodels 0.14.5, matplotlib 3.10.6, ipykernel 6.31.0, nbconvert 7.16.6 (pinned in `requirements.txt`). `prepare_data.py` additionally needs requests 2.32.5 and openpyxl 3.1.5.

**What to run, in order.** Only step 1 is needed to reproduce every table and figure.

1. `Project6_Canadian_Real_Estate.ipynb`: the analysis. Reads only `data/raw/`, writes every table and figure to `output/`.
2. *(Optional, not needed to reproduce the results)* `prepare_data.py`: re-downloads the public source extracts into `data/raw/` (internet needed). Values may differ slightly if a source has since revised its data.

```bash
jupyter nbconvert --to notebook --execute --inplace Project6_Canadian_Real_Estate.ipynb
```

Or open `Project6_Canadian_Real_Estate.ipynb` and **Restart Kernel and Run All** from this folder. The notebook reads only `data/raw/` (relative paths), needs no internet or WRDS login, and writes tables and figures to `output/`. `prepare_data.py` is optional: it re-downloads the source extracts.

## Data

`prepare_data.py` downloads every series (internet needed, run once) and writes untouched, trimmed extracts to `data/raw/`. The analysis reads only `data/raw/`, which is included in full. Three inputs are not produced by `prepare_data.py`: the Teranet index and the XRE fund file are manual downloads (the original files are not included in this submission; their contents are in `data/raw/teranet_hpi.csv` and `data/raw/ishares_xre_*.csv`), and the Compustat REIT file is a WRDS extract.

| File in `data/raw/` | Source | Content | Used for |
|---|---|---|---|
| `teranet_hpi.csv` | Teranet–National Bank HPI (manual download, housepriceindex.ca) | Repeat-sales index, 11-city composite (1999–) and 11 cities (1990/1998–), raw, SA, smoothed, sales-pair counts | Appraisal/repeat-sales index (req 5–7, 9–11) |
| `crea_mls_hpi.csv` | CREA MLS® HPI (crea.ca HPI tool zip) | Benchmark-home index 2005–, SA and NSA, Canada + Toronto, Vancouver, Calgary, Montreal | Alternative index (req 11) |
| `ishares_xre_*.csv` | iShares S&P/TSX Capped REIT ETF (XRE), manual download | Monthly total NAV return (incl. distributions) 2002–, daily NAV, distributions | Market-based real estate (req 6–7, 10) |
| `ishares_xic_*.csv` | iShares Core S&P/TSX Capped Composite ETF (XIC) | Monthly total NAV return 2001–, daily NAV, distributions | Canadian equity factor (req 6–7, 9) |
| `ishares_xrb_*.csv` | iShares Canadian Real Return Bond Index ETF (XRB) | Monthly total NAV return 2006–, daily NAV, distributions | Real Return Bond returns vs inflation (req 5) |
| `statcan_cpi_nsa_18100004.csv` | Statistics Canada 18-10-0004-01 | CPI all-items, shelter, rent, owned accommodation, NSA, Canada + AB/ON/BC/QC, 1980– | Inflation (headline), imputed-rent discussion |
| `statcan_cpi_sa_18100006.csv` | Statistics Canada 18-10-0006-01 | CPI SA 1992– | Matching SA house price indices |
| `statcan_core_cpi_18100256.csv` | Statistics Canada 18-10-0256-01 | CPI-trim, CPI-median, CPI-common, CPIX | Core vs headline sensitivity (req 11) |
| `statcan_rates_10100122.csv` | Statistics Canada 10-10-0122-01 (Bank of Canada) | 3-month T-bill, GoC 10-year and long benchmark yields, monthly | Cash, risk-free rate, rate factor (req 5, 7) |
| `boc_yields_daily.csv` | Bank of Canada Valet | Daily GoC 10-year, long nominal and long Real Return Bond yields, 2001– | RRBs and break-even inflation (req 5) |
| `statcan_mortgage_5y_34100145.csv` | Statistics Canada 34-10-0145-01 (CMHC) | 5-year conventional mortgage rate, monthly 1951– | Leverage (req 10) |
| `statcan_awe_14100223.csv` | Statistics Canada 14-10-0223-01 | Average weekly earnings (SA), Canada + AB/ON/BC/QC, 2001– | Human capital (req 9) |
| `statcan_sfs_11100016.csv` | Statistics Canada 11-10-0016-01, Survey of Financial Security | Principal residence, mortgage, net worth by age group, 1999–2023 | Life cycle (req 8) |
| `statcan_cmhc_rents_34100133.csv` | Statistics Canada 34-10-0133-01 (CMHC Rental Market Survey) | Average rents by unit size, Toronto, Vancouver, Calgary, Montreal, annual (October) 1987–2025; no national figure is published | Rental yield / imputed rent added to price-only indices (req 3) |
| `compustat_secd_reit_cad.csv.gz` | WRDS, Compustat Daily Updates > Security Daily: library `compd`, file `secd` (product `comp_na_daily_all`), selected by SIC 6798, 1999-01-01 to 2026-12-01, no exchange or currency filter, downloaded 2026-12-03 (source data run through 2026-12-02); trimmed to the 287,912 rows quoted in Canadian dollars. **Manual WRDS extract: `prepare_data.py` does not produce it.** | Daily price, adjustment factor, total-return factor, shares; includes REITs that were later delisted | REIT index from individual stocks and survivorship (Section 10.1) |
| `aqr_factors_canada.csv` | AQR "Betting Against Beta: Equity Factors, Monthly" (Canada column) | Canadian MKT, SMB, HML (FF and Devil), UMD, 1990–Sep 2026, **in USD** (long-short SMB/HML are close to currency-neutral; MKT is not, so use XIC for the market) | Size and value factors (req 7) |
| `boc_bcpi_monthly.csv` | Bank of Canada commodity price index | Total, energy, metals | Optional commodities; oil and Calgary (req 5, 9) |

Mortgage rules come from slide 42 and CMHC / Finance Canada (in force since 15 December 2024): minimum down payment 5% of the first $500,000 and 10% of the rest up to $1.5 million; 30-year amortization for first-time buyers and new builds; CMHC premium **added to the loan** of 4.00% / 3.10% / 2.80% at loan-to-value 90.01-95% / 85.01-90% / 80.01-85%, plus a 0.20% surcharge when the amortization exceeds 25 years (3.30% at 10% down for a 30-year buyer). The stress test (qualify at the higher of 5.25% or the contract rate + 2 points) is the deck's figure on slide 42 and was **not independently verified**; it is displayed but used in no calculation. No download is needed.

To refresh the data: `python prepare_data.py` (Python 3, `pandas`, `requests`, `openpyxl`).
