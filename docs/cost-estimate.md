# AI usage and cost estimate

The configured model is `gpt-6-luna`. Its standard prices are US$0.10 per million input tokens and US$0.50 per million output tokens. At an assumed RM 4.50 per US dollar, the ledger's planning rates are RM 0.45 and RM 2.25 per million tokens. Update the exchange-rate assumption to match billing. [OpenAI model pricing](https://developers.openai.com/api/docs/models/gpt-6-luna)

```dotenv
KENARI_MODEL=gpt-6-luna
KENARI_MODEL_RATES_RM={"gpt-6-luna":{"input":0.45,"output":2.25}}
```

## Estimate by period

Assume one inbox interpretation of 300 input and 75 output tokens plus one plan explanation of 900 input and 225 output tokens on each working day. This is a budgeting scenario. Quiet days can use fewer calls and event bursts or retries can use more. The estimate uses the standard input rate for all inputs and excludes provider discounts, fees and exchange-rate variation.

| Period | Attempts assumed | Input tokens | Output tokens | Estimated USD | Estimated RM |
|---|---:|---:|---:|---:|---:|
| Working day | 2 | 1,200 | 300 | 0.000270 | 0.001215 |
| 25-day scenario | 50 | 30,000 | 7,500 | 0.006750 | 0.030375 |
| Production month, 22 working days | 44 | 26,400 | 6,600 | 0.005940 | 0.026730 |

Multiply each token count by its respective rate per million and add the two amounts. For one extra identical attempt for each planned call, the illustrative cost doubles. Factory cost in the simulator report measures production and inventory outcomes separately from the AI API estimate.

The desk writes attempted calls to [logs/ai-usage.sqlite3](../logs/README.md) by default. The database is created locally and ignored by Git.

## How to show and reconcile usage

1. Set `OPENAI_API_KEY` and the model/rates in your local `.env` and restart the desk. Keep the key out of recordings.
2. After a draft explanation appears, open **Administration**, then **AI usage and cost**. Show **Today**, **Active run to date**, the **25-day projection** and the **22-working-day month projection**. The live projections scale observed usage by elapsed days.
3. In **Attempts across runs**, show the prompt version, outcome, input tokens and output tokens. Inbox rows use a message ID; plan commentary rows use a revision ID. Use **Open usage ledger as JSON** to save evidence. A practice reset keeps previous runs in the ledger.
4. Compare with provider billing for final totals. A provider timeout can be billable even if it returned no usage. The ledger tracks missing usage and unpriced attempts. Changing rates recalculates estimates from recorded tokens.

The saved AI-enabled local run recorded 904 input and 401 output tokens across the two injection-related attempts. Its local API charge was RM 0. The scored practice comparisons and fresh unseen run used the deterministic planner and incurred no model-call charges. No live GPT-6 Luna invoice was measured for these artifacts. [Local AI run](../eval/results/live-results.json) · [Fresh unseen run](../eval/results/unseen-results.json)
