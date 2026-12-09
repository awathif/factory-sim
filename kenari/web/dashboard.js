"use strict";
const byId = id => document.getElementById(id);
const money = value => "RM " + Number(value).toLocaleString("en-MY", {maximumFractionDigits: 2});
const number = value => Number(value).toLocaleString("en-MY", {maximumFractionDigits: 2});
const day = value => value == null ? "—" : "Day " + value;
let state, tab = "production", revision, busy = false;
let previewOffset = 1, reviewRenderKey, submittedVersion;
const aiTitles = {production: "Production suggestion", replenishment: "Replenishment suggestion",
  change: "Change and follow-up"};

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function table(headers, rows) {
  const container = el("div", undefined, "table"), grid = el("table"), heading = el("tr");
  headers.forEach(x => heading.append(el("th", x)));
  grid.createTHead().append(heading);
  const body = grid.createTBody();
  rows.forEach(values => {
    const row = body.insertRow();
    values.forEach(value => row.insertCell().append(value instanceof Node ? value : String(value ?? "—")));
  });
  container.append(grid);
  return container;
}
function show(title, headers, rows) {
  byId("output").append(el("h2", title), rows.length ? table(headers, rows) : el("p", "No matching rows."));
}
function expand(label, headers, rows) {
  const node = el("details");
  node.append(el("summary", label), table(headers, rows));
  return node;
}
function matches(...values) {
  return values.join(" ").toLowerCase().includes(byId("filter").value.trim().toLowerCase());
}
function changed(before, after, key, value) {
  const a = new Map(before.map(row => [key(row), value(row)]));
  const b = new Map(after.map(row => [key(row), value(row)]));
  return [...new Set([...a.keys(), ...b.keys()])]
    .filter(k => a.get(k) !== b.get(k) && matches(k, a.get(k), b.get(k)))
    .map(k => [k, a.get(k), b.get(k)]);
}
function describe(f) {
  switch (f.kind) {
    case "breakdown": return f.end < f.start ? f.station + " reported repaired." :
      f.station + " estimated " + (f.loss === 1 ? "down" : "at half capacity") + " for " +
      number(f.end - f.start + 1 + (f.partial || 0)) + " working days from " + day(f.start) + ".";
    case "ecn": return f.ecn + " changes " + f.product + " at " + f.station + " from " + f.old +
      " to " + f.qty + " × " + f.material + " per unit, effective " + day(f.start) + ".";
    case "delay": return f.supplier + " estimated " + f.delay + " working days late for arrivals " +
      day(f.start) + " through " + day(f.end) + ".";
    case "hold": return number(f.qty) + " " + f.material + " withheld on " + day(f.start) + ".";
    case "yield": return f.station + " scrap estimated at " + number(f.scrap * 100) + "% for " +
      (f.product || "all products") + ", " + day(f.start) + " through " + day(f.end) + ".";
    case "order": return "Sales update for " + f.order + ". Quantities and priority come from the order book.";
    default: return f.reason || "Confirm station, part, timing or scope with the sender.";
  }
}
function render() {
  for (const button of document.querySelectorAll("[data-tab]")) {
    const selected = button.dataset.tab === tab;
    button.setAttribute("aria-pressed", String(selected));
    if (selected) {
      button.setAttribute("aria-current", "page");
      byId("view-title").textContent = button.textContent;
      document.title = button.textContent + " | Kenari planning desk";
    } else {
      button.removeAttribute("aria-current");
    }
  }
  const v = state?.current;
  if (!v || v.finished) {
    if (v?.finished) byId("output").replaceChildren(el("h2", "Scenario complete"), el("p", "Total cost " + money(v.cost)));
    byId("approval").hidden = true;
    return;
  }
  const output = byId("output");
  output.replaceChildren();
  const schedule = v.days.find(d => d.day === Number(byId("day").value)) || v.days[0];
  if (tab === "production") {
    const products = new Map(v.orders.map(o => [o.id, o.product]));
    show("Station dispatch - " + day(schedule.day), ["Station", "Sequence", "Overtime"], schedule.machines
      .filter(m => matches(m.station, m.name, ...schedule.runs.filter(r => r.station === m.station).map(r => r.order)))
      .map(m => {
        const runs = schedule.runs.filter(r => r.station === m.station);
        const sequence = el("ol", undefined, "dispatch-sequence");
        for (const r of runs) {
          sequence.append(el("li", r.order + " " + products.get(r.order) + " \u00d7 " + number(r.qty)));
        }
        return [m.station + " \u00b7 " + m.name, runs.length ? sequence : "Idle", m.overtime + " min"];
      }));
    show("Open orders by due date", ["Order", "Product", "Due", "Priority", "Station progress", "Completion", "Planning reason"],
      v.orders.filter(o => matches(o.id, o.product, o.reason, o.rush ? "rush" : "")).map(o => [
        o.id, o.product, day(o.due), (o.rush ? "Rush · " : "") + money(o.penalty_per_day) + "/day",
        Object.entries(o.wip).map(([s, q]) => s + " " + q + "/" + o.qty).join(" · "),
        el("span", o.eta ? day(o.eta) : "Beyond forecast", o.risk ? "risk" : "ok"), o.reason]));
  } else if (tab === "materials") {
    show("Material coverage", ["Material", "On hand", "Incoming POs", "First short before / after", "Buy now", "Daily needs"],
      [...v.materials].sort((a,b) => (a.after_shortage ?? 999) - (b.after_shortage ?? 999))
        .filter(m => matches(m.material, m.buy?.supplier, ...m.days.flatMap(d => d.orders))).map(m => [
          m.material, number(m.stock),
          v.pos.filter(p => p.material === m.material).map(p => p.id + " × " + number(p.qty) + " • " +
            day(p.promised_arrival) + " → " + day(p.expected_arrival)).join(" | ") || "—",
          el("span", day(m.first_shortage) + " / " + day(m.after_shortage), m.after_shortage ? "risk" : "ok"),
          m.buy ? number(m.buy.qty) + " · " + m.buy.supplier + " · " + day(m.buy.eta) +
            (m.buy.expedite ? " · expedite " + money(m.buy.premium) : "") : "—",
          expand("By day", ["Day", "Firm", "Forecast", "Open PO receipts", "Balance before", "Balance after", "Orders"],
            m.days.map(d => [day(d.day), number(d.firm), number(d.forecast), number(d.incoming),
              number(d.before), el("span", number(d.balance), d.balance < 0 ? "risk" : "ok"), d.orders.join(", ")]))
        ]));
  } else if (tab === "machines") {
    show("Station capacity · " + day(schedule.day), ["Station", "Status", "Estimated service", "Regular", "Used", "Left", "OT", "Changeovers"],
      schedule.machines.filter(m => matches(m.station, m.name, m.status)).map(m => {
        const meter = el("progress", undefined, "bar");
        meter.max = Math.max(1, m.regular + m.overtime); meter.value = m.used;
        meter.setAttribute("aria-label", m.used + " minutes scheduled");
        const used = el("div"); used.append(meter, el("div", m.used + " min"));
        return [m.station + " · " + m.name, el("span", m.status, m.status === "UP" ? "ok" : "risk"),
          m.status === "UP" ? "In service" : m.recovery ? day(m.recovery) : "Unconfirmed",
          m.regular + " min", used, m.left + " min", m.overtime + " min", m.changeovers];
      }));
    show("Capacity by working day", ["Day", ...v.days[0].machines.map(m => m.station)],
      v.days.map(d => [day(d.day), ...d.machines.map(m => m.left + " min left · " + m.overtime + " OT")]));
  } else {
    show("New inbox events", ["Message", "Planner interpretation", "Source text", "Review"],
      v.facts.filter(f => matches(f.id, f.kind, f.text)).map(f => [
        f.id + " · " + f.kind, describe(f), f.text,
        state.advice?.[f.id] ? "AI-generated interpretation for review: " + state.advice[f.id].summary +
          " ? Evidence: " + state.advice[f.id].evidence :
        f.review || f.uncertain ? "Confirm with sender" : "—"]));
    const visibleMessages = new Set(v.facts.map(f => f.id));
    const earlierAdvice = Object.entries(state.advice || {}).filter(([id, advice]) =>
      !visibleMessages.has(id) && matches(id, advice.summary, advice.evidence));
    if (earlierAdvice.length) show("AI-generated interpretations for earlier messages", ["Message", "Interpretation", "Evidence"],
      earlierAdvice.map(([id, advice]) => [id, advice.summary, advice.evidence]));
    show("Order-book changes", ["Order", "Change", "Before (qty / due / rush)", "After (qty / due / rush)"],
      v.changes.filter(c => matches(c.order, c.kind)).map(c => [c.order, c.kind, c.before?.join(" / "), c.after?.join(" / ")]));
    if (state.previous?.plan) {
      const prev = state.previous, overlap = prev.days.find(d => d.day === v.day);
      if (overlap) show("Dispatch changes · " + day(v.day), ["Run", "Previous qty", "Replanned qty"],
        changed(overlap.runs, v.plan.runs, r => r.station + " · " + r.order, r => r.qty));
      show("Completion changes", ["Order", "Previous estimate", "Replanned estimate"],
        changed(prev.orders, v.orders, o => o.id, o => o.eta ? day(o.eta) : "Beyond forecast"));
      show("PO arrival changes", ["PO", "Previous arrival", "Replanned arrival"],
        changed(prev.pos, v.pos, p => p.id + " · " + p.material, p => day(p.expected_arrival)));
      if (prev.day === v.day) show("Capacity changes", ["Station", "Previous regular / left / OT", "Replanned regular / left / OT"],
        changed(prev.days[0].machines, v.days[0].machines, m => m.station, m => [m.regular, m.left, m.overtime].join(" / ")));
      show("Buying changes", ["Material", "Previous buy", "Replanned buy"],
        changed(prev.plan.purchases, v.plan.purchases, p => p.material,
          p => p.qty + " from " + p.supplier + (p.expedite ? " · expedite" : "")));
    }
    show("Dry-run corrections", ["Order", "Station", "Proposed", "Feasible", "Reason"],
      v.corrections.map(c => [c.order, c.station, c.qty, c.feasible, c.reason]));
  }
}

