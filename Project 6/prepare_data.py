"""Download and trim every source series used in Project 6.

Run once from the `Project 6` folder (needs internet):

    python prepare_data.py

The analysis notebook reads only the CSV files this script writes to `data/raw/`
and never goes online. Values are saved exactly as published (no cleaning,
no transformations); all cleaning happens in the notebook.

Sources follow the Ch. 5 & 11 slides (slides 9, 18, 22, 40-42, 54, 56, 58):
Statistics Canada, Bank of Canada, Teranet-National Bank, CREA and an
S&P/TSX Capped REIT index fund (iShares XRE) plus the S&P/TSX Composite (iShares XIC).

Not produced by this script: data/raw/compustat_secd_reit_cad.csv.gz, a manual WRDS extract (Compustat Daily
Updates > Security Daily, library compd, file secd, SIC 6798, 1999-01-01 to 2026-12-01, trimmed to rows quoted
in Canadian dollars); it is used only in Section 10.1 of the notebook (REIT index from individual stocks, survivorship).

Two inputs are manual downloads that must sit in `data/manual/` first:
  * House_Price_Index.csv  - Teranet-National Bank HPI (housepriceindex.ca)
  * iShares-SPTSX-Capped-REIT-Index-ETF_fund.xls - XRE "Download > Fund data" (blackrock.com/ca)
"""
from __future__ import annotations

import html
import io
import re
import shutil
import time
import zipfile
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent
MANUAL = ROOT / 'data' / 'manual'
RAW = ROOT / 'data' / 'raw'
HEADERS = {'User-Agent': 'Mozilla/5.0 (CFM301 coursework; public data)'}

STATCAN_ZIP = 'https://www150.statcan.gc.ca/n1/tbl/csv/{pid}-eng.zip'
VALET = 'https://www.bankofcanada.ca/valet/observations/{series}/csv'
ISHARES_XIC = ('https://www.blackrock.com/ca/investors/en/products/239837/'
               'ishares-sptsx-capped-composite-index-etf/1515395013957.ajax'
               '?fileType=xls&fileName=iShares-Core-SPTSX-Capped-Composite-Index-ETF_fund&dataType=fund')
ISHARES_XRB = ('https://www.blackrock.com/ca/investors/en/products/239490/'
               'ishares-canadian-real-return-bond-index-etf/1515395013957.ajax'
               '?fileType=xls&fileName=iShares-Canadian-Real-Return-Bond-Index-ETF_fund&dataType=fund')
AQR_FACTORS = ('https://www.aqr.com/-/media/AQR/Documents/Insights/Data-Sets/'
               'Betting-Against-Beta-Equity-Factors-Monthly.xlsx')
CREA_PAGE ='https://www.crea.ca/housing-market-stats/mls-home-price-index/hpi-tool/'

KEEP_COLS = ['REF_DATE', 'GEO', 'VECTOR', 'VALUE', 'STATUS', 'SYMBOL', 'UOM', 'SCALAR_FACTOR']
PROVINCES = ['Canada', 'Alberta', 'Ontario', 'British Columbia', 'Quebec']


def fetch(url: str, headers: dict | None = None) -> bytes:
    for attempt in range(3):
        r = requests.get(url, headers=HEADERS if headers is None else headers, timeout=120)
        if r.ok:
            time.sleep(0.3)
            return r.content
        time.sleep(2 * (attempt + 1))
    r.raise_for_status()


def statcan(pid: str) -> pd.DataFrame:
    """Full Statistics Canada table as published (long format)."""
    z = zipfile.ZipFile(io.BytesIO(fetch(STATCAN_ZIP.format(pid=pid))))
    name = next(n for n in z.namelist() if 'metadata' not in n.lower())
    return pd.read_csv(z.open(name), low_memory=False)


def save(df: pd.DataFrame, name: str, note: str) -> None:
    df.to_csv(RAW / name, index=False)
    print(f'  {name:<34} {len(df):>7,} rows   {note}')


