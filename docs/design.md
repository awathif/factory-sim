# Kenari planning system design

## Purpose and scope

Kenari's planning desk turns daily orders, work in progress, inventory, supplier promises, station capacity and new inbox events into two decisions. The production plan says which work to run at each station, in which order, and whether to use overtime. The replenishment plan says which materials to buy, in what quantity, from which supplier and whether to expedite. The desk previews future working days and releases one validated plan for the current simulation day.

## Users and screens

| User or role | Where they work | Decision they need to make |
|---|---|---|
| Dispatcher or planner | **Production** | Find open orders by due date and priority. Read actual progress at each routed station, projected completion and delay reason. Compare today's dispatch with tomorrow's ordered station queues so upstream operations feed downstream work. |
| Buyer | **Materials** | Compare stock and incoming POs with firm and forecast demand by day. Check which orders drive consumption, original and revised arrival dates, the first projected gap before and after buying, and the proposed purchase and premium. |
| Shift supervisor | **Machines** | Identify up, degraded and down stations. See the estimated return to service, capacity remaining per day, changeovers and overtime. Review whether tomorrow's queue fits. |
| Lead planner | **Changes & why**, **Review & release** | Connect source messages and order changes to before/after dispatch, completion, arrival, capacity and purchase differences. Approve required decisions or hold release. |
| Viewer | Planning views | Inspect the latest plan and risk without entering decisions. |
| Administrator | **Administration** | Switch or restart a practice scenario, and inspect or export AI usage and cost. Administrators also have planner access. |

Buyer and dispatcher describe work responsibilities. The application roles are `planner`, `viewer` and `admin`. The right-hand review panel stays beside the planning workspace at desktop width and stacks below it on small screens. The workspace header identifies the current simulation day. The preview defaults to tomorrow when possible, while release always applies to simulation today. This helps the planner review future capacity without advancing the factory.

## Architecture and data flow

```mermaid
flowchart LR
    S[Simulator API] --> W[Planning worker]
    H[Order and supplier history] --> P[Planning engine]
    W --> F[Validated inbox facts]
    F --> P
    W --> P
    W -. eligible inbox text .-> M[Model workers]
    P --> D[Local checks and simulator dry run]
    D --> V[Revisioned dashboard]
    D -. selected validated facts .-> M
    M -. advisory explanations .-> V
    M --> L[SQLite usage ledger]
    V --> A[Planner decisions and release]
    A --> D
    A --> S
```

| Component | Responsibility |
|---|---|
| Simulator and gateway | [Server](../app/server.py) exposes the briefing, master data, event stream, validation and execution endpoints. [Gateway](../kenari/gateway.py) checks proposed submissions and calls the simulator. |
| Planning worker | [Desk](../kenari/desk.py) listens for simulator events, polls to reconcile missed notifications, caches one published revision and coordinates reviews and release. A run ID separates restarted scenarios. |
| Inbox and engine | [Inbox](../kenari/inbox.py) parses source-specific messages. [Planner](../kenari/planner.py) builds demand, replenishment, station queues, change comparisons and deterministic reasons. |
| AI assistance | [Inbox model](../kenari/inbox.py) checks eligible message interpretations. [Plan explanation](../kenari/explain.py) presents production, replenishment and change suggestions for a validated revision. |
| Presentation and records | [Dashboard](../kenari/web/dashboard.html) shows planning and approvals. [Administration](../kenari/web/admin.html) manages practice runs and reads the [usage ledger](../kenari/usage.py). A local journal carries validated inbox facts across days. |

1. **Reconcile inputs.** The worker reads the current briefing and retains event facts with message IDs. It starts a fresh planning context on scenario restart. Verified rules extract supplier windows, downtime, effective BOM changes, holds and yield information. Order quantity, due date, priority and WIP come from the simulator. Ambiguous messages and approximate values are flagged.
2. **Build demand.** Simulate an unconstrained-material but capacity-feasible station schedule for firm orders. Respect WIP, per-station consumption, yield and effective BOMs. Include residual firm demand at the end of the horizon. Add expected demand from mean daily product volume over the supplied 60-day history, scaled to 40% as a buffer from two working days ahead. Forecast quantities influence buying and do not create jobs.
3. **Choose replenishment.** Project stock using open POs, message-adjusted arrival days and stock holds. Historical mean positive supplier slippage, rounded up, extends the buying decision window. Compare shortage unit-days saved against premiums, supplier terms and excess exposure. Enforce minimum order amounts and multiples. Reserve expedite consideration for near-term firm shortages. Visible gaps may remain when supply cannot arrive soon enough.
4. **Choose production.** Compare four queue rules under three overtime policies over up to eight working days. Use valid product routes, WIP availability, changeovers, stock, yields and capacity. Minimise projected late penalties, overtime and an unfinished-work proxy. Purchase overtime only for scheduled minutes beyond normal capacity. The search is heuristic.
5. **Publish and explain.** Check the plan locally and dry-run it against the simulator. Adjust clipped quantities and iterate before publication. Publish validated today's quantities and minutes, plus rolling future projections. A new revision displays changes against the immediately preceding draft. AI commentary can arrive later and is accepted only for the revision it describes.
6. **Review and release.** The planner checks flags and can approve or hold individual cards. The server confirms the current revision and dry-runs again before submission. The following briefing contains the next actual state. In auto mode, the simulator locks a submitted plan until day end.

## AI versus code

| Decision | Owner | Rationale |
|---|---|---|
| Recognised inbox facts, quantities, due dates, effective BOM versions | Validated rules and simulator data | The values must have traceable sources and stable types. Estimates remain visible with their uncertainty. |
| Forecasting, shortage calculations, supplier choice, sequencing and feasibility | Deterministic code | The calculation uses multiple linked constraints and has to be reproducible, fast and verifiable by dry run. Forecasting is statistical. Scheduling and buying are bounded searches. |
| Interpreting unfamiliar wording and describing the plan | Language model | It can explain natural-language events and summarise trade-offs. The desk supplies bounded evidence, validates the returned structure and labels the output as AI-generated. |
| Accepting risk, confirming exceptions and releasing the plan | Planner or administrator | Approval binds to one simulator run and draft version. The model cannot change quantities, create a PO or release work. |

## Human approval semantics

A draft may flag expedite premiums, overtime, threatened rush dates, uncertain messages, quality holds or engineering changes. Each required card needs its own approval. An AI suggestion can be endorsed independently. Unreviewed advisory text does not block release. Any card placed on **Hold** blocks the current release until approved. The approval buttons record decisions about the published draft and do not edit it. A changed briefing creates a new draft and clears the previous decisions. A dashboard restart also clears them.

The server rejects viewer actions and stale revisions. It rechecks the briefing and dry-runs before committing. The simulator has no atomic briefing-version precondition, so a very late external event can still race submission. If an auto-mode plan is already accepted, the desk continues to show updated drafts and the simulator retains the accepted plan.

## Acceptance and related documentation

- [Recording guide](demo-guide.md) maps the screens to exact Practice 1 orders, materials, message IDs and working days.
- [Security, load and AI harness](security-load-harness.md) documents the controls, deployment boundary and failure behavior.
- [Evaluation](../eval/report.md) documents practice comparisons, held-out runs, parsing accuracy, approval tests and measured latency.
- [Cost estimate](cost-estimate.md) gives model rates, token assumptions and ledger instructions.
