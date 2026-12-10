## Model bake-off

Quarters per model: 25

| Model | On OpenRouter now | Verified | Flagged | Missing | Derived | Suspected false passes | Errors | Cost (USD) | Input tokens |
|---|---|---|---|---|---|---|---|---|---|
| `anthropic/claude-haiku-5.5` | ? | no results (its job failed: see its log) | | | | | | | |
| `openai/gpt-6-luna` | ? | no results (its job failed: see its log) | | | | | | | |
| `deepseek/deepseek-v4.1-flash` | ? | 113 | 0 | 12 | 0 | 1 | 0 | $0.1608 | 897,395 |
| `google/gemini-3.8-flash` | ? | 104 | 0 | 11 | 0 | 1 | 0 | $0.8641 | 840,949 |

**Recommended:** none passed. Look at the disagreements below.

### Disagreements (verified values that differ between models)

| Chain | Quarter | Field | Values | Reference | From |
|---|---|---|---|---|---|
| WMT | 2025-10-31 | comp_sales_pct | gemini-3.8-flash=4.5, deepseek-v4.1-flash=4.5 | 4.8 | current data |
