# Weekly five-stock picker

Every Monday morning this system picks the five stocks with the best expected return over the next 30 days,
for long positions at 5x leverage, and posts the report to Notion.

> **Research, not financial advice.** Leveraged CFDs and spread bets can wipe out margin quickly. At 5x, an 8% fall
> costs 40% of the margin posted, and UK brokers close positions once margin falls to 50%.

## How it works

```
 universe.csv (~150 liquid US + UK stocks)
        │
        ▼
 Quant screen (Python, free Yahoo data)
   liquidity, price and volatility filters, earnings-in-window filter,
   neutral pre-score → shortlist of 30 with a data pack each
        │
   ┌────┼──────────────┐          run in parallel, never see each other
   ▼    ▼              ▼
 Fundamentals   Technicals   Market news       ← Claude + web search, deep research
   scorecard     scorecard    scorecard          (-5..+5, confidence, evidence, key risk)
   └────┬──────────────┘
        ▼
 CEO agent: blends the scorecards, ranks 10 candidates with thesis,
            expected 30-day return, catalyst and exit trigger
        ▼
 Risk layer (fixed rules, the CEO cannot override):
   stop = 2 x ATR, capped at 8%   · size so a stop costs ≤ 2% of the account
   margin ≤ 20% of account per pick · reward/risk ≥ 1.5 · vol ≤ 60% annualised
        ▼
 First five that pass → report → Notion "Daily Picks" database + reports/daily/*.md + data/picks.csv

 Strategic agent (monthly, outside the loop): grades every past pick against what really happened
 (stop/target/horizon, 5x return on margin, vs SPY or FTSE 100) and proposes the top three changes.
 Nothing changes until the owner approves it.
```

## Running it

```bash
pip install -r requirements.txt
python -m pytest -q                              # tests
python -m stockpicker daily --offline --dry-run  # whole pipeline on a synthetic market, no keys needed
python -m stockpicker daily                      # real run (the command name is historical; the schedule is weekly) (needs ANTHROPIC_API_KEY; Yahoo data needs internet)
python -m stockpicker strategic                  # grade past picks and propose improvements
```

## Scheduled runs (GitHub Actions)

| Workflow | When | What |
|---|---|---|
| `weekly.yml` | 07:00 UTC Monday | Picks, report, Notion page, ledger commit |
| `strategic.yml` | 09:00 UTC on the 1st of each month | Strategic review |
| `tests.yml` | every push | Tests and an offline dry run |

Repository secrets:

| Secret | Needed for |
|---|---|
| `ANTHROPIC_API_KEY` | the agents (scheduled runs are skipped without it) |
| `NOTION_TOKEN` | posting to Notion (an internal integration token, shared with the Daily Picks database) |
| `NOTION_DATA_SOURCE_ID` | the Daily Picks data source id |

## Tuning

Everything adjustable is in `config.yaml` (weights, filters, risk limits, models) and `prompts/*.md` (each agent's brief).
The Strategic agent proposes edits to exactly these files.

## Cost

Each weekly run makes four Claude Opus 5.5 calls with up to ~27 web searches. Expect roughly $1-3 per run
depending on how much the analysts research. Lower `web_search_max_uses` or the `effort` levels in `config.yaml` to cut it.
