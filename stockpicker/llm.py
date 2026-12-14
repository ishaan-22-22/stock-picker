"""Thin wrapper over the Claude Messages API: web search, pause_turn resumes, refusal fallbacks and JSON extraction."""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"


@dataclass
class LLMResult:
    text: str
    sources: list[str] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


class LLMError(RuntimeError):
    pass


class Claude:
    def __init__(self):
        import anthropic

        self.anthropic = anthropic
        self.client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY

    def run(self, *, model: str, system: str, user: str, effort: str = "high",
            web_search_max_uses: int = 0, max_tokens: int = 64000) -> LLMResult:
        tools = []
        if web_search_max_uses:
            tools.append({"type": "web_search_20260318", "name": "web_search", "max_uses": web_search_max_uses})
        messages: list[dict] = [{"role": "user", "content": user}]
        result = LLMResult(text="")
        container = None

        for attempt in range(6):  # first call + up to 5 pause_turn resumes
            kwargs = dict(model=model, max_tokens=max_tokens, system=system, messages=messages,
                          thinking={"type": "adaptive"}, output_config={"effort": effort},
                          betas=[FALLBACK_BETA], fallbacks="default")
            if tools:
                kwargs["tools"] = tools
            if container:
                kwargs["container"] = container
            with self.client.beta.messages.stream(**kwargs) as stream:
                resp = stream.get_final_message()
            result.input_tokens += resp.usage.input_tokens
            result.output_tokens += resp.usage.output_tokens
            if getattr(resp, "container", None):
                container = resp.container.id
            for block in resp.content:
                if block.type == "web_search_tool_result" and isinstance(block.content, list):
                    result.sources += [r.url for r in block.content if getattr(r, "url", None)]
            if resp.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": resp.content})
                continue
            if resp.stop_reason == "refusal":
                raise LLMError(f"model declined: {getattr(resp, 'stop_details', None)}")
            if resp.stop_reason == "max_tokens":
                raise LLMError("response hit max_tokens before finishing")
            result.text = "".join(b.text for b in resp.content if b.type == "text")
            result.sources = list(dict.fromkeys(result.sources))
            return result
        raise LLMError("turn still paused after 5 resumes")


def extract_json(text: str) -> dict:
    """Return the last JSON object in the text, preferring a ```json fenced block."""
    fenced = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.S)
    candidates = fenced[::-1] or []
    if not candidates:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            candidates = [text[start:end + 1]]
    for c in candidates:
        try:
            return json.loads(c)
        except json.JSONDecodeError:
            continue
    raise LLMError("no JSON object found in model output")


def have_api_key() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
