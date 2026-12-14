"""Pure technical-indicator functions over OHLCV DataFrames (columns: Open, High, Low, Close, Volume)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def atr(df: pd.DataFrame, period: int = 14) -> float:
    high, low, close = df["High"], df["Low"], df["Close"]
    prev_close = close.shift(1)
    tr = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    return float(tr.ewm(alpha=1 / period, adjust=False).mean().iloc[-1])


def rsi(close: pd.Series, period: int = 14) -> float:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    val = 100 - 100 / (1 + rs)
    last = val.iloc[-1]
    return 100.0 if np.isnan(last) else float(last)


def pct_return(close: pd.Series, days: int) -> float | None:
    if len(close) <= days:
        return None
    return float(close.iloc[-1] / close.iloc[-1 - days] - 1)


def annualised_vol(close: pd.Series, days: int = 60) -> float:
    rets = np.log(close).diff().dropna().tail(days)
    return float(rets.std() * np.sqrt(252))


def sma(close: pd.Series, n: int) -> float | None:
    if len(close) < n:
        return None
    return float(close.tail(n).mean())


def macd_hist(close: pd.Series) -> float:
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    signal = macd.ewm(span=9, adjust=False).mean()
    return float((macd - signal).iloc[-1])


def technical_snapshot(df: pd.DataFrame, atr_period: int = 14) -> dict:
    close = df["Close"]
    last = float(close.iloc[-1])
    s50, s200 = sma(close, 50), sma(close, 200)
    hi52 = float(df["High"].tail(252).max())
    lo52 = float(df["Low"].tail(252).min())
    a = atr(df, atr_period)
    return {
        "price": round(last, 4),
        "atr": round(a, 4),
        "atr_pct": round(a / last, 4),
        "rsi14": round(rsi(close), 1),
        "ret_5d": _r(pct_return(close, 5)),
        "ret_21d": _r(pct_return(close, 21)),
        "ret_63d": _r(pct_return(close, 63)),
        "ret_126d": _r(pct_return(close, 126)),
        "vol_ann_60d": round(annualised_vol(close), 4),
        "sma50": _r(s50, 4),
        "sma200": _r(s200, 4),
        "above_sma50": None if s50 is None else last > s50,
        "above_sma200": None if s200 is None else last > s200,
        "golden_cross": None if (s50 is None or s200 is None) else s50 > s200,
        "macd_hist": round(macd_hist(close), 4),
        "pct_from_52w_high": round(last / hi52 - 1, 4),
        "pct_from_52w_low": round(last / lo52 - 1, 4),
        "avg_dollar_volume_20d": float((df["Close"] * df["Volume"]).tail(20).mean()),
        "volume_ratio_5d_vs_50d": round(float(df["Volume"].tail(5).mean() / max(df["Volume"].tail(50).mean(), 1)), 2),
    }


def _r(x, nd: int = 4):
    return None if x is None else round(x, nd)
