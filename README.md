# Kenari Electronics planning desk

Kenari plans what to produce at each station and what materials to buy. It forecasts demand, builds a feasible draft from the simulator briefing, and replans when orders, machines or suppliers change. The dashboard shows the effect of each change and lets planners review and release the current draft. AI explains the plan and helps interpret messages. The optimiser controls production and buying quantities.

**Author** awathif

## Folder Structure

| Path | What is there |
|---|---|
| [app/](app/) | Factory simulator, master data and HTTP endpoints |
| [kenari/](kenari/) | Planning engine, inbox interpreter, AI explanations, gateway, approval service and usage ledger |
| [kenari/web/](kenari/web/) | Planner console, admin screen and sign-in page |
| [tests/](tests/) | Regression tests for parsing, AI safety, usage recording, browser authentication and local storage |
| [scenarios/](scenarios/) and [history/](history/) | Practice workloads and the historical input data |
| [eval/](eval/) | Evaluation report and recorded run evidence |
| [logs/](logs/README.md) | Local AI-call ledger and planner state. Generated records stay out of source control. |

The [evaluation command](kenari/evaluate.py) and [unseen scenario runner](kenari/demo.py) are available as `python -m kenari.evaluate` and `python -m kenari.demo`. The supplied [baseline client](baseline_client.py) advances its simulator, so run it on a separate instance.

## Run instructions

From `factory-sim`, create a Python 3.10+ virtual environment and install the dependencies. Copy [.env.example](.env.example) to `.env` for a new setup and set the planner password. Keep an existing `.env` and edit it in place. Set `OPENAI_API_KEY` to enable AI suggestions.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Start the simulator in one terminal and the desk in another.

```powershell
# Terminal 1
.\.venv\Scripts\python.exe app/server.py

# Terminal 2
.\.venv\Scripts\python.exe -m kenari.desk
```

Open [the planning desk](http://127.0.0.1:8088) and sign in as `planner`. The [full setup guide](docs/run.md) covers administrator and viewer accounts, the clock, and missing-dependency troubleshooting. Stop an older desk before first starting this version to import its legacy usage records into the [new log location](logs/README.md).

## Design

The [system design](docs/design.md) covers users, data flow, architecture, the split between AI and deterministic code, the forecast and optimiser, and revision-bound human approval.

## Planner visibility (section 4b)

| Screen | What to look for |
|---|---|
| **Materials** | Stock, planned demand by day, relevant orders, original and revised PO arrivals, shortages and proposed purchases |
| **Production** | Orders sorted by due date and priority, progress at each routed station, late risk and reason, and tomorrow's dispatch sequence |
| **Machines** | Up, degraded and down status, estimated recovery, remaining capacity, changeovers and overtime |
| **Changes & why** | Before and after dispatch, completion, purchase and capacity changes after a new message |
| **Review & release** | Individual approvals, holds and AI suggestions tied to the current draft |

See the [screen design](docs/design.md#users-and-screens).

## Security, load and AI harness

The [security, load and AI harness notes](docs/security-load-harness.md) explain access control, secrets, prompt injection, timeouts, queueing, structured outputs, retries and tracing. The [runtime records guide](logs/README.md) explains the local SQLite ledger and migration from earlier layouts.

## Evaluation

The [evaluation report](eval/report.md) compares both 25-day practice runs with the supplied baseline and documents parsing accuracy, shortage exposure, approval checks and the two-second replan target. The [evidence index](eval/results/README.md) links the underlying reports.

To rerun the tests and write new comparison evidence:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe -m kenari.evaluate --output eval/results/practice-replay.json
```

## Cost estimate

The [cost estimate](docs/cost-estimate.md) gives GPT-6 Luna token and money estimates per working day, 25-day scenario and 22-working-day month. It also explains how to export and reconcile actual model usage.

## Live run on an unseen scenario

The [saved unseen run](eval/results/unseen-results.json) generated seed `3930582952` at runtime and finished all 25 working days. It reported **19 of 19 orders on time**, **zero execution shortages**, and **RM 6,005.48** in simulator cost. The S2 outage and rush-order drafts reached the API in about **133 ms** and **97 ms**.

Record a new unseen run without choosing a seed or a practice scenario:

```powershell
.\.venv\Scripts\python.exe -m kenari.demo --output eval/results/unseen-recording.json
```

This uses isolated simulator and desk processes. Day 26 in the output means the 25th working day finished. The default run exercises the optimiser without model calls. See the [unseen-run walkthrough](docs/demo-guide.md#live-run-on-an-unseen-scenario) for an assessor-supplied file, a separate browser session, or the optional AI-enabled run.

## AI assistance and licence

Codex assisted with implementation, tests and documentation.

## License

MIT License. See [LICENSE](LICENSE).