function reviewCard(id, title, text, decision, enabled) {
  const card = el("article", undefined, "review-card");
  card.append(el("h4", title));
  if (text) card.append(el("p", text));
  const status = el("span", decision === "approved" ? "Approved" : decision === "held" ? "On hold" : "Pending",
    "review-state " + (decision || ""));
  const controls = el("div", undefined, "review-actions");
  controls.append(status);
  if (state.can_approve) {
    for (const [value, label] of [["approved", "Approve"], ["held", "Hold"]]) {
      const button = el("button", label, value === "approved" ? "review-approve" : "review-hold");
      button.type = "button";
      button.disabled = !enabled || decision === value;
      button.setAttribute("aria-label", label + ": " + title);
      button.addEventListener("click", () => recordReview(id, value));
      controls.append(button);
    }
  }
  card.append(controls);
  return card;
}

function showReviews(v) {
  const plan = v && !v.finished && v.plan;
  const locked = Boolean(state.error || state.uncertain || state.clock?.plan_submitted_today ||
    (v && submittedVersion === v.version));
  const decisions = state.decisions || {};
  const explanation = state.ai_explanation?.version === v?.version ? state.ai_explanation : null;
  const required = v?.reviews || [];
  const pending = required.filter((_, index) => decisions["review-" + index] !== "approved").length;
  const held = Object.values(decisions).includes("held");

  byId("plan-origin").textContent = plan ? (state.model
    ? "AI-assisted plan. Dispatch and purchases calculated by the optimiser."
    : "Optimiser-generated production and replenishment plan.") : "";
  byId("approval").hidden = !plan || !state.can_approve;
  byId("release").textContent = plan ? "Submit today: " + day(v.day) : "Submit plan";
  byId("release").disabled = !plan || locked || busy || pending > 0 || held;
  byId("release-note").textContent = state.clock?.mode === "auto"
    ? "Submits the current simulation day's draft for execution at day end."
    : "Executes the current simulation day and advances to the next working day.";
  byId("review-status").textContent = !plan ? (v?.finished ? "Scenario complete." : "Waiting for a validated draft...") :
    locked ? "Submission is locked or unavailable." : held ? "Release paused by a held item." :
    pending ? pending + " required decision" + (pending === 1 ? "" : "s") + " to approve before release." :
    "Required review is complete for " + day(v.day) + ".";

  const key = JSON.stringify([v?.version, explanation, decisions, state.can_approve, locked, busy, state.model]);
  if (reviewRenderKey === key) return;
  reviewRenderKey = key;
  const enabled = Boolean(plan && !locked && !busy);
  const result = explanation?.result;
  byId("ai-explanation").hidden = !plan || !state.model;
  byId("ai-summary").textContent = result ? "Approve to endorse a suggestion. Hold to pause release."
    : (explanation ? "AI suggestions are unavailable for this revision." : "Generating suggestions...");
  byId("ai-recommendations").replaceChildren(...(result ? Object.entries(aiTitles)
    .filter(([section]) => result[section])
    .map(([section, title]) => reviewCard("ai-" + section, title, result[section],
      decisions["ai-" + section], enabled)) : []));
  byId("ai-evidence").hidden = !result;
  byId("ai-sources").replaceChildren(...(result?.sources || []).map(source =>
    el("li", Object.entries(source).filter(([, value]) => value != null)
      .map(([name, value]) => name.replaceAll("_", " ") + ": " +
        (typeof value === "object" ? JSON.stringify(value) : value)).join(" | "))));
  byId("required-reviews").hidden = !plan;
  byId("review-items").replaceChildren(...(required.length ? required.map((title, index) => {
    const message = /^Confirm (M\d+) /.exec(title);
    const fact = message && v.review_facts?.[message[1]];
    return reviewCard("review-" + index, title, fact ? describe(fact) : null,
      decisions["review-" + index], enabled);
  }) : [el("p", "No flagged decisions for this revision.")]));
}

