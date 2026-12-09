"use strict";
const byId = id => document.getElementById(id);
let active;
function table(id, columns, rows) {
  const grid = document.createElement("table");
  const head = grid.createTHead().insertRow();
  columns.forEach(text => {
    const cell = document.createElement("th");
    cell.textContent = text;
    head.append(cell);
  });
  const body = grid.createTBody();
  rows.forEach(values => {
    const row = body.insertRow();
    values.forEach(value => { row.insertCell().textContent = value ?? "—"; });
  });
  byId(id).className = "table";
  byId(id).replaceChildren(grid);
}
const rm = value => Number(value).toLocaleString("en-MY", {maximumFractionDigits: 6});
function summary(row) {
  return [row.calls, row.input_tokens, row.output_tokens, rm(row.known_cost_rm),
    row.unreported_usage, row.unpriced_calls];
}
const columns = ["Period", "Attempts", "Input tokens", "Output tokens", "Known cost (RM)", "Usage missing", "Unpriced"];
async function refresh() {
  try {
    const response = await fetch("/api/admin/usage");
    if (response.status === 401) { location.replace("/login?destination=/admin"); return; }
    if (!response.ok) throw new Error((await response.json()).error);
    active = await response.json();
    byId("active").textContent = active.scenario + " · Day " + active.today_day +
      (active.practice_controls ? " · 25 working days for either practice scenario" : " · Practice controls disabled");
    byId("switch").disabled = !active.practice_controls;
    byId("model").textContent = active.model ? "Configured model: " + active.model : "AI endpoint is disabled on this desk.";
    table("totals", columns, [
      ["Today", ...summary(active.today)], ["Active run to date", ...summary(active.run)],
      ["25-day projection", ...summary(active.projection_25)],
      ["22-working-day month projection", ...summary(active.projection_month)]
    ]);
    table("days", columns, Object.entries(active.by_day).map(([day, row]) => ["Day " + day, ...summary(row)]));
    table("history", columns, [...active.run_history].reverse().map(r => [r.scenario + " / " + r.run_id, ...summary(r)]));
    table("attempts", ["Time (MYT)", "Scenario / run", "Day", "Message or revision", "Model", "Prompt", "Attempt",
      "Outcome", "Latency (ms)", "Input", "Output", "Total", "Cost (RM)"],
      [...active.attempts].reverse().map(a => [a.timestamp, a.scenario + " / " + a.run_id, a.day, a.message_id,
        a.model, a.prompt, a.attempt, a.outcome, a.latency_ms, a.input_tokens, a.output_tokens,
        a.total_tokens, a.cost_rm == null ? null : rm(a.cost_rm)]));
  } catch (err) { byId("active").textContent = err.message; }
}
byId("refresh").addEventListener("click", refresh);
byId("switch").addEventListener("click", async () => {
  if (!active || !byId("confirm").checked) {
    byId("result").textContent = "Confirm the reset before starting a scenario.";
    return;
  }
  byId("switch").disabled = true;
  try {
    const response = await fetch("/api/admin/scenario", {method: "POST",
      headers: {"Content-Type": "application/json", "X-Kenari-Action": "scenario"},
      body: JSON.stringify({scenario: byId("scenario").value, run_id: active.run_id, confirm: true})});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    byId("confirm").checked = false;
    byId("result").textContent = "Scenario restarted. The planning desk will display the new draft.";
    await new Promise(resolve => setTimeout(resolve, 1300));
  } catch (err) { byId("result").textContent = err.message; }
  await refresh();
});
refresh();