# ---------------------------------------------------------------- Statistics Canada
def get_statcan() -> None:
    # CPI, not seasonally adjusted (headline + shelter/rent: the "dividend" price indices omit, slide 41)
    cpi = statcan('18100004')
    items = ['All-items', 'Shelter', 'Rent', 'Owned accommodation']
    cpi = cpi[cpi.GEO.isin(PROVINCES) & cpi['Products and product groups'].isin(items)
              & (cpi.REF_DATE >= '1980-01')]
    save(cpi[KEEP_COLS[:2] + ['Products and product groups'] + KEEP_COLS[2:]],
         'statcan_cpi_nsa_18100004.csv', 'CPI NSA 1980-, Canada + 4 provinces')

    # CPI, seasonally adjusted (to match SA house price indices)
    sa = statcan('18100006')
    sa = sa[sa['Products and product groups'].isin(
        ['All-items', 'Shelter', 'All-items excluding food and energy'])]
    save(sa[KEEP_COLS[:2] + ['Products and product groups'] + KEEP_COLS[2:]],
         'statcan_cpi_sa_18100006.csv', 'CPI SA 1992-')

    # Bank of Canada core inflation (sensitivity: headline vs core)
    core = statcan('18100256')
    core = core[core['Alternative measures'].str.contains('CPI-trim|CPI-median|CPI-common|excluding eight')]
    save(core[KEEP_COLS[:2] + ['Alternative measures'] + KEEP_COLS[2:]],
         'statcan_core_cpi_18100256.csv', 'CPI-trim/median/common, CPIX')

    # Money-market and bond yields, monthly (last Wednesday), Bank of Canada via StatCan
    rates = statcan('10100122')
    keep = ['Treasury bill auction - average yields: 3 month',
            'Treasury bills: 3 month',
            'Selected Government of Canada benchmark bond yields: 10 years',
            'Selected Government of Canada benchmark bond yields: long term',
            'Government of Canada marketable bonds, average yield: over 10 years',
            'Average residential mortgage lending rate: 5 year']
    rates = rates[rates.Rates.isin(keep)]
    save(rates[KEEP_COLS[:2] + ['Rates'] + KEEP_COLS[2:]],
         'statcan_rates_10100122.csv', 'T-bill, GoC 10y/long, mortgage 1934-')

    # CMHC conventional 5-year mortgage lending rate, monthly (leverage, slide 42)
    mort = statcan('34100145')
    save(mort[KEEP_COLS], 'statcan_mortgage_5y_34100145.csv', '5-year conventional mortgage 1951-')

    # Average weekly earnings, SA (human capital, slides 45-54)
    awe = statcan('14100223')
    naics = 'North American Industry Classification System (NAICS)'
    awe = awe[awe.GEO.isin(PROVINCES)
              & (awe.Estimate == 'Average weekly earnings including overtime for all employees')
              & (awe[naics] == 'Industrial aggregate excluding unclassified businesses [11-91N]')]
    save(awe[KEEP_COLS[:2] + ['Estimate', naics] + KEEP_COLS[2:]],
         'statcan_awe_14100223.csv', 'Avg weekly earnings SA 2001-')

    # Survey of Financial Security: housing wealth by age (life cycle, slides 56-58)
    sfs = statcan('11100016')
    assets = ['Principal residence', 'Mortgage on principal residence', 'Real estate',
              'Total assets', 'Total debt', 'Net worth (total assets less total debt)',
              'Private pension assets', 'Stocks', 'Mutual funds, investment funds and income trusts',
              'Financial assets, non pension']
    sfs = sfs[sfs.GEO.isin(PROVINCES)
              & (sfs['Economic family type'] == 'Economic families and persons not in an economic family')
              & sfs['Assets and debts'].isin(assets)
              & sfs.Statistics.isin(['Median value for those holding asset or debt',
                                     'Average value for those holding asset or debt',
                                     'Percentage holding asset or debt', 'Total values'])
              & (sfs['Confidence intervals'] == 'Estimate')]
    cols = ['REF_DATE', 'GEO', 'Assets and debts', 'Age group', 'Statistics',
            'VECTOR', 'VALUE', 'STATUS', 'UOM', 'SCALAR_FACTOR']
    save(sfs[cols], 'statcan_sfs_11100016.csv', 'SFS 1999-2023 by age group')

    # CMHC average rents, October survey (imputed rent / rental yield, slide 41).
    # No national aggregate is published; keep the four CMAs that match the CREA regions.
    rent = statcan('34100133')
    cmas = ['Toronto, Ontario', 'Vancouver, British Columbia', 'Calgary, Alberta', 'Montréal, Quebec']
    rent = rent[rent.GEO.isin(cmas)
                & (rent['Type of structure'] == 'Row and apartment structures of three units and over')]
    save(rent[KEEP_COLS[:2] + ['Type of structure', 'Type of unit'] + KEEP_COLS[2:]],
         'statcan_cmhc_rents_34100133.csv', 'CMHC average rents, 4 CMAs')


# ---------------------------------------------------------------- AQR country factors
def get_aqr() -> None:
    """Canadian market, size (SMB) and value (HML) factors, monthly, in USD (AQR)."""
    xl = pd.ExcelFile(io.BytesIO(fetch(AQR_FACTORS)))
    frames = []
    for sheet in ['MKT', 'SMB', 'HML FF', 'HML Devil', 'UMD']:
        d = xl.parse(sheet, header=None)
        hdr = d.index[d.iloc[:, 0].astype(str).str.upper().eq('DATE')][0]
        d = xl.parse(sheet, header=hdr)[['DATE', 'CAN']].dropna(subset=['DATE'])
        frames.append(d.rename(columns={'CAN': sheet.replace(' ', '_')}).set_index('DATE'))
    out = pd.concat(frames, axis=1).reset_index()
    out['DATE'] = pd.to_datetime(out.DATE, format='%m/%d/%Y').dt.strftime('%Y-%m-%d')
    save(out[out.DATE >= '1990-01-01'], 'aqr_factors_canada.csv', 'AQR CAN MKT/SMB/HML/UMD (USD)')


