"""Deterministic risk layer. The CEO proposes; these rules decide the stop, size and whether a pick is allowed.

At L x leverage, a fall of d in the share price loses L*d of the margin posted.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict


@dataclass
class RiskPlan:
    ticker: str
    entry: float
    stop: float
    stop_pct: float
    target: float
    target_pct: float
    reward_risk: float
    margin_loss_at_stop: float     # fraction of the margin lost if the stop is hit
    margin_pct_of_account: float   # margin to post, as a fraction of the account
    notional_pct_of_account: float # exposure, as a fraction of the account
    account_loss_at_stop: float    # fraction of the account lost if the stop is hit
    approved: bool
    reasons: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def plan_position(ticker: str, entry: float, atr: float, target_pct: float, vol_ann: float, risk_cfg: dict) -> RiskPlan:
    lev = risk_cfg["leverage"]
    reasons: list[str] = []

    stop_pct = min(risk_cfg["stop_atr_multiple"] * atr / entry, risk_cfg["max_stop_pct"])
    stop_pct = max(stop_pct, 0.01)  # never tighter than 1%: noise would stop it out
    stop = entry * (1 - stop_pct)
    target = entry * (1 + target_pct)
    rr = target_pct / stop_pct if stop_pct > 0 else 0.0

    margin_loss = lev * stop_pct
    # Size so that hitting the stop loses at most account_risk_per_pick of the account.
    margin = risk_cfg["account_risk_per_pick"] / margin_loss
    margin = min(margin, risk_cfg["max_margin_per_pick"])
    account_loss = margin * margin_loss

    approved = True
    if margin_loss >= risk_cfg["broker_closeout_margin"]:
        approved = False
        reasons.append(f"stop would lose {margin_loss:.0%} of margin, past the broker close-out level")
    if vol_ann > risk_cfg["max_annualised_vol"]:
        approved = False
        reasons.append(f"annualised volatility {vol_ann:.0%} exceeds the {risk_cfg['max_annualised_vol']:.0%} limit")
    if rr < risk_cfg["min_reward_risk"]:
        approved = False
        reasons.append(f"reward/risk {rr:.2f} is below the {risk_cfg['min_reward_risk']} minimum")
    if target_pct <= 0:
        approved = False
        reasons.append("target is not above entry (long-only system)")

    return RiskPlan(
        ticker=ticker,
        entry=round(entry, 4),
        stop=round(stop, 4),
        stop_pct=round(stop_pct, 4),
        target=round(target, 4),
        target_pct=round(target_pct, 4),
        reward_risk=round(rr, 2),
        margin_loss_at_stop=round(margin_loss, 4),
        margin_pct_of_account=round(margin, 4),
        notional_pct_of_account=round(margin * lev, 4),
        account_loss_at_stop=round(account_loss, 4),
        approved=approved,
        reasons=reasons,
    )
