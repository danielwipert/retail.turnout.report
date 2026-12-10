## Model bake-off

Quarters per model: 25

| Model | On OpenRouter now | Verified | Flagged | Missing | Derived | Suspected false passes | Errors | Cost (USD) | Input tokens |
|---|---|---|---|---|---|---|---|---|---|
| `openai/gpt-oss-20b` | yes | 105 | 9 | 3 | 3 | 5 | 0 | $0.0452 | 696,969 |
| `deepseek/deepseek-v4.1-flash` | yes | 113 | 0 | 12 | 0 | 6 | 0 | $0.1608 | 897,395 |
| `google/gemini-2.5-flash` | **no** | 108 | 2 | 10 | 0 | 14 | 0 | $0.2239 | 683,336 |
| `google/gemini-3.1-flash-lite` | yes | 106 | 9 | 5 | 0 | 12 | 0 | $0.2418 | 910,862 |
| `google/gemini-3.8-flash` | yes | 104 | 0 | 11 | 0 | 5 | 0 | $0.8641 | 840,949 |

**Recommended:** none passed. Look at the disagreements below.

Models marked **no** are retired or no longer support structured output. Their saved answers still count in the agreement check, but they can't be recommended.

### Disagreements (verified values that differ between models)

| Chain | Quarter | Field | Values | Majority |
|---|---|---|---|---|
| FND | 2024-12-26 | margin_pct | deepseek-v4.1-flash=43.5, gemini-2.5-flash=43.5, gemini-3.1-flash-lite=43.3, gemini-3.8-flash=43.5, gpt-oss-20b=43.5 | 43.5 |
| FND | 2025-12-25 | comp_traffic_pct | gemini-3.1-flash-lite=-3.5, gpt-oss-20b=-4.8 | None |
| FND | 2026-06-25 | margin_pct | deepseek-v4.1-flash=43.7, gemini-2.5-flash=48.2, gemini-3.1-flash-lite=48.2, gemini-3.8-flash=43.7, gpt-oss-20b=48.2 | 48.2 |
| TXRH | 2024-12-31 | ending_units | deepseek-v4.1-flash=666.0, gemini-2.5-flash=608.0, gemini-3.1-flash-lite=608.0, gemini-3.8-flash=666.0, gpt-oss-20b=608.0 | 608.0 |
| TXRH | 2025-04-01 | ending_units | deepseek-v4.1-flash=688.0, gemini-2.5-flash=629.0, gemini-3.1-flash-lite=629.0, gemini-3.8-flash=688.0 | 688.0 |
| TXRH | 2025-04-01 | margin_pct | deepseek-v4.1-flash=16.6, gemini-2.5-flash=16.7, gemini-3.1-flash-lite=16.7, gemini-3.8-flash=16.6, gpt-oss-20b=16.6 | 16.6 |
| TXRH | 2025-07-01 | comp_ticket_pct | deepseek-v4.1-flash=1.8, gemini-2.5-flash=1.8, gemini-3.1-flash-lite=1.8, gemini-3.8-flash=1.8, gpt-oss-20b=5.8 | 1.8 |
| TXRH | 2025-07-01 | ending_units | deepseek-v4.1-flash=695.0, gemini-2.5-flash=634.0, gemini-3.1-flash-lite=634.0, gemini-3.8-flash=695.0, gpt-oss-20b=634.0 | 634.0 |
| TXRH | 2025-09-30 | ending_units | deepseek-v4.1-flash=702.0, gemini-2.5-flash=638.0, gemini-3.1-flash-lite=638.0, gemini-3.8-flash=702.0, gpt-oss-20b=638.0 | 638.0 |
| TXRH | 2025-09-30 | margin_pct | deepseek-v4.1-flash=14.3, gemini-2.5-flash=14.4, gemini-3.1-flash-lite=14.4, gemini-3.8-flash=14.3, gpt-oss-20b=14.3 | 14.3 |
| TXRH | 2025-12-30 | ending_units | deepseek-v4.1-flash=714.0, gemini-2.5-flash=648.0, gemini-3.8-flash=714.0, gpt-oss-20b=648.0 | 714.0 |
| TXRH | 2026-03-31 | ending_units | deepseek-v4.1-flash=723.0, gemini-2.5-flash=657.0, gemini-3.1-flash-lite=657.0, gemini-3.8-flash=723.0 | 723.0 |
| TXRH | 2026-06-30 | ending_units | deepseek-v4.1-flash=732.0, gemini-2.5-flash=662.0, gemini-3.8-flash=732.0, gpt-oss-20b=662.0 | 732.0 |
| TXRH | 2026-09-29 | comp_sales_pct | deepseek-v4.1-flash=4.3, gemini-2.5-flash=4.4, gemini-3.1-flash-lite=4.3, gemini-3.8-flash=4.3, gpt-oss-20b=4.3 | 4.3 |
| TXRH | 2026-09-29 | ending_units | deepseek-v4.1-flash=737.0, gemini-2.5-flash=664.0, gemini-3.1-flash-lite=664.0, gemini-3.8-flash=737.0, gpt-oss-20b=664.0 | 664.0 |
| TXRH | 2026-09-29 | margin_pct | deepseek-v4.1-flash=14.6, gemini-2.5-flash=14.8, gemini-3.1-flash-lite=14.8, gemini-3.8-flash=14.6, gpt-oss-20b=14.6 | 14.6 |
| WMT | 2024-10-31 | comp_sales_pct | deepseek-v4.1-flash=5.3, gemini-2.5-flash=5.3, gemini-3.1-flash-lite=5.1, gemini-3.8-flash=5.3, gpt-oss-20b=5.3 | 5.3 |
| WMT | 2024-10-31 | ending_units | gemini-3.1-flash-lite=4606.0, gpt-oss-20b=1050.0 | None |
| WMT | 2025-01-31 | margin_pct | deepseek-v4.1-flash=23.9, gemini-2.5-flash=26.8, gemini-3.1-flash-lite=23.9, gemini-3.8-flash=23.9, gpt-oss-20b=23.9 | 23.9 |
| WMT | 2025-04-30 | comp_sales_pct | deepseek-v4.1-flash=4.5, gemini-2.5-flash=4.5, gemini-3.1-flash-lite=3.1, gemini-3.8-flash=4.5, gpt-oss-20b=4.5 | 4.5 |
| WMT | 2025-04-30 | margin_pct | deepseek-v4.1-flash=24.2, gemini-3.1-flash-lite=27.5, gemini-3.8-flash=24.2, gpt-oss-20b=24.2 | 24.2 |
| WMT | 2025-07-31 | margin_pct | deepseek-v4.1-flash=24.5, gemini-2.5-flash=24.5, gemini-3.1-flash-lite=24.5, gpt-oss-20b=27.9 | 24.5 |
| WMT | 2025-10-31 | comp_sales_pct | deepseek-v4.1-flash=4.5, gemini-2.5-flash=4.8, gemini-3.1-flash-lite=4.5, gemini-3.8-flash=4.5, gpt-oss-20b=4.5 | 4.5 |
| WMT | 2025-10-31 | ending_units | gemini-2.5-flash=698.0, gemini-3.1-flash-lite=4606.0 | None |
| WMT | 2025-10-31 | margin_pct | deepseek-v4.1-flash=24.2, gemini-2.5-flash=27.6, gemini-3.8-flash=24.2, gpt-oss-20b=24.2 | 24.2 |
| WMT | 2026-01-31 | margin_pct | deepseek-v4.1-flash=24.0, gemini-2.5-flash=26.9, gemini-3.1-flash-lite=26.9, gemini-3.8-flash=24.0, gpt-oss-20b=24.0 | 24.0 |
| WMT | 2026-04-30 | comp_sales_pct | deepseek-v4.1-flash=4.1, gemini-2.5-flash=4.1, gemini-3.1-flash-lite=4.3, gemini-3.8-flash=4.1, gpt-oss-20b=4.1 | 4.1 |
| WMT | 2026-04-30 | ending_units | deepseek-v4.1-flash=4614.0, gemini-2.5-flash=699.0, gemini-3.1-flash-lite=4614.0, gemini-3.8-flash=4614.0, gpt-oss-20b=4614.0 | 4614.0 |
| WMT | 2026-04-30 | margin_pct | deepseek-v4.1-flash=24.3, gemini-2.5-flash=24.3, gemini-3.1-flash-lite=0.29, gemini-3.8-flash=24.3, gpt-oss-20b=27.8 | 24.3 |
| WMT | 2026-07-31 | ending_units | deepseek-v4.1-flash=4615.0, gemini-2.5-flash=699.0, gemini-3.1-flash-lite=4615.0, gpt-oss-20b=4615.0 | 4615.0 |
| WMT | 2026-07-31 | margin_pct | deepseek-v4.1-flash=25.4, gemini-2.5-flash=29.4, gpt-oss-20b=29.4 | 29.4 |
