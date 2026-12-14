"""Pushes reports into the Notion picks database via the public API (needs NOTION_TOKEN and NOTION_DATA_SOURCE_ID)."""
from __future__ import annotations

import logging
import os

import requests

from .report import markdown_to_blocks

log = logging.getLogger(__name__)
API = "https://api.notion.com/v1"
VERSION = "2025-09-03"


def enabled() -> bool:
    return bool(os.environ.get("NOTION_TOKEN") and os.environ.get("NOTION_DATA_SOURCE_ID"))


def publish(title: str, date: str, kind: str, tickers: list[str], markdown: str, dry_run: bool) -> str | None:
    if not enabled():
        log.info("Notion not configured; skipping")
        return None
    headers = {"Authorization": f"Bearer {os.environ['NOTION_TOKEN']}", "Notion-Version": VERSION,
               "Content-Type": "application/json"}
    blocks = markdown_to_blocks(markdown)
    body = {
        "parent": {"type": "data_source_id", "data_source_id": os.environ["NOTION_DATA_SOURCE_ID"]},
        "properties": {
            "Name": {"title": [{"text": {"content": title}}]},
            "Date": {"date": {"start": date}},
            "Type": {"select": {"name": kind}},  # Notion adds a new select option automatically
            "Tickers": {"multi_select": [{"name": t} for t in tickers]},
            "Dry run": {"checkbox": dry_run},
        },
        "children": blocks[:100],
    }
    r = requests.post(f"{API}/pages", headers=headers, json=body, timeout=60)
    r.raise_for_status()
    page = r.json()
    for i in range(100, len(blocks), 100):  # Notion caps children at 100 per request
        requests.patch(f"{API}/blocks/{page['id']}/children", headers=headers,
                       json={"children": blocks[i:i + 100]}, timeout=60).raise_for_status()
    return page.get("url")
