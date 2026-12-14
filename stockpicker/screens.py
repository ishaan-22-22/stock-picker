"""Quant pre-screen: turns the universe into a shortlist plus a data pack for each analyst.

The shortlist uses a neutral blend (trend + quality + liquidity) so no single analyst's view decides
what the others get to see.
"""
from __future__ import annotations

import datetime as dt
import logging

import pandas as pd

from .data import DataSource
from .indicators import technical_snapshot

log = logging.getLogger(__name__)


def load_universe(path) -> list[str]:
    return pd.read_csv(path)["ticker"].tolist()


def build_shortlist(source: DataSource, tickers: list[str], cfg: dict, today: dt.date | None = None) -> dict:
    today = today or dt.date.today()
    ucfg, rcfg = cfg["universe"], cfg["risk"]
    prices = source.prices(tickers)
    rows, excluded = [], {}

    for t, df in prices.items():
        snap = technical_snapshot(df, rcfg["atr_period"])
        fund = source.fundamentals(t)
        fx = source.fx_to_usd(fund.get("currency") or ("GBp" if t.endswith(".L") else "USD"))
        price_usd = snap["price"] * fx
        adv_usd = snap["avg_dollar_volume_20d"] * fx
        if price_usd < ucfg["min_price_usd_equiv"]:
            excluded[t] = "price too low"; continue
        if adv_usd < ucfg["min_avg_dollar_volume"]:
            excluded[t] = "not liquid enough"; continue
        if snap["vol_ann_60d"] > rcfg["max_annualised_vol"]:
            excluded[t] = f"volatility {snap['vol_ann_60d']:.0%} too high for 5x"; continue
        rows.append({"ticker": t, "tech": snap, "fund": fund, "adv_usd": adv_usd})

    if not rows:
        raise RuntimeError("every stock was filtered out; check the data source")

    frame = pd.DataFrame({
        "ticker": [r["ticker"] for r in rows],
        "mom": [r["tech"]["ret_126d"] or 0 for r in rows],
        "trend": [(r["tech"]["above_sma50"] or 0) + (r["tech"]["above_sma200"] or 0) for r in rows],
        "roe": [r["fund"].get("returnOnEquity") or 0 for r in rows],
        "growth": [r["fund"].get("revenueGrowth") or 0 for r in rows],
        "liq": [r["adv_usd"] for r in rows],
    })
    ranks = frame[["mom", "trend", "roe", "growth", "liq"]].rank(pct=True)
    frame["prescore"] = ranks.mean(axis=1)
    frame = frame.sort_values("prescore", ascending=False)

    by_ticker = {r["ticker"]: r for r in rows}
    shortlist = []
    horizon_end = today + dt.timedelta(days=rcfg["earnings_blackout_days"])
    for t in frame["ticker"]:
        if len(shortlist) >= ucfg["shortlist_size"]:
            break
        ed = source.next_earnings(t)
        if ed and today <= ed <= horizon_end:
            excluded[t] = f"earnings on {ed} inside the holding window"; continue
        r = by_ticker[t]
        r["next_earnings"] = str(ed) if ed else None
        r["prescore"] = round(float(frame.loc[frame.ticker == t, "prescore"].iloc[0]), 3)
        r["headlines"] = source.headlines(t)
        shortlist.append(r)

    log.info("shortlist %d names, excluded %d", len(shortlist), len(excluded))
    return {"date": str(today), "shortlist": shortlist, "excluded": excluded}


def fundamentals_pack(sl: dict) -> list[dict]:
    return [{"ticker": r["ticker"], **r["fund"], "next_earnings": r["next_earnings"]} for r in sl["shortlist"]]


def technicals_pack(sl: dict) -> list[dict]:
    return [{"ticker": r["ticker"], **{k: v for k, v in r["tech"].items() if k != "avg_dollar_volume_20d"}}
            for r in sl["shortlist"]]


def news_pack(sl: dict) -> list[dict]:
    return [{"ticker": r["ticker"], "name": r["fund"].get("shortName"), "headlines": r["headlines"]}
            for r in sl["shortlist"]]
