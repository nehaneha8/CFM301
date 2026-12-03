"""Step 0 (one-time, needs the original downloads in data_raw/; NOT needed to reproduce results).

Copies the small hand-downloaded files into data/raw/ under descriptive names and trims the
large WRDS security file to the Canadian-dollar rows only.  data/raw/ is what is submitted.

    data_raw/d0t5tq7yyi1nq67r.csv  -> data/raw/compustat_index_daily.csv     (WRDS: Compustat Capital IQ index prices)
    data_raw/House_Price_Index.csv -> data/raw/teranet_nbc_hpi.csv           (Teranet-National Bank HPI)
    data_raw/MLS_HPI-Nov-2026/*.xlsx -> data/raw/crea_mls_hpi.csv            (CREA MLS HPI, selected regions)
    data_raw/statscan2.csv         -> data/raw/sfs_11100016_by_age.csv       (StatCan table 11-10-0016-01)
    data_raw/reit_stocks.csv       -> data/raw/compustat_secd_reit_cad.csv.gz (WRDS: Compustat security daily, SIC 6798, CAD rows)
"""
import shutil
import pandas as pd
from common import ROOT, RAW

SRC = ROOT / "data_raw"
CREA_REGIONS = ["AGGREGATE", "CALGARY", "GREATER_TORONTO", "GREATER_VANCOUVER", "MONTREAL_CMA", "OTTAWA"]
CREA_FILES = {  # file -> (frequency, seasonal adjustment)
    "Seasonally Adjusted (M).xlsx": ("M", "SA"),
    "Not Seasonally Adjusted (M).xlsx": ("M", "NSA"),
    "Not Seasonally Adjusted (Q).xlsx": ("Q", "NSA"),
    "Not Seasonally Adjusted (A).xlsx": ("A", "NSA"),
}


def main():
    if not SRC.exists():
        raise SystemExit("data_raw/ not found. This step is only needed to rebuild data/raw from the original "
                         "downloads; the submission already contains data/raw/.")
    shutil.copy(SRC / "d0t5tq7yyi1nq67r.csv", RAW / "compustat_index_daily.csv")
    shutil.copy(SRC / "House_Price_Index.csv", RAW / "teranet_nbc_hpi.csv")
    shutil.copy(SRC / "statscan2.csv", RAW / "sfs_11100016_by_age.csv")

    rows = []
    for fname, (freq, sa) in CREA_FILES.items():
        xl = pd.ExcelFile(SRC / "MLS_HPI-Nov-2026" / fname)
        for region in CREA_REGIONS:
            d = xl.parse(region)
            suffix = "_SA" if sa == "SA" else ""
            d = d[["Date", f"Composite_HPI{suffix}", f"Composite_Benchmark{suffix}"]]
            d.columns = ["period", "hpi", "benchmark_price"]
            d["period"] = d["period"].astype(str).str.slice(0, 10) if freq == "M" else d["period"].astype(str)
            d.insert(0, "region", region); d.insert(0, "sa", sa); d.insert(0, "freq", freq)
            rows.append(d)
    pd.concat(rows).to_csv(RAW / "crea_mls_hpi.csv", index=False)

    cols = ["sic", "datadate", "conm", "tic", "exchg", "ajexdi", "cshoc", "curcdd", "iid", "prccd", "trfd", "gvkey"]
    d = pd.read_csv(SRC / "reit_stocks.csv", dtype={"gvkey": str, "iid": str, "sic": str}, usecols=cols)
    n_all = len(d)
    d = d[d.curcdd == "CAD"].sort_values(["gvkey", "iid", "datadate"])
    d.to_csv(RAW / "compustat_secd_reit_cad.csv.gz", index=False)
    print(f"Compustat security file: {n_all:,} rows -> {len(d):,} CAD rows kept")
    print("wrote", *sorted(p.name for p in RAW.iterdir()), sep="\n  ")


if __name__ == "__main__":
    main()