async function recordReview(item, decision) {
  const version = revision;
  busy = true;
  showReviews(state.current);
  try {
    const response = await fetch("/api/review", {method: "POST", headers: {
      "Content-Type": "application/json", "X-Kenari-Action": "review"
    }, body: JSON.stringify({version, item, decision})});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    if (state.current?.version === result.version) state.decisions = result.decisions;
    byId("result").textContent = decision === "held" ? "Item held. Release is paused." : "Approval recorded.";
  } catch (err) {
    byId("result").textContent = err.message || "Could not record the decision.";
  } finally {
    busy = false;
    showReviews(state.current);
  }
}

async function refresh() {
  try {
    const response = await fetch("/api/view" + (revision ? "?since=" + encodeURIComponent(revision) : ""));
    if (response.status === 401) { location.replace("/login"); return; }
    if (!response.ok) throw new Error();
    const payload = await response.json();
    const adviceChanged = JSON.stringify(state?.advice) !== JSON.stringify(payload.advice);
    state = payload.status && !payload.current ? payload :
      {current: state?.current, previous: state?.previous, ...payload};
    if (!state.current && payload.status) {
      byId("output").replaceChildren();
      byId("metrics").replaceChildren();
      byId("explanation").textContent = "";
    }
    const v = state.current;
    const clock = state.clock || {};
    showReviews(v);
    byId('admin-link').hidden = !state.can_admin;
    byId('role').textContent = state.role || '';
    byId("status").textContent = state.error || (v ? [
      state.scenario, v.finished ? "Scenario complete" : "Simulation today: " + day(v.day),
      state.uncertain ? "Submission outcome unknown" : clock.plan_submitted_today ? "Submission locked" : "",
      clock.seconds_left_in_day != null ? Math.ceil(clock.seconds_left_in_day) + "s left today" : ""
    ].filter(Boolean).join(" / ") : state.status);
    if (v && revision !== v.version) {
      revision = v.version;
      const days = v.days || [];
      const previewDay = Math.min(v.day + previewOffset, days.at(-1)?.day ?? v.day);
      byId("day").replaceChildren(...days.map(d => {
        const label = d.day === v.day ? "Today (simulation) - " :
          d.day === v.day + 1 ? "Tomorrow (forecast) - " : "Forecast - ";
        const option = el("option", label + day(d.day));
        option.value = d.day;
        return option;
      }));
      byId("day").value = previewDay;
      const stats = [[money(v.cost), "Cost to date"], [v.orders?.filter(o => o.risk).length ?? 0, "Open orders at risk"],
        [v.materials?.filter(m => m.after_shortage).length ?? 0, "Materials with projected gaps"],
        [v.reviews?.length ?? 0, "Review items"], [v.ms + " ms", "Draft and validation (2 s target)"]];
      byId("metrics").replaceChildren(...stats.map(([value, label]) => {
        const node = el("div"); node.append(el("strong", value), el("small", label)); return node;
      }));
      byId("explanation").textContent = v.explanation || "";
      byId("result").textContent = "";
      render();
    } else if (adviceChanged && tab === "changes") {
      render();
    }
  } catch {
    byId("status").textContent = "Connection interrupted · showing last draft";
    if (state) {
      state.error = "Connection interrupted. Approvals are paused.";
      showReviews(state.current);
    }
    byId("release").disabled = true;
  } finally {
    setTimeout(refresh, 400);
  }
}
document.querySelectorAll("[data-tab]").forEach(b => b.addEventListener("click", () => {
  tab = b.dataset.tab; byId("filter").value = ""; render();
}));
byId("day").addEventListener("change", () => {
  if (state?.current) previewOffset = Number(byId("day").value) - state.current.day;
  render();
});
byId("filter").addEventListener("input", render);
byId("release").addEventListener("click", async () => {
  const version = revision;
  busy = true; showReviews(state.current);
  try {
    const response = await fetch("/api/approve", {method:"POST", headers: {
      "Content-Type":"application/json", "X-Kenari-Action":"approve"
    }, body: JSON.stringify({version})});
    const result = await response.json();
    if (response.ok) submittedVersion = version;
    byId("result").textContent = response.ok ? "Plan submitted." : result.error;
  } catch { byId("result").textContent = "Submission outcome unknown. Check the clock."; }
  finally { busy = false; showReviews(state.current); }
});
refresh();
