"""Shared paths, cleaning-log recorder and statistics helpers for Project 6.

All paths are relative to this file's folder, so the project runs from any location.
Conventions used everywhere:
  * monthly frequency, month-end dates (pandas Period 'M' internally, Timestamp month-end on disk)
  * simple (arithmetic) returns; excess returns are over the 3-month T-bill
  * annualisation: mean x 12, volatility x sqrt(12)
"""
from pathlib import Path
import numpy as np
import pandas as pd
import statsmodels.api as sm

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data" / "raw"
CLEAN = ROOT / "data" / "clean"
OUT = ROOT / "output"
for _p in (RAW, CLEAN, OUT):
    _p.mkdir(parents=True, exist_ok=True)

# ----------------------------------------------------------------------------- analysis window
SAMPLE_START = "2002-11"   # first month with a return for the REIT ETF / S&P/TSX Capped REIT index
SAMPLE_END = "2026-10"     # last month of Teranet, CREA and CPI
WINSOR = (0.01, 0.99)      # cut-offs for single-security monthly REIT returns


# ----------------------------------------------------------------------------- cleaning log
class CleaningLog:
    """Records, for every cleaning step, how many observations it touched."""

    def __init__(self):
        self.rows = []

    def add(self, dataset, step, n_before, n_affected, n_after=None, note=""):
        self.rows.append(dict(dataset=dataset, step=step, n_before=int(n_before), n_affected=int(n_affected),
                              n_after=int(n_after) if n_after is not None else int(n_before) - int(n_affected),
                              note=note))

    def frame(self):
        return pd.DataFrame(self.rows)

    def save(self, path):
        self.frame().to_csv(path, index=False)


def winsorize(s, lo=WINSOR[0], hi=WINSOR[1]):
    """Clip to the [lo, hi] quantiles; returns (clipped series, number of values changed, (low, high))."""
    a, b = s.quantile(lo), s.quantile(hi)
    out = s.clip(a, b)
    return out, int((out != s).sum()), (float(a), float(b))


# ----------------------------------------------------------------------------- return statistics
def ann_mean(r):
    return r.mean() * 12


def ann_vol(r):
    return r.std(ddof=1) * np.sqrt(12)


def sharpe(r, rf):
    """Annualised Sharpe ratio from monthly returns and monthly risk-free returns."""
    x = (r - rf).dropna()
    return x.mean() / x.std(ddof=1) * np.sqrt(12)


def ar1(r):
    """First-order autocorrelation of a (gap-free) monthly return series."""
    r = r.dropna()
    return float(r.autocorr(1))


def unsmooth(r, rho):
    """Reverse the appraisal rule r_rep(t) = (1-rho)*r_true(t) + rho*r_rep(t-1):
       r_true(t) = [r(t) - rho * r(t-1)] / (1 - rho)."""
    return (r - rho * r.shift(1)) / (1 - rho)


def compound(r, freq):
    """Compound monthly returns into calendar-quarter ('Q') or calendar-year ('A') returns.
    Only complete periods (3 or 12 monthly observations) are kept."""
    need = {"Q": 3, "A": 12}[freq]
    r = r.dropna()
    key = r.index.to_period({"Q": "Q", "A": "Y"}[freq])
    g = (1 + r).groupby(key)
    out = g.prod() - 1
    out = out[g.size() == need]
    out.index = out.index.to_timestamp(how="end").normalize()
    return out


def ols(y, X, hac_lags=3):
    """OLS of y on X (+constant). Returns the fitted model (classical SEs) and a Newey-West refit."""
    d = pd.concat([y.rename("y"), X], axis=1).dropna()
    Xc = sm.add_constant(d.drop(columns="y"))
    m = sm.OLS(d["y"], Xc).fit()
    mh = sm.OLS(d["y"], Xc).fit(cov_type="HAC", cov_kwds={"maxlags": hac_lags})
    return m, mh


def factor_table(label, y, X, hac_lags=3):
    """One row of regression output: alpha (annualised), betas, t-stats, R2, tracking error, information ratio."""
    m, mh = ols(y, X, hac_lags)
    resid_sd = m.resid.std(ddof=m.df_model + 1)
    te = resid_sd * np.sqrt(12)
    alpha_a = m.params["const"] * 12
    row = {"series": label, "n": int(m.nobs), "alpha_ann": alpha_a, "alpha_t": m.tvalues["const"],
           "alpha_t_NW": mh.tvalues["const"]}
    for c in X.columns:
        row[f"beta_{c}"] = m.params[c]
        row[f"t_{c}"] = m.tvalues[c]
        row[f"tNW_{c}"] = mh.tvalues[c]
    row.update(r2=m.rsquared, tracking_error=te, info_ratio=alpha_a / te)
    return row


def month_end_index(idx):
    return pd.DatetimeIndex(idx).to_period("M").to_timestamp("M")


# ----------------------------------------------------------------------------- figure style
# Validated categorical palette (light surface). Colour follows the ENTITY and never changes between figures.
# aqua / yellow / magenta are < 3:1 on white, so every figure also uses direct end-labels, differing line styles
# and has its numbers saved to a CSV in output/ (the "table view").
COLORS = {"house": "#2a78d6", "reit": "#eb6834", "tsx": "#1baf7a", "tbill": "#eda100", "rrb": "#e87ba4",
          "crea": "#008300", "ink": "#0b0b0b", "ink2": "#52514e", "grid": "#e3e2de", "surface": "#fcfcfb"}
LINESTYLE = {"house": "-", "reit": "-", "tsx": "-", "tbill": (0, (5, 2)), "rrb": (0, (1, 1.5)), "crea": "-."}


def setup_mpl():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "figure.facecolor": COLORS["surface"], "axes.facecolor": COLORS["surface"], "savefig.facecolor": COLORS["surface"],
        "axes.edgecolor": COLORS["ink2"], "axes.labelcolor": COLORS["ink2"], "text.color": COLORS["ink"],
        "xtick.color": COLORS["ink2"], "ytick.color": COLORS["ink2"], "axes.spines.top": False,
        "axes.spines.right": False, "axes.grid": True, "grid.color": COLORS["grid"], "grid.linewidth": 0.6,
        "axes.axisbelow": True, "font.size": 9, "axes.titlesize": 10, "axes.titleweight": "bold",
        "axes.titlelocation": "left", "legend.frameon": False, "lines.linewidth": 1.6, "figure.dpi": 110,
    })
    return plt


def finish_fig(fig, name, dpi=200):
    """Save a figure to output/ and close it (the notebook overrides this to also display it inline)."""
    import matplotlib.pyplot as plt
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=dpi)
    plt.close(fig)
