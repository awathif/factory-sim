# Security, load and AI harness

## Access, secrets and release safety

| Boundary | Implemented control | Operational scope |
|---|---|---|
| Browser identity | Signed session cookie, HttpOnly, SameSite Lax, login nonce and sign-out. Planner and admin can approve. Viewer access is read-only. | Role passwords are local demo credentials. Use TLS, individual identities and an upstream rate limit before exposing it beyond loopback. |
| Admin and mutations | Scenario reset and usage export require administrator access. Review, release and reset require action headers and validate request bodies. Scenario reset is limited to the practice allowlist. | The simulator itself has no authentication. Keep its API on an isolated network and use `ALLOW_RESET=0` outside practice. |
| Secrets and record handling | Load credentials locally via the environment or ignored `.env`. Send the OpenAI key only to the official HTTPS endpoint in OpenAI mode. The browser gets no model credentials. | Limit access to the journal, database and server logs. The journal contains inbox text. The usage ledger retains metadata and token counts. |
| Inbox prompt injection | Treat inbox text as untrusted data. Quarantine suspicious instructions, validate source-specific facts, and require exact quoted evidence for model interpretations. Model advice stays isolated from operational facts and actions. | The quarantine filter is one layer. Even a message that bypasses it cannot make the model submit a plan or change a field. |
| Proposal and commit | Check current revision, item-level decisions, routing, capacity, WIP, inventory, purchases and overtime. Dry-run before publishing and again before release. Approval logs identify revision, role and decision. | A lost submit response locks release for reconciliation. A new briefing invalidates the old revision. The simulator lacks an atomic briefing-version precondition. |
| Browser rendering | Escape template inputs, render messages and model explanations via text nodes, restrict resources with Content Security Policy, and disable caching for the dashboard responses. | The app binds to loopback by default. |

## Load and degraded operation

- **Notifications and batching.** One worker listens to the simulator's event stream and reconciles every 350 ms. It compares briefing signatures, coalesces bursts into the latest state and uses a shared cached revision for readers. The browser polls every 400 ms and requests revision deltas.
- **Bounded work.** Production compares 12 candidates across a rolling horizon of up to eight working days. The inbox worker accepts one eligible model job at a time. The explanation worker retains the latest pending revision while one runs. Approvals and submissions are serialised and tied to the published revision.
- **Timeouts and fallbacks.** Simulator calls have a two-second socket timeout. A simulator or validation failure keeps the last view visible and prevents release. Model calls run asynchronously, with a 30-second OpenAI timeout or 45-second local Ollama timeout per attempt. Model failure leaves the validated draft and deterministic reasons available. Inbox failures use a 30-second cooldown after exhausting their retry.
- **Operator expectation.** Under representative local load, the target is a validated draft available within two seconds of an event. Browser refresh adds polling and render time. AI narration and human approval have their own timing. The evaluation includes concurrent cached readers and local HTTP measurements; it does not claim a production throughput limit.

## AI harness

| Stage | Inbox interpretation | Plan explanation |
|---|---|---|
| Prompt and input | `kenari-inbox-v2` bounds a single message and can constrain the expected event class. | `kenari-plan-v2` supplies bounded validated plan facts, selected order or material IDs, structured events and before/after comparisons. It excludes raw inbox text. |
| API and tools | OpenAI Chat Completions with JSON mode or local Ollama. | OpenAI Chat Completions or local Ollama with a structured response schema. |
| Verification | Check the returned kind, shape, lengths and an evidence substring of the original message. | Require production, replenishment and change sections with references to supplied facts. Reject numeric values or IDs unsupported by the cited facts and discard stale commentary. |
| Side effects | No callable tools. A result is a visible review suggestion. | No callable tools. The model cannot access the simulator gateway, scheduler, approvals or environment. |
| Failure or retry | At most one retry. Fall back to rules and human review on failure. | At most one retry. Show the validated plan and deterministic reasons if no explanation passes. |

The ledger writes an attempt before issuing the request and stores scenario, run ID, working day, message ID or revision, model, prompt version, attempt, latency, outcome and provider-reported usage. If the ledger cannot write the start record, the call is skipped. A timeout or interrupted attempt may lack counts and remains visible for billing reconciliation. Credentials and raw messages are excluded from the ledger. See [evaluation evidence](../eval/report.md) and [pricing](cost-estimate.md).
