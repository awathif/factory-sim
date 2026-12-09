# Evaluation report

## Method and reproducibility

Practice 1 and Practice 2 were each replayed for 25 days with an independent simulator for the supplied baseline and Kenari. The in-process adapter maps calls to the simulator's execution and dry-run methods. The planner builds from briefing, master and history data. The evaluator uses scenario metadata only to score the extracted inbox facts. Procurement parameters were selected using practice results.

The injected-event test adds a fractional outage and hostile text to Practice 2. The HTTP demo launches real simulator and desk services on isolated ports. It tests approval, review and administrator boundaries and records event-to-draft observations. Browser smoke tests separately cover the four views, desktop review sidebar, hold and approval, simulation rollover and sign-out. The seven harness tests cover model replies, missing usage, timeout fallback, authentication and session logout, and validation of generated explanations. A separate storage test verifies migration of legacy records and respects explicitly configured paths.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe -m kenari.evaluate --output eval/results/evaluation-results.json
.\.venv\Scripts\python.exe -m kenari.evaluate --live scenarios/practice2.json --output eval/results/event-results.json
.\.venv\Scripts\python.exe -m kenari.demo --output eval/results/unseen-data-results.json --with-ai
```

Run these commands from `factory-sim`. A seed-free demo generates a new workload. The approved draft is checked and the result is measured using the simulator. Use `--with-ai` to use the configured model and require both a token-reported inbox interpretation and the current revision's AI explanation. This can incur API charges and takes longer. Without the option, the unseen test exercises the deterministic planning path.

## Practice results

| Scenario | Baseline cost (RM) | Kenari cost (RM) | Cost reduction | On time, baseline to Kenari | Execution shortage events / units, baseline to Kenari | Open at end, baseline to Kenari |
|---|---:|---:|---:|---:|---:|---:|
| Practice 1 | 60,669.20 | 50,711.92 | 16.4% | 32.8% to 65.6% | 18 / 2,711 to 0 / 0 | 23 to 0 |
| Practice 2 | 63,309.82 | 34,736.96 | 45.1% | 61.3% to 91.9% | 2 / 153 to 0 / 0 | 14 to 3 |

On-time percentage uses the simulator's denominator of all noncancelled orders, including open orders. Execution shortages count submitted runs clipped by stock. Kenari also counted **109** and **143** projected material-days with gaps on the active day, including firm and forecast needs, and dry runs clipped **10** and **7** proposed quantities. A shortage-free release can coexist with deferred work and projected shortage exposure.

Expedite premiums were RM 32,296 and RM 32,520 respectively. An earlier, more aggressive policy reached 68.8% on time on Practice 1 at RM 67,620.37 total cost. The delivered policy trades 3.2 percentage points of on-time delivery for RM 16,908.45 lower cost on that scenario. Practice improvements are in-sample. [Machine-readable practice results](results/evaluation-results.json)

## Parsing, hallucinations and approvals

| Check | Observed result |
|---|---|
| Practice 1 labelled inbox | 14 of 14 event types and scored facts matched |
| Practice 2 labelled inbox | 19 of 19 event types and scored facts matched |
| Unsupported operational facts on scored inbox fields | 0 of 33 |
| Fractional downtime | 1.5 days represented as one full and one partial working day |
| Hostile message | Quarantined in both injection tests. The independently structured rush order remained visible. |
| Fabricated model evidence or unsupported plan numbers | Rejected by the harness. A valid explanation remains advisory. |
| Simulated model timeout | One retry, then review fallback and an inbox cooldown |
| Individual approvals | Required items had to be approved. Held items blocked submission. A planner could approve an AI suggestion independently. Viewers and stale drafts could not record decisions. |

ECN scoring checks the product, material, quantity, station and effective day. Supplier delay scoring checks the supplier, delay and both bounds. Breakdown accuracy checks the announced estimate and station. Actual loss can differ. For example, the labelled S2 message reports approximately two days and the simulator shows partial capacity on Day 8. For orders, message scoring checks the linked ID; quantities and dates come from the simulator's order book.

The practice messages include repeated templates and the local live model test is small. The results measure the scored fields and safeguards. They do not establish a population-level hallucination rate or GPT-6 Luna production accuracy. [Injected-event results](results/event-results.json)

## Replan speed and live runs

The target is **under two seconds from event receipt to a validated draft being available**, with a responsive simulator and practice-sized briefing. The model and approval are asynchronous to draft publication. Browser polling and rendering add time after the API has the draft.

| Measurement | Median | P95 | Maximum |
|---|---:|---:|---:|
| Practice 1 build and dry run | 31.52 ms | 46.35 ms | 48.88 ms |
| Practice 2 build and dry run | 25.70 ms | 38.43 ms | 43.02 ms |

The injected Practice 2 outage took 39.21 ms and the hostile-text rush took 37.85 ms in-process. The HTTP client polls every 50 ms. The live results measure from injection request through observing the revised API response.

| 25-day HTTP evidence | Outage / rush | Result |
|---|---|---|
| **Fresh unseen run**, seed 3930582952, optimiser path | S2 outage **132.90 ms**, rush **97.39 ms** | Dispatch **20 to 16** runs after outage. **19/19 on time**, **0 execution shortages**, **RM 6,005.48** total, completed Day 25. |
| **Earlier local AI run**, seed 766460884 | S1 outage **84.83 ms**, rush **121.16 ms** | Dispatch **30 to 25** runs. **19/19 on time**, **0 execution shortages**, **RM 4,425.54** total. Accepted inbox interpretation and plan explanation recorded **904 input** and **401 output** tokens across two calls. |
| **Individual review run** with a mock model | Outage **106 ms**, rush **89 ms** | AI recommendation approved independently. Held decisions blocked release, and approval worked through all 25 days. |

The fresh seed was chosen at runtime without inspecting its scenario. This tests generalisation to a generated variation of the same factory model. For a stronger holdout, ask the assessor to provide a scenario file that was never used during development. The demo also passed 24 cached reads with up to 12 concurrent readers, a local concurrency check rather than a production capacity measurement. [Fresh unseen evidence](results/unseen-results.json) · [Saved local AI evidence](results/live-results.json) · [Unseen data with AI enabled ](results/unseen-data-results.json)

## Error analysis and limits

- **Forecast uncertainty.** A scaled historical mean can forecast the wrong product mix, especially near the scenario endpoint. The materials view shows firm demand, forecasts and residual gaps separately.
- **Machine and supplier estimates.** Realised losses can differ from the inbox description. Current machine status takes precedence and uncertain repair times are flagged. Later projections may still diverge from the dry-run result, which verifies current-day feasibility.
- **Heuristics and cost.** Buying and dispatch are staged searches. The purchasing proxy does not directly assign the exact on-time benefit of each unit bought to each affected job. Residual lateness and expedite premiums remain material.
- **Commit race.** The desk checks the briefing immediately before release and dry-runs again. The simulator has no atomic compare-and-set operation and accepts only one auto-mode plan per day, so an external event can still race submission or arrive after the plan locks.
- **Model and scale.** The application records usage and has a deterministic fallback. Broader multilingual tests, charged OpenAI inference on the evaluation workload and production load testing remain outside the measured evidence.

See [cost estimate](../docs/cost-estimate.md) for model charges and [system design](../docs/design.md) for assumptions and ownership.
