"""Grades past picks: what a 5x long would have made, whether stop or target hit first, and return vs benchmark."""
from __future__ import annotations

import datetime as dt

import pandas as pd

BENCHMARK = {"US": "SPY", "UK": "ISF.L"}  # S&P 500 ETF; iShares Core FTSE 100 ETF


def grade_pick(row: dict, px: pd.DataFrame, bench: pd.DataFrame | None, horizon_days: int, leverage: float) -> dict:
    start = pd.Timestamp(row["date"])
    end = start + pd.Timedelta(days=horizon_days)
    window = px[(px.index > start) & (px.index <= end)]
    if window.empty:
        return {**row, "status": "pending"}
    entry, stop, target = float(row["entry"]), float(row["stop"]), float(row["target"])
    outcome, exit_px = "horizon", float(window["Close"].iloc[-1])
    for _, bar in window.iterrows():  # conservative: if both are touched on one day, assume the stop hit first
        if bar["Low"] <= stop:
            outcome, exit_px = "stopped", stop
            break
        if bar["High"] >= target:
            outcome, exit_px = "target", target
            break
    complete = outcome != "horizon" or window.index[-1] >= end - pd.Timedelta(days=3)
    ret = exit_px / entry - 1
    b_ret = None
    if bench is not None:
        bw = bench[(bench.index > start) & (bench.index <= window.index[-1])]
        b_before = bench[bench.index <= start]
        if not bw.empty and not b_before.empty:
            b_ret = float(bw["Close"].iloc[-1] / b_before["Close"].iloc[-1] - 1)
    return {**row, "status": outcome if complete else "open", "return": round(ret, 4),
            "levered_return_on_margin": round(max(ret * leverage, -1.0), 4),
            "benchmark_return": None if b_ret is None else round(b_ret, 4),
            "excess_return": None if b_ret is None else round(ret - b_ret, 4)}


def grade_ledger(rows: list[dict], source, horizon_days: int, leverage: float) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    tickers = sorted({r["ticker"] for r in rows})
    prices = source.prices(tickers + list(BENCHMARK.values()))
    graded = []
    for r in rows:
        if r["ticker"] not in prices:
            graded.append({**r, "status": "no data"}); continue
        bench = prices.get(BENCHMARK["UK" if r["ticker"].endswith(".L") else "US"])
        graded.append(grade_pick(r, prices[r["ticker"]], bench, horizon_days, leverage))
    return pd.DataFrame(graded)


def summary(df: pd.DataFrame) -> dict:
    done = df[df["status"].isin(["stopped", "target", "horizon"])] if not df.empty else df
    if done.empty:
        return {"graded_picks": 0}
    out = {
        "graded_picks": int(len(done)),
        "hit_rate": round(float((done["return"] > 0).mean()), 3),
        "avg_return": round(float(done["return"].mean()), 4),
        "avg_levered_return_on_margin": round(float(done["levered_return_on_margin"].mean()), 4),
        "stopped_share": round(float((done["status"] == "stopped").mean()), 3),
        "target_share": round(float((done["status"] == "target").mean()), 3),
    }
    if done["excess_return"].notna().any():
        out["avg_excess_return"] = round(float(done["excess_return"].dropna().mean()), 4)
    for col in ["fundamentals_score", "technicals_score", "news_score", "blend"]:
        if col in done and len(done) >= 5:
            out[f"corr_{col}_vs_return"] = round(float(pd.to_numeric(done[col]).corr(done["return"])), 3)
    return out
