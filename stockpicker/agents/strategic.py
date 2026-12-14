"""Strategic agent: runs outside the picking loop, grades past picks and proposes improvements for human approval."""
from __future__ import annotations

import json

from ..config import ROOT
from ..llm import Claude


def review(graded, stats: dict, cfg: dict, llm: Claude | None) -> str:
    if llm is None:
        return ("# Strategic review (dry run)\n\nNo API key, so no AI review was run.\n\n"
                f"Performance so far:\n\n```json\n{json.dumps(stats, indent=2)}\n```\n")
    prompts = {p.stem: p.read_text() for p in sorted((ROOT / "prompts").glob("*.md"))}
    ledger = graded.tail(150).to_dict(orient="records") if not graded.empty else []
    user = (f"Performance summary:\n```json\n{json.dumps(stats)}\n```\n\n"
            f"Graded ledger (most recent 150 picks):\n```json\n{json.dumps(ledger, default=str)}\n```\n\n"
            f"Current config.yaml:\n```yaml\n{(ROOT / 'config.yaml').read_text()}\n```\n\n"
            f"Current prompts:\n```json\n{json.dumps(prompts)}\n```")
    res = llm.run(model=cfg["models"]["strategic"], system=(ROOT / "prompts" / "strategic.md").read_text(), user=user,
                  effort=cfg["models"]["effort"]["strategic"], web_search_max_uses=5)
    return res.text
