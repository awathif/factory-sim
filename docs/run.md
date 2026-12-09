# Kenari Electronics planning desk

The desk helps a planner decide what to produce and what to buy each working day. It forecasts material needs, schedules eligible work, checks the proposal against the simulator, and explains changes when orders, machines or suppliers are disrupted. Approved plans execute in the simulator.

| Document | Contents |
|---|---|
| [System design](design.md) | Users, planner views, architecture, workflow, forecast and optimisation, AI versus code, and human approval |
| [Security, load and AI harness](security-load-harness.md) | Access, secrets, input validation, prompt injection, timeouts, workers, model calls and tracing |
| [Evaluation](../eval/report.md) | Baseline comparisons, parsing, failure analysis, dedicated unseen run and evidence |
| [Cost estimate](cost-estimate.md) | GPT-6 Luna rates, token assumptions, daily and monthly estimates, and admin usage export |

## Run it

Use Python 3.10 or later. From `factory-sim`, install the shared dependencies into a project virtual environment.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If a Windows shell reports `No module named 'markupsafe'`, check which interpreter it is running. Flask installs MarkupSafe and its other dependencies from `requirements.txt`. An incomplete Python installation can still have Flask present. Use the virtual environment's interpreter in both terminals as shown below. If creating the environment fails at `ensurepip`, use a venv without bundled pip and install into it with your existing pip (22.3 or later).

```powershell
python -m venv --without-pip .venv
python -m pip --python .\.venv\Scripts\python.exe install -r requirements.txt
```

From `factory-sim`, copy the template into a local settings file. If `.env` already exists, edit it in place.

```powershell
Copy-Item .env.example .env
```

Set `OPENAI_API_KEY` and `KENARI_PLANNER_PASSWORD` in `.env`. Set separate `KENARI_ADMIN_PASSWORD` and `KENARI_VIEWER_PASSWORD` values to enable those accounts. The desk automatically reads this file at startup. Environment variables in the launching terminal take precedence. Keep the key in the local file or a secret manager. The local file is ignored by Git.

Restart the simulator and dashboard after updating. Start the simulator in one terminal and the dashboard in another.

```powershell
.\.venv\Scripts\python.exe app/server.py
```

```powershell
.\.venv\Scripts\python.exe -m kenari.desk
```

Open [the local planning desk](http://127.0.0.1:8088) and sign in as `planner`. The simulator URL defaults to `http://127.0.0.1:8090`, and the journal defaults to `logs/planner-state.json`. Use a separate journal and usage database for each simulator instance. Runtime files live under [logs/](../logs/README.md). Stop an older desk before its first restart on this layout so it can import the complete legacy usage ledger and journal.

If the desk reports missing run metadata, the process at `KENARI_SIM_URL` is serving an older briefing format. Stop the old simulator in its terminal, then start `app/server.py` from this checkout. Restarting the simulator starts a fresh in-memory scenario. If you need both simulators, start the updated one on an unused port and point `KENARI_SIM_URL` to it.

### Administration

Open [Administration](http://127.0.0.1:8088/admin) and sign in as `admin`. Use **Sign out of Kenari** in the header to switch accounts. Administrators also have planner access. Select **Practice 1** or **Practice 2**, confirm the reset, and select **Start scenario**. Both contain 25 working days. Switching starts the selected simulator at day 1 and clears its previous progress and pending plan. The AI ledger retains prior runs. This control is disabled when the simulator runs with `ALLOW_RESET=0`.

The first draft appears automatically. The header identifies the active simulation day, current view and signed-in role. Production dispatches show each station's run order as a numbered list. The preview opens on tomorrow when available. In **Review & release**, review each flagged item and select **Approve**, then select **Submit today** to execute the validated draft for the current simulation day. Manual mode executes the selected day and advances. Auto mode queues one approved plan for the day and executes it at day end. The draft keeps updating if an event arrives after approval, while the simulator's existing submission remains locked. Review both revisions before requesting any manual intervention. Start the simulator in manual mode for scored replays.

## Model and usage

Set `OPENAI_API_KEY` in your local `.env` to use the template's `gpt-6-luna` configuration. Environment variables override the file. A blank key leaves deterministic planning available. For an existing local Ollama server, set `KENARI_MODEL_API=ollama`, `KENARI_MODEL_URL=http://127.0.0.1:11434/v1`, and the served model name. The model generates advisory suggestions and receives no approval tools. See [cost configuration and usage export](cost-estimate.md).
