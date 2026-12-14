## Output format (strict)

Finish with ONE fenced ```json block and nothing after it:

```json
{
  "analyst": "<your role>",
  "as_of": "<YYYY-MM-DD>",
  "market_view": "<max 40 words on the backdrop as it affects your lens>",
  "cards": [
    {
      "ticker": "<exactly as given>",
      "score": <integer -5..5, expected 30-day outperformance vs the market through your lens only>,
      "confidence": <0.0..1.0, how sure you are of the score>,
      "thesis": "<max 25 words>",
      "evidence": ["<fact with number or source>", "<...>", "<max 3 items>"],
      "key_risk": "<max 15 words>"
    }
  ]
}
```

Rules: one card for EVERY ticker in the data pack. Use 0 with low confidence when you have no view.
Spread your scores: a list where everything is +2 is useless to the CEO. Do not mention other analysts.
