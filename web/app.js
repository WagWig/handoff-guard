"use strict";

const $ = id => document.getElementById(id);
const data = JSON.parse($("dataset").textContent);
const live = !data.repairs;
const runAgent = live && data.agent?.enabled === true;
const labels = {repair: "Repair", review: "Review", wait: "Wait", clear: "Clear"};
const headings = {repair: "Needs repair", review: "Manual review", wait: "In transit", clear: "In sync"};
let cases = data.cases;
let selected = cases[0]?.id;
let filter = "";
let noticeTimer;

const escape = value => String(value).replace(/[&<>"']/g, ch => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
})[ch]);
const money = n => "$" + n.toLocaleString("en-US");
const clock = iso => iso.slice(11, 16);
const stage = value => value ? value[0].toUpperCase() + value.slice(1) : "Missing";
const tag = key => `<span class="tag ${key}">${labels[key]}</span>`;
const paths = {
  repair: "M4 10a8 8 0 0 1 14-3l2 3m0-6v6h-6M20 14a8 8 0 0 1-14 3l-2-3m0 6v-6h6",
  review: "M12 3a7 7 0 1 0 0 14 7 7 0 1 0 0-14M17 15l5 6M12 7v3m0 3v.1",
  wait: "M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20M12 6v6l4 2",
  clear: "M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20M7 12l3 3 7-7",
  help: "M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20M12 17v-6m0-4v.2",
  search: "M10 3a7 7 0 1 0 0 14 7 7 0 1 0 0-14M15 15l6 6",
  arrow: "M3 12h17m-6-6 6 6-6 6",
  reset: "M4 5v6h6M4 11a8 8 0 1 1 2 7",
  brief: "M6 3h9l4 4v14H5V3h1M14 3v5h5M9 12h6m-6 4h4",
  agent: "M10 2a8 8 0 1 0 0 16 8 8 0 0 0 0-16m6 14 5 5M5 11h2l2-5 2 8 2-5h2",
  sales: "M5 18v-4m6 4v-8m6 8V6M4 8l5-5",
  marketing: "M4 10h5l10-5v14L9 14H4zM9 10v4m-2 0 2 6",
  success: "M6 6h12l-12 12h12M9 12h6"
};
function icon(key, size = 17, color = "") {
  const bg = color ? `<rect width="24" height="24" rx="5" fill="${color}"/>` : "";
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none">
    ${bg}<path d="${paths[key]}" stroke="${color ? "white" : "currentColor"}" stroke-width="1.9"
    stroke-linecap="round" stroke-linejoin="round"/></svg>`;
}

function destinations(c) {
  return [
    {name: "HubSpot", area: "Marketing", icon: "marketing", color: "#d95428",
      state: c.marketing, version: c.marketing_version, goal: "customer"},
    {name: "ChurnZero", area: "Customer success", icon: "success", color: "#525ab9",
      state: c.success, version: c.success_version, goal: "active"}
  ];
}

function advice(c) {
  if (c.read_marketing || c.read_success) {
    return "These cards show the highest versions received. Read the stored record before acting. Replay is blocked.";
  }
  if (c.decision === "review") return "Ask the account owner to verify the conflicting records. Replay is blocked.";
  if (c.decision === "clear") return "No repair indicated by delivery history. Campaign membership is outside this check.";
  if (c.decision === "wait") {
    const until = new Date(Date.parse(c.updated) + 15 * 60000).toISOString();
    return `Allow delivery to finish. Check again at ${clock(until)} UTC before intervening.`;
  }
  if (c.marketing === "prospect" && c.success === "active") {
    return "This customer could still receive prospect emails even though onboarding has started.";
  }
  if (c.marketing_version === c.version) return "The sale has closed, but customer success may miss the onboarding handoff.";
  if (c.success_version === c.version) return "Marketing is missing the customer update and may continue prospect outreach.";
  return "Prospect outreach may continue while the customer waits for onboarding.";
}

function summary() {
  $("summary").innerHTML = Object.keys(labels).map(key => {
    const subset = cases.filter(c => c.decision === key);
    const total = subset.reduce((sum, c) => sum + c.amount, 0);
    return `<button class="stat ${key}" data-filter="${key}" aria-pressed="${filter === key}">
      <span class="mark">${icon(key, 21)}</span><b>${subset.length}</b>
      <span><span class="statTop">${headings[key]}</span><small>${money(total / 1000)}k in deals</small></span>
    </button>`;
  }).join("");
}

function showAccounts() {
  const search = $("search").value.toLowerCase().trim();
  const matches = cases.filter(c => (!filter || c.decision === filter) &&
    [c.name, c.owner, c.id].some(field => field.toLowerCase().includes(search)));
  if (!matches.some(c => c.id === selected)) selected = matches[0]?.id;
  $("count").textContent = matches.length;
  $("showAll").disabled = !filter && !search;
  const example = cases.find(item => item.id === "HG-009");
  $("agentExample").hidden = !canInvestigate(example);
  $("agentExample").onclick = () => {
    unfilter(example.id);
    $("investigate").focus();
    investigate(example);
  };
  $("accounts").innerHTML = matches.map(c => {
    const initials = c.name.split(" ").filter(s => s !== "&").map(s => s[0]).slice(0, 2).join("");
    return `<button class="account" data-id="${escape(c.id)}" aria-current="${selected === c.id}">
      <span class="initials" aria-hidden="true">${escape(initials)}</span>
      <span class="accountName">${escape(c.name)}<small>${escape(c.id)} · ${money(c.amount)}</small></span>
      ${tag(c.decision)}</button>`;
  }).join("") || '<p class="empty">No matching accounts</p>';
  showCase(matches.find(c => c.id === selected));
}

function systemCard(system, version) {
  const off = system.version !== version || system.state !== system.goal;
  return `<div class="sys${off ? " off" : ""}">
    <div class="system">${icon(system.icon, 23, system.color)}${system.name}</div>
    <div class="status">${escape(stage(system.state))}
      <span class="version">${system.version == null ? "—" : "v" + system.version}</span></div>
    <small>${system.area}</small>
  </div>`;
}

function showCase(c) {
  if (!c) {
    $("case").innerHTML = '<p class="empty">Clear the search or choose another action to see a handoff.</p>';
    return;
  }
  const source = {name: "Salesforce", icon: "sales", color: "#097caf", state: "closed won",
    goal: "closed won", version: c.version, area: "Source of truth"};
  const systems = [source, ...destinations(c)];
  const history = c.events.map(e => `<li>
      <time datetime="${escape(e.at)}">${clock(e.at)}</time><span></span>
      <strong>${escape(e.source)} <small>v${e.version}</small></strong><p>${escape(e.detail)}</p>
    </li>`).join("");
  const meta = [c.id, c.owner, c.region, money(c.amount)].map(v => `<span>${escape(v)}</span>`).join("");
  $("case").innerHTML = `<div class="row top">
      <div><div class="identity"><h2>${escape(c.name)}</h2>${tag(c.decision)}</div><div class="meta">${meta}</div></div>
      <div class="caseActions">
        <button class="btn" id="brief">${icon("brief")}Case brief</button>
        ${canInvestigate(c) ? `<button class="btn" id="investigate" aria-haspopup="dialog">
          ${icon("agent")}${runAgent ? "Investigate" : "Investigation"}</button>` : ""}
      </div>
    </div>
    <div class="systems">${systems.map(s => systemCard(s, c.version)).join("")}</div>
    <div class="action ${c.decision}">
      <div><h3>${escape(c.reason)}</h3><p>${escape(advice(c))}</p></div>
      ${c.repairable ? `<button class="btn primary" id="preview">Preview repair ${icon("arrow")}</button>` : ""}
      ${data.crm && c.id === data.crm.reads[0].case_id ? '<button class="btn" id="viewCRM">See CRM check</button>' : ""}
    </div>
    ${data.context?.results.some(r => r.id === c.id) ?
      '<div class="noteLink row"><span>Check onboarding timing separately. A repair only updates records.</span><button class="link" id="viewNotes">Read buyer notes</button></div>' : ""}
    <div class="row"><h3>Event history</h3><span class="cap">UTC</span></div>
    <ol class="timeline">${history}</ol>`;
  $("brief").onclick = () => brief(c, systems);
  if ($("investigate")) $("investigate").onclick = () => investigate(c);
  if (c.repairable) $("preview").onclick = () => preview(c);
  if ($("viewCRM")) $("viewCRM").onclick = () => showTab("crm");
  if ($("viewNotes")) $("viewNotes").onclick = () => {
    buyerNotes(c.id);
    showTab("notes");
    $("noteReading").focus();
  };
}

function modal(title, html, action = null, wide = false) {
  $("modalTitle").textContent = title;
  $("modal").classList.toggle("wide", wide);
  $("dialogBody").innerHTML = html;
  $("dialogFoot").innerHTML = `<button class="btn" id="dismiss">${action ? "Cancel" : "Close"}</button>`;
  $("dismiss").onclick = () => $("modal").close();
  if (action) {
    const button = document.createElement("button");
    button.textContent = "Approve in sandbox";
    button.className = "btn primary";
    button.onclick = () => { $("modal").close(); action(); };
    $("dialogFoot").append(button);
  }
  $("modal").showModal();
  $("modal").scrollTop = 0;
}

function brief(c, systems) {
  const lines = systems.map(s =>
    `${s.name} — ${stage(s.state)}${s.version == null ? "" : " v" + s.version}`);
  const text = [
    `[${c.id}] ${c.name} · ${headings[c.decision]}`,
    `Owner · ${c.owner} (${c.region})`, "", ...lines, "", c.reason, advice(c),
    ...(c.repairable ? [`Request approval to replay Salesforce v${c.version} to the affected systems.`] : [])
  ].join("\n");
  modal("Case brief", `<div class="brief">${escape(text)}</div>
    <p>This summary uses the current evidence. No message has been sent.</p>`);
}

function canInvestigate(c) {
  return c && (runAgent || data.agent?.reports?.[c.id]) && !c.events.some(e => e.source === "Guard");
}

const findingNames = {
  version_ahead: "Ahead of sale", status_conflict: "Status conflict", late_retry: "Older version last",
  stale: "Behind sale", missing: "No delivery", consistent: "Matches sale"
};

function reportBody(c, report) {
  const {id, as_of, status, route, title, summary, next_step, evidence, calls, limitations} = report;
  if (id !== c.id || as_of !== data.now || !["verified", "abstained"].includes(status) ||
      (status === "verified" && route !== c.decision)) {
    throw new Error("This result does not match the selected handoff. Refresh the queue and try again.");
  }
  const verified = status === "verified";
  const saleCheck = verified && evidence.find(f => f.source === "Tryton");
  const checks = verified && report.destinations?.map(d => `<div class="targetCheck">
    <strong>${escape(d.target)} · ${escape(findingNames[d.finding])}</strong>
    <p>${escape(d.detail)}</p><small>Evidence · ${d.refs.map(escape).join(", ")}</small>
  </div>`).join("");
  const facts = evidence.map(fact => `<li><span class="factRef">${escape(fact.ref)}</span>
    <strong>${escape(fact.source)}</strong><span>${escape(fact.text)}</span></li>`).join("");
  const trace = calls.map(call => `<li><code>${escape(call.tool)}</code> ${escape(call.target || "")}
    <div>${escape(call.result)}</div></li>`).join("");
  const seconds = (report.elapsed_ms / 1000).toLocaleString("en-US", {maximumFractionDigits: 2});
  return `<div class="runMeta">
      <span class="tag wait">${runAgent ? "Local run" : "Recorded run"}</span>
      <span>${escape(id)} · ${escape(clock(as_of))} UTC</span>
      <span>${escape(report.model)} · ${report.diagnosis_attempts === 1 ? "First attempt" : "Second attempt"} · ${seconds} s</span>
    </div>
    <div class="finding ${verified ? "clear" : "repair"}">
      <div class="row"><strong role="status">${verified ? "Evidence checked" : "Agent abstained"}</strong>
        <span>SQL route · ${labels[c.decision]}</span></div>
      <h3>${escape(title)}</h3>${checks ? "" : `<p>${escape(summary)}</p>`}
    </div>
    ${checks ? `<h3>Destination checks · Rules</h3><div class="targetGrid">${checks}</div>` : ""}
    ${checks && saleCheck ? `<p><strong>Tryton</strong> · ${escape(saleCheck.text)}</p>` : ""}
    <h3>Next step</h3><p>${escape(next_step)}</p>
    ${limitations.length ? `<h3>What remains uncertain</h3><ul>${limitations.map(l => `<li>${escape(l)}</li>`).join("")}</ul>` : ""}
    ${facts ? `<h3>Evidence</h3><ol class="facts">${facts}</ol>` : ""}
    <details class="callLog"><summary>MCP calls (${calls.length}) · Read-only</summary>
      ${trace ? `<ol>${trace}</ol>` : "<p>No tool results available.</p>"}
    </details>
    <small>${verified ? "The model chose one diagnosis. Rules checked each destination separately." : "No diagnosis passed validation."}
      SQL controls the action. The agent cannot approve repairs.</small>`;
}

async function investigate(c) {
  if (busy || !canInvestigate(c)) return;
  modal(`Investigation · ${c.name}`, `<div class="investigation" id="investigation">
    <p role="status">The local model is checking evidence through read-only MCP tools…</p></div>`, null, true);
  const panel = $("investigation");
  const controller = new AbortController();
  $("modal").addEventListener("close", () => controller.abort(), {once: true});
  // Closing a modal or choosing a different case invalidates an outstanding run.
  const current = () => panel.isConnected && $("modal").open && cases.includes(c) && selected === c.id;
  try {
    const report = runAgent
      ? await api("investigate", {id: c.id, version: c.version}, controller.signal)
      : data.agent.reports[c.id];
    if (current()) panel.innerHTML = reportBody(c, report);
  } catch (error) {
    if (!current()) return;
    const reason = error instanceof TypeError ? "No valid report was returned. Check the local service." : error.message;
    panel.innerHTML = `<p role="alert"><strong>Investigation unavailable.</strong> ${escape(reason)}</p>
      <p>The queue is unchanged. Close this window to inspect the event history.</p>`;
  }
}

function preview(c) {
  const changes = destinations(c).filter(s => s.version !== c.version);
  const rows = changes.map(s => `<tr><td>${s.name}</td>
    <td>${escape(stage(s.state))}${s.version == null ? "" : " v" + s.version}</td>
    <td><strong>${stage(s.goal)} v${c.version}</strong></td></tr>`).join("");
  modal("Review proposed repair", `<h3>${escape(c.name)} · ${escape(c.id)}</h3>
    <p>Replay the closed sale from Salesforce v${c.version}. Only the destinations below will change.</p>
    <div class="panel overflow"><table><thead><tr><th>Destination</th><th>Current</th><th>After replay</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    <p>Approval adds a local audit entry and checks the result again. No CRM will be contacted.</p>`,
    () => update(c));
}

function notify(text) {
  clearTimeout(noticeTimer);
  $("notice").textContent = text;
  noticeTimer = setTimeout(() => { $("notice").textContent = ""; }, 4100);
}

async function api(path, payload, signal) {
  const options = payload ? {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)
  } : {};
  const response = await fetch("/api/" + path, {...options, signal});
  const body = await response.json();
  if (!response.ok) throw new Error(body.error);
  return body;
}

function unfilter(id) {
  filter = "";
  selected = id;
  $("search").value = "";
  summary();
  showAccounts();
  const active = $("accounts").querySelector('[aria-current="true"]');
  if (active) $("accounts").scrollTop = active.offsetTop - $("accounts").firstElementChild.offsetTop;
}

let busy = false;
async function update(c) {
  if (busy) return;
  busy = true;
  $("reset").disabled = true;
  try {
    if (live) {
      cases = c ? await api("review", {id: c.id, version: c.version}) : await api("reset", {});
    } else {
      cases = c ? cases.map(item => item.id === c.id ? data.repairs[c.id] : item) : data.cases;
    }
    unfilter(c ? c.id : cases[0]?.id);
    showTab("queue");
    notify(c ? `${c.name} is now in sync. Approval recorded.` : "Demo restored to the initial snapshot.");
  } catch (error) {
    notify(`Could not complete the action. ${error.message}`);
  } finally {
    busy = false;
    $("reset").disabled = false;
  }
}

function missedOrRetried(r) {
  return !r.correct || !r.first_correct || r.choices.length > 1 || r.route !== r.actual_route;
}

function holdoutCase(r) {
  const [tone, outcome] = r.status === "error" ? ["repair", "Error"]
    : r.status === "abstained" ? ["review", "Abstained"]
    : !r.correct ? ["repair", "Incorrect finding accepted"]
    : ["clear", r.choices.length > 1 ? "Correct after retry" : "Correct"];
  const finding = value => `<code>${escape(value)}</code>`;
  const routeMiss = r.route !== r.actual_route;
  return `<li${missedOrRetried(r) ? "" : ' class="firstPass"'}>
    <div class="identity">
      <h3>${escape(r.id)}</h3><span class="tag ${tone}">${outcome}</span>
      <small>MCP reads · ${escape(r.calls)} · ${escape(r.elapsed_ms)} ms</small>
    </div>
    ${r.comparison ? `<p><strong>${r.novel ? "New comparison" : "Comparison seen in development"}</strong>
      · ${escape(r.comparison)}</p>` : ""}
    <dl>
      <div><dt>Expected finding</dt><dd>${r.findings.map(finding).join(" or ")}</dd></div>
      <div><dt>Model choices</dt><dd>${r.choices.map(finding).join(" then ") || "None"}</dd></div>
      <div><dt>Accepted finding</dt><dd>${r.finding ? finding(r.finding) : "None"}</dd></div>
      ${"rules_finding" in r ? `<div><dt>Rules only</dt><dd>${r.rules_finding ? finding(r.rules_finding) : "None"}</dd></div>` : ""}
      <div><dt>SQL route</dt><dd class="${routeMiss ? "miss" : ""}">${labels[r.actual_route] || "Unavailable"}
        <small>Expected ${labels[r.route]}</small></dd></div>
    </dl>
    <p>${escape(r.why)}</p>
    ${data.destinationAudit.reports[r.id] ? `<button class="link" data-drill="${escape(r.id)}">Review both destinations</button>` : ""}
    ${r.reads?.length ? `<small>Agent reads · ${r.reads.map(escape).join(" → ")}</small>` : ""}
  </li>`;
}

function agentHoldout({metrics: m, results}) {
  const flaggedCount = results.filter(missedOrRetried).length;
  const time = ms => ms >= 1000 ? (ms / 1000).toFixed(3) + " s" : ms + " ms";
  return `<article class="panel holdout" aria-labelledby="holdoutTitle">
    <div class="identity"><h2 id="holdoutTitle">Agent holdout</h2><span class="tag wait">Recorded local run</span></div>
    <p>The run used ${m.total} synthetic cases with labels frozen before testing. Production accuracy remains unmeasured.</p>
    <div class="holdoutGrid">
      <div class="holdoutTable">
        <table aria-label="Correct findings across all holdout cases, total MCP reads and median latency">
          <thead><tr><th scope="col">Method</th><th scope="col">First choice correct</th>
            <th scope="col">Final correct</th><th scope="col">MCP reads</th><th scope="col">Median time</th></tr></thead>
          <tbody>
            <tr><th scope="row">Qwen2.5 1.5B</th><td>${m.first_correct} / ${m.total}</td>
              <td><strong>${m.correct} / ${m.total}</strong></td><td>${m.agent_calls}</td>
              <td>${time(m.median_ms)}</td></tr>
            <tr><th scope="row">Rules · both streams</th><td>No model</td>
              <td><strong>${m.rules_correct} / ${m.total}</strong></td><td>${m.rules_calls}</td>
              <td>${time(m.rules_median_ms)}</td></tr>
            <tr><th scope="row">Rules · required reads</th><td>No model</td>
              <td><strong>${m.minimal_correct} / ${m.total}</strong></td><td>${m.minimal_calls}</td>
              <td>Not timed</td></tr>
          </tbody>
        </table>
        <p>The last row is a follow-up on the same cases. It reads only the streams required by the validator. Times exclude startup.</p>
      </div>
      <div class="holdoutOutcomes">
        <h3>Agent findings after validation</h3>
        <dl>
          <div><dt>Corrected on retry</dt><dd>${m.retried ? `${m.recovered} / ${m.retried}` : "No retries"}</dd></div>
          <div><dt>Incorrectly accepted</dt><dd>${m.verified - m.correct}</dd></div>
          <div><dt>Abstentions</dt><dd>${m.abstained}</dd></div>
          <div><dt>Errors</dt><dd>${m.errors}</dd></div>
        </dl>
        <p>The validator allows one retry after an unsupported choice.</p>
      </div>
    </div>
    <p>In the ${m.novel_total} cases with new comparison text, the model got <strong>${m.novel_first_correct} right on the first try</strong> and ${m.novel_correct} after validation and retries.</p>
    <p>SQL decides the action independently. Its routes matched <strong>${m.route_correct} of ${m.total}</strong> reference decisions in this holdout.</p>
    <details class="holdoutCases">
      <summary>Inspect holdout cases (${m.total})</summary>
      <input type="checkbox" id="onlyFlagged"${flaggedCount ? " checked" : " disabled"}>
      <label for="onlyFlagged">Only misses and retries (${flaggedCount})</label>
      <ul>${results.map(holdoutCase).join("")}</ul>
    </details>
  </article>`;
}

function coveragePanel({metrics: m}) {
  return `<article class="panel coverage">
    <div>
      <div class="identity"><h2>Can one finding explain the sale?</h2><span class="tag review">Retrospective</span></div>
      <p>${m.both_affected} of ${m.cases} sales had issues in both systems. In ${m.distinct_issues}, the issues were different.</p>
      <div class="coverageBars">
        ${[["Model · one label", m.agent_label_hits], ["Rules · one label", m.rules_label_hits],
           ["Rules · per destination", m.check_hits]].map(([name, hits]) =>
          `<div><span>${name}</span><progress max="${m.affected}" value="${hits}" aria-label="${name}"></progress>
          <b>${hits} / ${m.affected}</b></div>`).join("")}
      </div>
      <small>Each bar counts affected destinations. A single label gets credit everywhere it fits, even if it does not name the system.</small>
    </div>
    <div class="exercise">
      <small>REVIEW DRILL &nbsp; / &nbsp; HG-136</small>
      <h3>Two records, one sale</h3>
      <p>Read the deliveries in order. Decide what happened in each system before revealing the checks.</p>
      <button class="btn" data-drill="HG-136">Try the case ${icon("arrow", 15)}</button>
    </div>
  </article>
  <section class="panel drill" id="drill" aria-label="Destination review" hidden></section>`;
}

function reviewDrill(id) {
  const area = $("drill");
  const reports = data.destinationAudit.reports;
  const ids = Object.keys(reports).filter(key => reports[key]);
  const record = reports[id];
  if (!record) return;
  const source = data.agentEvaluation.results.find(row => row.id === id);
  const options = Object.entries(findingNames).map(([k, v]) => `<option value="${k}">${v}</option>`).join("");
  function destination(target, expected) {
    const deliveries = record.events[target].map(e => `<li>
      <time>${escape(e.at.slice(11,19))}</time><b>v${escape(e.version)}</b><span>${escape(e.stage)}</span>
    </li>`).join("");
    return `<div class="targetCheck">
      <h3>${target}</h3><small>Expected · ${expected} v${record.sale}</small>
      <ol>${deliveries || "<li>No delivery by cutoff</li>"}</ol>
      <label>Your finding for ${target}<select required name="${target}">
        <option value="">Choose a finding…</option>${options}</select></label>
      <div class="answer" hidden></div>
    </div>`;
  }
  area.innerHTML = `<div class="row">
      <h2 tabindex="-1" id="drillTitle">Review ${escape(id)}</h2>
      <select aria-label="Practice case" id="selectDrill">${ids.map(key =>
        `<option${key === id ? " selected" : ""}>${escape(key)}</option>`).join("")}</select>
      <button class="link" id="exitDrill">Close drill</button>
    </div>
    <p>Salesforce · Closed won <b>v${record.sale}</b> at ${escape(record.sold.slice(11,19))} UTC.
      Deliveries through ${escape(data.now.slice(11,19))} UTC appear in arrival order.</p>
    <details><summary>How to classify a destination</summary>
      <p>No delivery means the record is missing. Otherwise, use the highest version. First check if it exceeds the sale,
      then whether its statuses disagree, then whether an older version arrived last. If none apply, check for a version
      behind the sale, then for an unexpected status at the sale version. A matching delivery passes.</p>
    </details>
    <form id="reviewForm">
      <div class="targetGrid">${destination("HubSpot","customer")}${destination("ChurnZero","active")}</div>
      <div id="drillActions" class="identity"><button class="btn primary">Check my review</button>
        <button type="button" class="link" id="revealDrill">Reveal without scoring</button></div>
    </form>
    <div id="drillResult" tabindex="-1" hidden></div>`;
  area.hidden = false;
  $("selectDrill").onchange = e => reviewDrill(e.target.value);
  $("exitDrill").onclick = () => {
    area.hidden = true;
    $("evaluation").querySelector(".exercise button").focus();
  };
  function reveal(scored) {
    let correct = 0;
    for (const d of record.destinations) {
      const input = $("reviewForm").elements.namedItem(d.target);
      input.disabled = true;
      const right = input.value === d.finding;
      if (right) correct++;
      const answer = input.closest(".targetCheck").querySelector(".answer");
      answer.hidden = false;
      answer.innerHTML = `<strong>${scored ? (right ? "Correct" : "Recheck") + " · " : ""}${escape(findingNames[d.finding])}</strong>
        <p>${escape(d.detail)}</p>`;
    }
    $("drillActions").hidden = true;
    const result = $("drillResult");
    result.hidden = false;
    result.innerHTML = `<div class="identity"><h3>${scored ? correct + " of 2 match the checks" : "Checks revealed"}</h3>
        ${tag(record.route)}</div>
      <p>${escape(record.next_step)}</p>
      <p>Recorded model choice · <strong>${escape(findingNames[source.finding])}</strong>.
        The two checks above come from rules applied to the same evidence.</p>
      <button class="btn" id="nextDrill">Next case ${icon("arrow", 15)}</button>`;
    $("nextDrill").onclick = () => reviewDrill(ids[(ids.indexOf(id) + 1) % ids.length]);
    result.focus({preventScroll:true});
    result.scrollIntoView({block:"nearest"});
  }
  $("reviewForm").onsubmit = e => { e.preventDefault(); reveal(true); };
  $("revealDrill").onclick = () => reveal(false);
  $("drillTitle").focus({preventScroll:true});
  area.scrollIntoView({block:"start"});
}

function evaluation() {
  const e = data.evaluation;
  const {baseline, policy} = e.repairs;
  const rows = e.results.map(r => {
    const inQueue = cases.some(item => item.id === r.id && item.name === r.name);
    const account = inQueue
      ? `<button class="link" data-inspect="${escape(r.id)}">${escape(r.name)}</button>`
      : escape(r.name);
    return `<tr><td>${account}<br><small>${escape(r.id)}</small></td>
      <td>${labels[r.expected]}</td>
      <td class="${(r.baseline === "repair") !== (r.expected === "repair") ? "miss" : ""}">${r.baseline === "repair" ? "Propose" : "Withhold"}</td>
      <td>${tag(r.actual)}</td><td>${escape(r.why)}</td></tr>`;
  }).join("");
  $("evaluation").innerHTML = `${data.agentEvaluation ? coveragePanel(data.destinationAudit) +
    agentHoldout(data.agentEvaluation) + "<h2>SQL policy regression cases</h2>" : ""}
    <div class="metrics">
      <div class="metric"><span>Repairs proposed</span><b>${baseline.proposed} → ${policy.proposed}</b></div>
      <div class="metric good"><span>Incorrect proposals</span><b>${baseline.incorrect} → ${policy.incorrect}</b></div>
      <div class="metric"><span>Eligible repairs missed</span><b>${baseline.missed} → ${policy.missed}</b></div>
    </div>
    <p class="metricNote"><strong>Status only → SQL policy.</strong> Both are scored on whether to propose a repair.
      The policy also routes cases to review, wait or clear. Its full routing matches ${e.correct} of ${e.total} reference decisions.</p>
    <div class="panel overflow"><table>
      <thead><tr><th>Account</th><th>Expected</th><th>Status only</th><th>SQL route</th><th>Why this case matters</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    <p class="metricNote">These are hand-labeled regression cases. They do not estimate production accuracy or financial impact.</p>`;
}

function crmCheck() {
  const {reads, fresh} = data.crm;
  const id = reads[0].case_id;
  const c = data.cases.find(item => item.id === id);
  if (!c) return;
  $("crmTab").hidden = false;
  const actions = {
    lead: ["Create lead", "A lead exists. The sales team has yet to qualify it."],
    opportunity: ["Qualify opportunity", "The team qualified the lead. No sale has been confirmed."],
    converted: ["Issue quote", "Conversion created a sales record. The order is still a quote."],
    won: ["Confirm sale", "The stored opportunity now supports the closed sale in the source history."],
    lost: ["Opportunity lost", "Tryton marks this opportunity as lost."],
    cancelled: ["Opportunity cancelled", "Tryton marks this opportunity as cancelled."]
  };
  const steps = reads.map((r, i) => `<button class="crmStep" data-step="${i}" aria-pressed="false">
    <span class="initials">${String(i + 1).padStart(2, "0")}</span><span>${actions[r.observed][0]}</span>
    <span class="tag ${r.result === "match" ? "clear" : "repair"}">${stage(r.result)}</span></button>`).join("");
  $("crm").innerHTML = `<article class="panel crmPanel">
    <div class="row top">
      <div><div class="identity"><h2>${escape(c.name)}</h2><span class="tag wait">Tryton</span></div>
        <div class="meta">${escape(id)} · Synthetic opportunity · ${money(c.amount)}</div></div>
      <button class="btn" id="openHistory">View handoff ${icon("arrow")}</button>
    </div>
    <div class="crmSplit">
      <div><h3>Sales workflow</h3>
        <div class="steps" id="steps">${steps}</div>
      </div>
      <div class="crmResult" id="crmResult" aria-live="polite"></div>
    </div>
    <div class="action review"><div id="crmFollowUp"></div>${tag("review")}</div>
    <div class="row"><small>${fresh ? "Queried at startup" : "Recorded run"} · ${reads.length} local ${reads.length === 1 ? "read" : "reads"} via Proteus · No external writes</small>
      <button class="link" id="rawCRM">View evidence</button></div>
  </article>`;
  function inspect(step) {
    const r = reads[step];
    for (const button of $("steps").children) button.setAttribute("aria-pressed", Number(button.dataset.step) === step);
    $("crmResult").innerHTML = `<span class="cap">Read ${step + 1} of ${reads.length} · ${escape(r.field)}</span>
      <div class="crmPair">
        <div><small>Expected from sale</small><strong>${stage(r.expected)}</strong></div>
        <div><small>Read from CRM</small><strong>${stage(r.observed)}</strong></div>
      </div>
      <p>${actions[r.observed][1]}</p>`;
    if (step < reads.length - 1) {
      $("crmFollowUp").innerHTML = "<h3>Historical observation</h3><p>Check the final read to see how the opportunity ended. Replay remains blocked.</p>";
    } else if (r.observed === "won") {
      $("crmFollowUp").innerHTML = "<h3>Marketing still needs verification</h3><p>The final Tryton read confirms the sale. An older prospect update arrived last in the HubSpot log. Verify the saved contact before clearing this handoff.</p>";
    } else {
      $("crmFollowUp").innerHTML = `<h3>Sales needs verification</h3><p>The last Tryton stage was ${escape(r.observed)}. Reconcile this with Salesforce before reviewing the HubSpot contact. Keep replay blocked.</p>`;
    }
  }
  $("steps").onclick = e => {
    const button = e.target.closest("[data-step]");
    if (button) inspect(Number(button.dataset.step));
  };
  $("rawCRM").onclick = () => modal("Tryton evidence",
    `<p>${fresh ? "Collected when this server started." : "Recorded during a local Tryton run."}
      The independent reader looks up the same opportunity after each change.</p>
    <pre>${escape(JSON.stringify(reads, null, 2))}</pre>`);
  $("openHistory").onclick = () => {
    showTab("queue");
    unfilter(id);
    $("case").focus();
  };
  inspect(reads.length - 1);
}

function buyerNotes(id) {
  const {metrics: m, results, as_of} = data.context;
  const chosen = results.find(r => r.id === id) || results[0];
  const text = {start: "Start", hold: "Postpone", abstain: "Ask owner", unknown: "Unclear"};
  const tone = {start: "clear", hold: "review", abstain: "wait"};
  const reading = value => `<span class="tag ${tone[value]}">${text[value]}</span>`;
  const notes = chosen.notes.map(n => `<div class="message ${n.state}">
      <div class="row"><strong>${escape(n.id)} · ${escape(n.source)}</strong>
        <time datetime="${escape(n.at)}">${escape(n.at.slice(0,10))} · ${clock(n.at)} UTC</time></div>
      <blockquote>${escape(n.text)}</blockquote>
      <small>${n.choice ? `Model · ${text[n.choice]} &nbsp; / &nbsp; Keywords · ${text[n.keyword]}` :
        n.state === "superseded" ? "Replaced by a later message. Excluded from inference." :
        "Quarantined before inference. Potential model instructions."}</small></div>`).join("");
  $("notesTab").hidden = false;
  $("notes").innerHTML = `<div class="workspace">
    <aside class="panel"><div class="sideHead"><h2>Onboarding requests</h2>
      <p class="meta">${m.total} synthetic accounts · ${clock(as_of)} UTC</p></div>
      <div class="noteAccounts">${results.map(r => `<button class="account" data-note="${escape(r.id)}"
        aria-current="${r.id === chosen.id}"><span>${escape(r.name)}<small>${escape(r.id)}${r.correct ? "" : " · Model error"}</small></span>
        ${reading(r.finding)}</button>`).join("")}</div></aside>
    <article class="panel" id="noteReading" tabindex="-1">
      <div class="row"><div class="identity"><h2>${escape(chosen.name)}</h2>${reading(chosen.finding)}</div>
        <button id="backToSale" class="link">View handoff</button></div>
      <div class="meta">${escape(chosen.id)} · Recorded Qwen2.5 1.5B run · Read-only MCP</div>
      <div class="action ${tone[chosen.finding]}"><div><h3>Suggested timing ${chosen.citations.length ? "· " + chosen.citations.map(escape).join(", ") : ""}</h3>
        <p>${escape(chosen.reason)}</p></div></div>
      ${notes}
      <details class="reference" ${chosen.correct ? "" : "open"}>
        <summary>${chosen.correct ? "Check against the reference" : "Model error · See why"}</summary>
        <p><strong>Expected · ${text[chosen.expected]}</strong> &nbsp; / &nbsp; Keyword rule · ${text[chosen.baseline]}</p>
        <p>${escape(chosen.why)}</p>
      </details>
      <div class="noteTotals"><h3>Timing and citations · ${m.total} development examples</h3>
        <p>Model ${m.correct}/${m.total} · Keywords ${m.baseline_correct}/${m.total}. Both can defer to the owner. No recommendation changes a record or sends a message.</p></div>
    </article></div>`;
  for (const button of $("notes").querySelectorAll("[data-note]")) {
    button.onclick = () => {
      buyerNotes(button.dataset.note);
      $("noteReading").focus();
    };
  }
  $("backToSale").onclick = () => {
    showTab("queue");
    unfilter(chosen.id);
    $("case").focus();
  };
}

function showTab(name) {
  const tabs = {
    queue: ["Customer handoffs", "Check that each closed sale reached marketing and customer success.", "queueTab"],
    notes: ["Buyer notes", "Did the buyer ask to move the kickoff? Review the evidence before contacting them.", "notesTab"],
    evaluation: [data.agentEvaluation ? "Evaluation" : "Policy evaluation",
      "Approvals and custom queues do not change these frozen results.", "evalTab"],
    crm: ["CRM verification", data.crm?.fresh
      ? "Fresh local Tryton run at startup. Compare the latest opportunity stage with the Salesforce sale."
      : "Recorded local Tryton run. Compare each opportunity stage with the Salesforce sale.", "crmTab"]
  };
  for (const [key, [, , button]] of Object.entries(tabs)) {
    $(key).hidden = key !== name;
    $(button).setAttribute("aria-pressed", key === name);
  }
  $("tools").hidden = name !== "queue";
  $("heading").textContent = tabs[name][0];
  $("subtitle").textContent = tabs[name][1];
}

function wire() {
  $("agentExample").innerHTML = `${icon("agent")}${runAgent ? "Investigate HG-009" : "Agent investigation · HG-009"}${icon("arrow", 15)}`;
  $("help").insertAdjacentHTML("afterbegin", icon("help"));
  $("reset").insertAdjacentHTML("afterbegin", icon("reset"));
  $("searchLabel").insertAdjacentHTML("afterbegin", icon("search"));
  const date = new Date(data.now).toLocaleDateString("en-US", {
    timeZone: "UTC", year: "numeric", month: "short", day: "numeric"
  });
  $("stamp").textContent = `${date} · ${clock(data.now)} UTC`;
  $("mode").textContent = live ? "Local demo" : "Offline demo";
  $("reset").onclick = () => update(null);
  $("close").onclick = () => $("modal").close();
  $("sql").onclick = () => modal("Reconciliation SQL",
    `<p>SQLite · Snapshot cutoff ${escape(data.now)}</p><pre>${escape(data.sql)}</pre>`, null, true);
  $("help").onclick = () => modal("How it works", `
    <p>Start with Cedar Labs. Sales closed the deal, yet marketing still has the account in its prospect segment.</p>
    <h3>1. Compare the evidence</h3>
    <p>Each delivery carries a sale version. A late retry can have a recent timestamp and an old version.</p>
    <h3>2. Choose the next action</h3>
    <p>Wait up to 15 minutes for missing or stale deliveries. Review newer or conflicting records.
      If an older version arrives last, verify the stored state before acting.</p>
    <h3>3. Preview before approving</h3>
    <p>Approve an eligible repair and inspect the new events. Check Evaluation for cases where status alone is misleading.</p>
    ${data.crm ? "<h3>4. Inspect a CRM record</h3><p>Open CRM check and compare the quote with the confirmed sale. The Tryton check covers sales. Marketing requires its own verification.</p>" : ""}
    ${data.agent ? `<h3>Follow the investigation</h3><p>Open HG-009 from the shortcut above the accounts. ${runAgent
      ? "Investigate asks the local model to inspect the original case through read-only MCP tools."
      : "Investigation opens a recorded agent run. Expand MCP calls to see the tools and results."}
      Cases with simulated repairs must be reset before inspection.</p>` : ""}
    <p>The clock is fixed. All accounts and deal values are fictional. Reset demo restores all cases.</p>`);
  $("queueTab").onclick = () => showTab("queue");
  $("evalTab").onclick = () => showTab("evaluation");
  $("crmTab").onclick = () => showTab("crm");
  $("notesTab").onclick = () => showTab("notes");
  $("search").oninput = showAccounts;
  $("showAll").onclick = () => unfilter(cases[0]?.id);
  $("summary").onclick = e => {
    const key = e.target.closest("[data-filter]")?.dataset.filter;
    if (!key) return;
    filter = filter === key ? "" : key;
    $("search").value = "";
    $("accounts").scrollTop = 0;
    summary();
    showAccounts();
    $("summary").querySelector(`[data-filter="${key}"]`).focus({preventScroll: true});
  };
  $("accounts").onclick = e => {
    const id = e.target.closest("[data-id]")?.dataset.id;
    if (!id) return;
    selected = id;
    for (const item of $("accounts").children) item.setAttribute("aria-current", item.dataset.id === id);
    showCase(cases.find(c => c.id === id));
    if (matchMedia("(max-width:820px)").matches) $("case").scrollIntoView({block: "start"});
  };
  $("evaluation").onclick = e => {
    const practice = e.target.closest("[data-drill]");
    if (practice) return reviewDrill(practice.dataset.drill);
    const id = e.target.closest("[data-inspect]")?.dataset.inspect;
    if (!id) return;
    showTab("queue");
    unfilter(id);
    $("case").focus();
    $("case").scrollIntoView({block: "nearest"});
  };
}

async function start() {
  if (live) {
    try {
      cases = await api("cases");
    } catch {
      $("subtitle").textContent = "Could not load the local API. Restart the server and refresh.";
      $("queue").hidden = true;
      return;
    }
  }
  wire();
  summary();
  showAccounts();
  evaluation();
  if (data.crm) crmCheck();
  if (data.context) buyerNotes();
  showTab(data.crm?.fresh ? "crm" : "queue");
}
start();
