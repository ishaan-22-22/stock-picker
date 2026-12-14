"""Market data from Yahoo Finance via yfinance (free, no key). An offline synthetic source is used for tests and dry runs."""
from __future__ import annotations

import datetime as dt
import logging
import zlib
from typing import Protocol

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

FUNDAMENTAL_FIELDS = [
    "shortName", "sector", "industry", "currency", "marketCap", "trailingPE", "forwardPE", "pegRatio",
    "priceToBook", "enterpriseToEbitda", "profitMargins", "operatingMargins", "returnOnEquity",
    "revenueGrowth", "earningsGrowth", "debtToEquity", "currentRatio", "freeCashflow",
    "dividendYield", "recommendationMean", "numberOfAnalystOpinions", "targetMeanPrice", "shortPercentOfFloat",
]


class DataSource(Protocol):
    def prices(self, tickers: list[str]) -> dict[str, pd.DataFrame]: ...
    def fundamentals(self, ticker: str) -> dict: ...
    def next_earnings(self, ticker: str) -> dt.date | None: ...
    def headlines(self, ticker: str, limit: int = 8) -> list[dict]: ...
    def fx_to_usd(self, currency: str) -> float: ...


class YahooSource:
    def __init__(self):
        import yfinance as yf  # imported lazily so tests don't need network

        self.yf = yf
        self._fx: dict[str, float] = {}

    def prices(self, tickers: list[str]) -> dict[str, pd.DataFrame]:
        raw = self.yf.download(tickers, period="15mo", interval="1d", group_by="ticker",
                               auto_adjust=True, threads=True, progress=False)
        out = {}
        for t in tickers:
            try:
                df = raw[t].dropna(subset=["Close"]) if len(tickers) > 1 else raw.dropna(subset=["Close"])
            except KeyError:
                continue
            if len(df) >= 130:
                out[t] = df
            else:
                log.warning("not enough history for %s", t)
        return out

    def fundamentals(self, ticker: str) -> dict:
        try:
            info = self.yf.Ticker(ticker).info or {}
        except Exception as e:  # yfinance raises many things on bad tickers
            log.warning("fundamentals failed for %s: %s", ticker, e)
            return {}
        return {k: info.get(k) for k in FUNDAMENTAL_FIELDS}

    def next_earnings(self, ticker: str) -> dt.date | None:
        try:
            cal = self.yf.Ticker(ticker).calendar or {}
            dates = cal.get("Earnings Date") or []
            today = dt.date.today()
            future = [d for d in dates if isinstance(d, dt.date) and d >= today]
            return min(future) if future else None
        except Exception as e:
            log.warning("earnings date failed for %s: %s", ticker, e)
            return None

    def headlines(self, ticker: str, limit: int = 8) -> list[dict]:
        try:
            items = self.yf.Ticker(ticker).news or []
        except Exception:
            return []
        out = []
        for it in items[:limit]:
            c = it.get("content", it)
            out.append({
                "title": c.get("title"),
                "publisher": (c.get("provider") or {}).get("displayName") if isinstance(c.get("provider"), dict) else c.get("publisher"),
                "published": c.get("pubDate") or c.get("providerPublishTime"),
            })
        return out

    def fx_to_usd(self, currency: str) -> float:
        if currency in (None, "USD"):
            return 1.0
        if currency == "GBp":  # LSE prices are quoted in pence
            return self.fx_to_usd("GBP") / 100
        if currency not in self._fx:
            df = self.yf.download(f"{currency}USD=X", period="5d", progress=False, auto_adjust=True)
            self._fx[currency] = float(df["Close"].iloc[-1].squeeze())
        return self._fx[currency]


class SyntheticSource:
    """Deterministic fake market for tests and `--offline` dry runs."""

    def __init__(self, seed: int = 7):
        self.seed = seed

    def prices(self, tickers: list[str]) -> dict[str, pd.DataFrame]:
        idx = pd.bdate_range(end=dt.date.today(), periods=320)
        out = {}
        for i, t in enumerate(tickers):
            rng = np.random.default_rng(self.seed + i)
            drift = rng.normal(0.0004, 0.0008)
            vol = rng.uniform(0.008, 0.035)
            close = 100 * np.exp(np.cumsum(rng.normal(drift, vol, len(idx))))
            high = close * (1 + rng.uniform(0, vol, len(idx)))
            low = close * (1 - rng.uniform(0, vol, len(idx)))
            out[t] = pd.DataFrame({"Open": close, "High": high, "Low": low, "Close": close,
                                   "Volume": rng.integers(2_000_000, 20_000_000, len(idx))}, index=idx)
        return out

    def fundamentals(self, ticker: str) -> dict:
        rng = np.random.default_rng(zlib.crc32(ticker.encode()))
        return {"shortName": ticker, "sector": "Synthetic", "currency": "GBp" if ticker.endswith(".L") else "USD",
                "marketCap": float(rng.uniform(5e9, 5e11)), "forwardPE": float(rng.uniform(8, 40)),
                "returnOnEquity": float(rng.uniform(-0.05, 0.4)), "revenueGrowth": float(rng.uniform(-0.1, 0.3)),
                "profitMargins": float(rng.uniform(0, 0.35)), "debtToEquity": float(rng.uniform(0, 200))}

    def next_earnings(self, ticker: str) -> dt.date | None:
        rng = np.random.default_rng(zlib.crc32(ticker.encode()))
        return dt.date.today() + dt.timedelta(days=int(rng.integers(1, 90)))

    def headlines(self, ticker: str, limit: int = 8) -> list[dict]:
        return [{"title": f"{ticker} synthetic headline", "publisher": "Synthetic", "published": str(dt.date.today())}]

    def fx_to_usd(self, currency: str) -> float:
        return 0.0127 if currency == "GBp" else 1.0