# ---------------------------------------------------------------- Bank of Canada Valet
def valet(series: list[str]) -> pd.DataFrame:
    # the Valet API refuses browser-like user agents (403), so use the library default
    text = fetch(VALET.format(series=','.join(series)), headers={}).decode('utf-8-sig')
    start = text.index('"OBSERVATIONS"')
    return pd.read_csv(io.StringIO(text[start:].split('\n', 1)[1]))


def get_boc() -> None:
    # Daily benchmark yields: nominal 10y, long nominal, long Real Return Bond (slides 18-22)
    y = valet(['BD.CDN.10YR.DQ.YLD', 'BD.CDN.LONG.DQ.YLD', 'BD.CDN.RRB.DQ.YLD'])
    save(y, 'boc_yields_daily.csv', 'GoC 10y, long, RRB yields 2001-')
    # Monthly commodity price index incl. energy and metals (optional; Calgary/oil, slide 54)
    c = valet(['M.BCPI', 'M.ENER', 'M.MTLS', 'M.BCNE'])
    save(c, 'boc_bcpi_monthly.csv', 'BCPI total/energy/metals')


# ---------------------------------------------------------------- iShares XML spreadsheets
def ishares_sheets(raw: bytes) -> dict[str, pd.DataFrame]:
    text = raw.decode('utf-8-sig').lstrip('﻿')
    out = {}
    for name, body in re.findall(r'<ss:Worksheet ss:Name="([^"]*)">(.*?)</ss:Worksheet>', text, re.S):
        rows = [[html.unescape(c) for c in re.findall(r'<ss:Data[^>]*>(.*?)</ss:Data>', r, re.S)]
                for r in re.findall(r'<ss:Row>(.*?)</ss:Row>', body, re.S)]
        if name in ('Historical', 'Performance', 'Distributions'):
            out[name] = pd.DataFrame(rows[1:], columns=rows[0])
    return out


def get_ishares() -> None:
    xre = MANUAL / 'iShares-SPTSX-Capped-REIT-Index-ETF_fund.xls'
    sources = {'XIC': fetch(ISHARES_XIC), 'XRB': fetch(ISHARES_XRB)}
    if xre.is_file():                       # manual download, not included in the submission
        sources = {'XRE': xre.read_bytes(), **sources}
    else:
        print(f'  skipped XRE: manual file {xre.relative_to(ROOT)} not present; keeping data/raw/ishares_xre_*.csv')
    for tkr, raw in sources.items():
        for sheet, df in ishares_sheets(raw).items():
            save(df, f'ishares_{tkr.lower()}_{sheet.lower()}.csv', f'{tkr} {sheet}')


# ---------------------------------------------------------------- CREA MLS HPI
def get_crea() -> None:
    page = fetch(CREA_PAGE).decode('utf-8', 'ignore')
    url = re.search(r'https://www\.crea\.ca/files/mls-hpi-data/[^"\' ]+\.zip', page).group(0)
    z = zipfile.ZipFile(io.BytesIO(fetch(url)))
    regions = ['AGGREGATE', 'GREATER_TORONTO', 'GREATER_VANCOUVER', 'CALGARY', 'MONTREAL_CMA']
    frames = []
    for book, sa in [('Seasonally Adjusted (M).xlsx', True), ('Not Seasonally Adjusted (M).xlsx', False)]:
        xl = pd.ExcelFile(io.BytesIO(z.read(book)))
        for reg in regions:
            df = xl.parse(reg)
            df.columns = [c.replace('_SA', '') for c in df.columns]
            df = df[['Date', 'Composite_HPI', 'Single_Family_HPI', 'Apartment_HPI',
                     'Composite_Benchmark', 'Single_Family_Benchmark', 'Apartment_Benchmark']]
            frames.append(df.assign(region=reg, seasonally_adjusted=sa))
    save(pd.concat(frames), 'crea_mls_hpi.csv', f'CREA {url.rsplit("/", 1)[1]}')


# ---------------------------------------------------------------- Teranet (manual)
def get_teranet() -> None:
    src = MANUAL / 'House_Price_Index.csv'
    if not src.is_file():                   # manual download, not included in the submission
        print(f'  skipped: manual file {src.relative_to(ROOT)} not present; keeping data/raw/teranet_hpi.csv')
        return
    shutil.copy(src, RAW / 'teranet_hpi.csv')
    print('  teranet_hpi.csv                    copied as published')


if __name__ == '__main__':
    RAW.mkdir(parents=True, exist_ok=True)
    for step in (get_teranet, get_ishares, get_crea, get_statcan, get_boc, get_aqr):
        print(step.__name__)
        step()
    print('Done. Files written to', RAW.relative_to(ROOT))
