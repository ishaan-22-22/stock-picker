import datetime as dt

import numpy as np
import pandas as pd
import pytest

from stockpicker.agents.ceo import apply_risk, blend_scores
from stockpicker.agents.schemas import AnalystReport, Candidate, Card, CEODecision
from stockpicker.config import load_config
from stockpicker.data import SyntheticSource
from stockpicker.evaluate import grade_pick
from stockpicker.indicators import atr, rsi
from stockpicker.llm import LLMError, extract_json
from stockpicker.risk import plan_position
from stockpicker.screens import build_shortlist

CFG = load_config()
RISK = CFG["risk"]


def test_stop_capped_and_sized_to_two_percent():
    plan = plan_position("X", entry=100, atr=6, target_pct=0.15, vol_ann=0.3, risk_cfg=RISK)
    assert plan.stop_pct == 0.08                      # 2 x ATR = 12%, capped at 8%
    assert plan.margin_loss_at_stop == pytest.approx(0.40)
    assert plan.account_loss_at_stop <= 0.02 + 1e-9
    assert plan.notional_pct_of_account == pytest.approx(plan.margin_pct_of_account * 5)
    assert plan.approved


def test_margin_capped_for_tight_stops():
    plan = plan_position("X", entry=100, atr=0.5, target_pct=0.05, vol_ann=0.2, risk_cfg=RISK)
    assert plan.stop_pct == 0.01
    assert plan.margin_pct_of_account == RISK["max_margin_per_pick"]


@pytest.mark.parametrize("kwargs,reason", [
    (dict(target_pct=0.05, vol_ann=0.3), "reward/risk"),
    (dict(target_pct=0.2, vol_ann=0.9), "volatility"),
    (dict(target_pct=-0.02, vol_ann=0.3), "long-only"),
])
def test_risk_rejections(kwargs, reason):
    plan = plan_position("X", entry=100, atr=3, risk_cfg=RISK, **kwargs)
    assert not plan.approved
    assert any(reason in r for r in plan.reasons)


def test_config_guard_rejects_stop_past_closeout(tmp_path):
    bad = (pytest.importorskip("yaml"))
    cfg = dict(CFG); cfg["risk"] = dict(RISK, max_stop_pct=0.12)
    p = tmp_path / "c.yaml"; p.write_text(bad.safe_dump(cfg))
    with pytest.raises(ValueError):
        load_config(p)


def test_indicators_on_flat_and_rising_series():
    idx = pd.bdate_range("2025-01-01", periods=60)
    up = pd.Series(np.linspace(100, 160, 60), index=idx)
    assert rsi(up) > 95
    df = pd.DataFrame({"High": up + 1, "Low": up - 1, "Close": up})
    assert atr(df) == pytest.approx(2.0, rel=0.1)


def test_extract_json_prefers_last_fenced_block():
    text = 'thinking {"a": 1}\n```json\n{"b": 2}\n```\nmore\n```json\n{"c": 3}\n```'
    assert extract_json(text) == {"c": 3}
    with pytest.raises(LLMError):
        extract_json("no json here")


def _report(name, scores):
    return AnalystReport(analyst=name, as_of="2026-01-01",
                         cards=[Card(ticker=t, score=s, confidence=1.0, thesis="") for t, s in scores.items()])


def test_blend_weights_and_order():
    reps = {"fundamentals": _report("fundamentals", {"A": 5, "B": -5}),
            "technicals": _report("technicals", {"A": 5, "B": 5}),
            "news": _report("news", {"A": 0, "B": 0})}
    b = blend_scores(reps, CFG["ceo_weights"])
    assert list(b) == ["A", "B"]
    assert b["A"] == pytest.approx(0.35 * 5 + 0.35 * 5)


def test_apply_risk_skips_failures_and_takes_five():
    sl = build_shortlist(SyntheticSource(), [f"T{i}" for i in range(40)], CFG, dt.date.today())
    tickers = [r["ticker"] for r in sl["shortlist"]]
    ranked = [Candidate(ticker=tickers[0], conviction=5, expected_return_30d=0.001, thesis="")]  # fails reward/risk
    ranked += [Candidate(ticker=t, conviction=5, expected_return_30d=0.25, thesis="") for t in tickers[1:9]]
    picks, rejected = apply_risk(CEODecision(as_of="x", ranked=ranked), sl, CFG)
    assert len(picks) == 5
    assert rejected[0]["candidate"]["ticker"] == tickers[0]
    assert all(p["risk"]["account_loss_at_stop"] <= 0.02 + 1e-9 for p in picks)


def test_percent_written_as_whole_number_is_normalised():
    assert Candidate(ticker="A", conviction=5, expected_return_30d=7, thesis="").expected_return_30d == 0.07


def test_grade_pick_stop_first_and_levered_return():
    idx = pd.bdate_range("2026-01-02", periods=25)
    close = pd.Series(100.0, index=idx)
    low = close.copy(); low.iloc[3] = 90  # breaks the 95 stop on day 4
    px = pd.DataFrame({"Close": close, "High": close + 1, "Low": low})
    row = {"date": "2026-01-01", "ticker": "X", "entry": 100, "stop": 95, "target": 110}
    g = grade_pick(row, px, None, horizon_days=30, leverage=5)
    assert g["status"] == "stopped"
    assert g["return"] == pytest.approx(-0.05)
    assert g["levered_return_on_margin"] == pytest.approx(-0.25)


def test_offline_pipeline_end_to_end():
    from stockpicker.agents import analysts, ceo
    from stockpicker.report import markdown_to_blocks, render_daily
    sl = build_shortlist(SyntheticSource(), [f"T{i}" for i in range(60)], CFG, dt.date.today())
    reps = analysts.run_all(sl, CFG, None)
    assert set(reps) == {"fundamentals", "technicals", "news"}
    dec = ceo.decide(sl, reps, CFG, None)
    picks, rej = ceo.apply_risk(dec, sl, CFG)
    md = render_daily("2026-01-01", dec, picks, rej, reps, sl, CFG, dry_run=True)
    assert "not financial advice" in md and "DRY RUN" in md
    assert markdown_to_blocks(md)
