"""Download the publicly available series (Bank of Canada, Statistics Canada, Yahoo Finance, FRED).

Each file is written to data/raw/ and re-used if it already exists, so the analysis runs offline once
data/raw is populated.  Run `python fetch_public.py --refresh` to re-download everything.
A record of every source (URL, table title, retrieval time) is written to data/raw/SOURCES.json.
"""
import argparse, io, json, zipfile, datetime as dt
import pandas as pd
import requests
from common import RAW

SOURCES = RAW / "SOURCES.json"

BOC_SERIES = {  # Bank of Canada Valet API series -> short name
    "BD.CDN.10YR.DQ.YLD": "gb10y",       # GoC benchmark bond yield, 10-year
    "BD.CDN.LONG.DQ.YLD": "gblong",      # GoC benchmark bond yield, long-term (10+ years)
    "BD.CDN.5YR.DQ.YLD": "gb5y",         # GoC benchmark bond yield, 5-year
    "BD.CDN.RRB.DQ.YLD": "rrb_real",     # Real Return Bond yield, long-term (real yield)
    "TB.CDN.90D.MID": "tbill3m",         # 3-month treasury bill yield
    "V80691335": "mortgage5y",           # Chartered-bank conventional (posted) mortgage rate, 5-year
}

# Statistics Canada full-table CSV downloads: table id -> label
STATCAN_TABLES = {
    "18100004": "CPI, monthly, not seasonally adjusted (2002=100)",
    "18100006": "CPI, monthly, seasonally adjusted (2002=100)",
    "18100256": "CPI-trim and CPI-median, Bank of Canada core inflation measures",
    "14100223": "Employment and average weekly earnings incl. overtime, by province, monthly, seasonally adjusted",
}
YAHOO = ["XIC.TO", "XRE.TO", "XCS.TO"]   # iShares S&P/TSX Capped Composite, Capped REIT, SmallCap


def _get(url, tries=3):
    last = None
    for _ in range(tries):
        try:
            r = requests.get(url, timeout=180)
            r.raise_for_status()
            return r
        except Exception as e:  # noqa: BLE001
            last = e
    raise RuntimeError(f"download failed: {url}: {last}")


def _log(key, info):
    d = json.loads(SOURCES.read_text()) if SOURCES.exists() else {}
    d[key] = {**info, "retrieved_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M")}
    SOURCES.write_text(json.dumps(d, indent=2))


def fetch_boc(refresh):
    path = RAW / "boc_valet_daily.csv"
    if path.exists() and not refresh:
        return
    rows = []
    for sid, name in BOC_SERIES.items():
        j = _get(f"https://www.bankofcanada.ca/valet/observations/{sid}/json").json()
        for o in j["observations"]:
            v = o.get(sid, {}).get("v")
            rows.append((o["d"], name, sid, float(v) if v not in (None, "") else None))
        _log(f"boc:{sid}", {"url": f"https://www.bankofcanada.ca/valet/observations/{sid}/json", "name": name,
                            "label": j["seriesDetail"][sid]["label"]})
    pd.DataFrame(rows, columns=["date", "name", "series_id", "value"]).to_csv(path, index=False)


def _statcan_table(pid):
    r = _get(f"https://www150.statcan.gc.ca/n1/tbl/csv/{pid}-eng.zip")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    data = pd.read_csv(z.open(f"{pid}.csv"), low_memory=False)
    meta = z.read(f"{pid}_MetaData.csv").decode("utf-8-sig", "ignore").splitlines()[1]
    return data, meta.split('","')[0].strip('"')


def fetch_statcan(refresh):
    path = RAW / "statcan_monthly.csv"
    if path.exists() and not refresh:
        return
    out = []
    for pid, label in STATCAN_TABLES.items():
        d, title = _statcan_table(pid)
        d = d[d.GEO.isin(["Canada", "Alberta", "Ontario", "British Columbia"])]
        if pid in ("18100004", "18100006"):
            d = d[(d.GEO == "Canada") & d["Products and product groups"].isin(
                ["All-items", "All-items excluding food and energy"])]
            sa = "sa" if pid == "18100006" else "nsa"
            d = d.assign(series=d["Products and product groups"].map(
                {"All-items": f"cpi_all_{sa}", "All-items excluding food and energy": f"cpi_xfe_{sa}"}))
        elif pid == "18100256":
            m = d["Alternative measures"]
            d = d[m.str.contains(r"CPI-(?:trim|median) \(index, 198901=100\)")]
            d = d.assign(series=d["Alternative measures"].str.extract(r"(CPI-trim|CPI-median)")[0]
                         .str.lower().str.replace("-", "_") + "_idx")
        else:  # earnings
            d = d[d["Estimate"].str.startswith("Average weekly earnings") &
                  d["North American Industry Classification System (NAICS)"].str.startswith(
                      "Industrial aggregate excluding unclassified")]
            d = d.assign(series="awe_" + d.GEO.str.lower().str.replace(" ", "_"))
        d = d[["REF_DATE", "series", "VALUE"]].rename(columns={"REF_DATE": "ref_date", "VALUE": "value"})
        d["table"] = pid
        out.append(d)
        _log(f"statcan:{pid}", {"url": f"https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid={pid}01",
                                 "title": title, "note": label})
    pd.concat(out).to_csv(path, index=False)


def fetch_yahoo(refresh):
    path = RAW / "yahoo_etf_daily.csv"
    if path.exists() and not refresh:
        return
    import yfinance as yf
    rows = []
    for t in YAHOO:
        h = yf.Ticker(t).history(period="max", auto_adjust=False, actions=True)
        h.index = pd.DatetimeIndex(h.index).tz_localize(None).normalize()
        h = h.reset_index().rename(columns={"index": "Date"})
        h = h.rename(columns={h.columns[0]: "date"})
        rows.append(h.assign(ticker=t)[["ticker", "date", "Close", "Adj Close", "Dividends"]])
        _log(f"yahoo:{t}", {"url": f"https://finance.yahoo.com/quote/{t}/history",
                             "note": "Close = split-adjusted price; Dividends = cash distributions on the ex-date. TOTAL return is built as (close + dividends) / prior close; Yahoo Adj Close is kept in the file but NOT used (it omits the 29-Dec-2003 and 29-Dec-2004 distributions)"})
    pd.concat(rows).rename(columns={"Close": "close", "Adj Close": "adj_close", "Dividends": "dividends"}) \
        .to_csv(path, index=False)


def fetch_fred(refresh):
    path = RAW / "fred_wti_daily.csv"
    if path.exists() and not refresh:
        return
    r = _get("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DCOILWTICO")
    pd.read_csv(io.StringIO(r.text)).rename(columns={"observation_date": "date", "DCOILWTICO": "wti_usd"}) \
        .to_csv(path, index=False)
    _log("fred:DCOILWTICO", {"url": "https://fred.stlouisfed.org/series/DCOILWTICO",
                             "note": "WTI spot price, US$/barrel, daily"})


def fetch_all(refresh=False):
    for f in (fetch_boc, fetch_statcan, fetch_yahoo, fetch_fred):
        f(refresh)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    fetch_all(ap.parse_args().refresh)
    print("public data present:", *sorted(p.name for p in RAW.iterdir()), sep="\n  ")
