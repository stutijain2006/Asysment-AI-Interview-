"use strict";
// Everything from the server (resumes, code, commit messages, answers) is put on the page as text, never as HTML.

const main = document.getElementById("main");
const AREAS = { ownership: "Ownership", understanding: "Understanding", design_reasoning: "Design reasoning", job_fit: "Job fit" };
const LEVELS = ["", "What it does", "How it works", "Why it was done", "How to extend it"];
const MODES = { copilot: "Copilot mode", ai_only: "AI-only mode" };
const WHO = { fluent: "Prepared answers, fluent", nervous: "Prepared answers, short and nervous", assisted: "Prepared answers, by someone who only read the code" };
const JUDGES = { model: "Answers judged by the AI model", keywords: "Answers judged by word matching, not the AI model (no usable GPU)", both: "The AI model was too slow here, so later answers were judged by word matching" };

function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "value") el.value = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) if (kid !== null && kid !== undefined && kid !== false) el.append(kid);
  return el;
}

async function api(path, body) {
  let res;
  try {
    res = await fetch("/api/" + path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch { throw new Error("The program behind this page has stopped. Start it again in the terminal with: python -m web"); }
  const out = await res.json();
  if (!res.ok) throw new Error(out.error || "The request failed.");
  return out;
}

const person = id => (id || "").replace(/^candidate_/, "Candidate ").replace(/^own_(\d+)/, "Test candidate $1").replace(/_/g, " ");
const cap = t => t ? t[0].toUpperCase() + t.slice(1) : "";
const secs = s => s === undefined || s === null ? "" : s < 0.1 ? "under 0.1 s" : s.toFixed(1) + " s";
const verdictClass = v => v === "Author" ? "good" : v === "Not Author" ? "bad" : "open";
const failure = err => h("p", { class: "note bad wrap", role: "alert" }, err.message || String(err));

// ---- evidence ----

const source = document.getElementById("source");
document.getElementById("source-close").onclick = () => source.close();
source.addEventListener("click", e => { if (e.target === source) source.close(); });

function evidenceName(e) {
  if (e.type === "code") return e.path.split("/").pop() + ":" + e.start_line + (e.end_line > e.start_line ? "-" + e.end_line : "");
  if (e.type === "commit") return "commit " + e.commit.slice(0, 7);
  if (e.type === "answer") return "answer " + e.turn;
  return { resume: "resume", job_description: "job description", build: "build of " + e.repo }[e.type] || e.type;
}

async function openEvidence(run, e) {
  const body = document.getElementById("source-body");
  document.getElementById("source-title").textContent = evidenceName(e);
  body.replaceChildren(h("p", { class: "busy" }, "Opening"));
  if (!source.open) source.showModal();
  try {
    const out = await api("evidence", { run, evidence: e });
    document.getElementById("source-title").textContent = out.title;
    const prose = !["code", "commit"].includes(e.type);
    body.replaceChildren(
      out.question ? h("p", { class: "soft" }, out.question) : "",
      out.note ? h("p", { class: "soft" }, out.note) : "",
      h("div", { class: "lines" + (prose ? " text" : "") }, out.rows.map(r => h("div", { class: (r.hit ? "hit" : "") + (out.diff && /^\+(?!\+\+)/.test(r.text) ? " add" : out.diff && /^-(?!--)/.test(r.text) ? " del" : "") },
        h("b", {}, r.n === null ? "" : String(r.n)), h("span", {}, r.text || " ")))));
    const hit = body.querySelector(".hit");
    if (hit) hit.scrollIntoView({ block: "center" }); else body.scrollTop = 0;
  } catch (err) { body.replaceChildren(failure(err)); }
}

function evidence(run, list, most = 5) {
  if (!list || !list.length) return null;
  const box = h("div", { class: "ev" });
  const button = e => h("button", { type: "button", title: e.path || e.quote || e.commit || "", onclick: () => openEvidence(run, e) }, evidenceName(e));
  box.append(...list.slice(0, most).map(button));
  if (list.length > most) box.append(h("button", { type: "button", class: "more", onclick: ev => ev.target.replaceWith(...list.slice(most).map(button)) }, (list.length - most) + " more"));
  return box;
}

function meter(level, none = "No level") {
  return h("span", { class: "meter" }, h("span", { class: "cells", "aria-hidden": "true" }, [1, 2, 3, 4].map(n => h("i", { class: level >= n ? "on" : "" }))),
    h("span", { class: level ? "" : "soft" }, level ? "Level " + level + ": " + LEVELS[level].toLowerCase() : none));
}

// ---- home ----

let leave = null;           // stops the polling of the page that is being left
let choice = { mode: "copilot", job: "own", auto: "" };

async function home() {
  const data = await api("home");
  const picked = new Set();
  const cands = data.candidates.filter(c => !c.problems.length);
  const find = () => cands.find(c => c.group + "/" + c.id === choice.candidate);
  if (!find()) choice.candidate = cands.length ? cands[0].group + "/" + cands[0].id : null;
  const problem = h("div", {});
  const start = h("button", { class: "main", onclick: async () => {
    start.disabled = true;
    const c = find();
    try { location.hash = "#/i/" + (await api("begin", { candidate: c.id, group: c.group, mode: choice.mode, job: choice.job, auto: choice.auto || null })).id; }
    catch (err) { problem.replaceChildren(failure(err)); start.disabled = false; }
  } }, "Start interview");
  const who = h("select", { onchange: e => { choice.auto = e.target.value; } });
  const fillWho = () => {
    const has = find() && find().written;
    if (!has) choice.auto = "";
    who.replaceChildren(h("option", { value: "" }, "I type the answers"), ...(has ? Object.entries(WHO).map(([k, v]) => h("option", { value: k }, v)) : []));
    who.value = choice.auto;
  };
  fillWho();
  const select = (key, options) => { const s = h("select", { onchange: e => { choice[key] = e.target.value; } }, options.map(([v, t]) => h("option", { value: v }, t))); s.value = choice[key]; return s; };
  const groups = [...new Set(cands.map(c => c.group))];
  const pick = c => h("label", { class: "pick" }, h("input", { type: "radio", name: "candidate", checked: choice.candidate === c.group + "/" + c.id, onchange: () => { choice.candidate = c.group + "/" + c.id; fillWho(); } }),
    h("b", {}, person(c.id)), h("div", { class: "small" }, c.job || "No job title"), h("div", { class: "small soft wrap" }, c.repos.join(", ")));

  const rankProblem = h("div", {});
  const rankButton = h("button", { disabled: true, onclick: async () => {
    rankButton.disabled = true;
    try { const out = await api("rank", { runs: [...picked] }); location.hash = "#/rank/" + out.id; }
    catch (err) { rankProblem.replaceChildren(failure(err)); rankButton.disabled = false; }
  } }, "Rank the selected");
  const runs = data.runs.map(r => h("tr", {},
    h("td", {}, h("input", { type: "checkbox", "aria-label": "Select " + person(r.candidate) + " for ranking", onchange: e => { e.target.checked ? picked.add(r.id) : picked.delete(r.id); rankButton.disabled = picked.size < 2; } })),
    h("td", {}, h("a", { href: "#/i/" + r.id }, person(r.candidate))), h("td", {}, r.job), h("td", {}, (MODES[r.mode] || "").replace(" mode", "")),
    h("td", { class: "num" }, String(r.asked)), h("td", { class: verdictClass(r.verdict) }, r.verdict),
    h("td", { class: "num soft" }, new Date(r.when * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }))));

  main.replaceChildren(
    data.live.length ? h("div", { class: "note row" }, "In progress:", data.live.map(i => h("a", { href: "#/i/" + i.id }, person(i.candidate) + ", question " + Math.min(i.turns + 1, 10)))) : "",
    h("section", { class: "panel" }, h("h1", {}, "New interview"),
      groups.map((g, i) => { const list = h("div", { class: "picks" }, cands.filter(c => c.group === g).map(pick)); return i === 0 ? list : h("details", { open: !!find() && find().group === g }, h("summary", {}, g), list); }),
      h("div", { class: "setup" },
        h("label", { class: "field" }, h("span", {}, "Mode"), select("mode", [["copilot", "Copilot: you are the interviewer"], ["ai_only", "AI-only: the system asks on its own"]])),
        h("label", { class: "field" }, h("span", {}, "Job description"), select("job", [["own", "The candidate's own"], ...(data.shared_job ? [["shared", "Shared, for ranking: " + data.shared_job]] : [])])),
        h("label", { class: "field" }, h("span", {}, "Candidate's answers"), who)),
      h("div", { class: "row" }, start, h("span", { class: "soft small" }, "Runs on " + data.system)), problem),
    h("section", { class: "panel" }, h("div", { class: "row apart" }, h("h2", {}, "Finished interviews"), rankButton),
      runs.length ? h("p", { class: "soft small" }, "To rank, select one interview per candidate, all for the same job description.") : null, rankProblem,
      runs.length ? h("div", { class: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, ["", "Candidate", "Job", "Mode", "Questions", "Verdict", "Finished"].map(t => h("th", {}, t)))), h("tbody", {}, runs)))
        : h("p", { class: "soft" }, "Interviews appear here when they end.")));
}

// ---- one interview ----

function briefView(s) {
  const b = s.brief;
  return [h("section", { class: "panel" }, h("h2", {}, "Summary"), h("p", {}, b.summary), evidence(s.id, b.summary_evidence)),
    b.projects.map(p => h("section", { class: "panel" },
      h("div", { class: "row apart" }, h("h2", {}, p.name), h("span", { class: "small " + (p.build_status === "success" ? "good" : p.build_status === "failure" ? "bad" : "soft") }, { success: "Builds", failure: "Build fails" }[p.build_status] || "Build unknown")),
      h("p", {}, p.overview), evidence(s.id, p.overview_evidence), h("p", {}, p.relevance),
      p.claims.length ? h("div", {}, h("h3", {}, "Resume claims"), h("ul", { class: "claims" }, p.claims.map(c => h("li", {}, h("span", { class: "tag " + ({ verified: "good", contradicted: "bad" }[c.status] || "open") }, { verified: "Verified", contradicted: "Contradicted" }[c.status] || "Can't verify"), h("div", {}, c.claim), c.note ? h("div", { class: "small soft wrap" }, cap(c.note)) : null, evidence(s.id, c.evidence, 4))))) : null,
      p.statements.length ? h("details", {}, h("summary", {}, "Facts from the code and history (" + p.statements.length + ")"), h("ul", { class: "claims" }, p.statements.map(f => h("li", {}, h("div", {}, f.text), evidence(s.id, f.evidence, 4))))) : null)),
    h("section", { class: "panel" }, h("h2", {}, "Planned questions"), h("ol", { class: "stack" }, b.plan.map(q => h("li", {}, h("div", {}, q.question || q.focus), h("div", { class: "small soft" }, AREAS[q.area] + (q.reason ? ". " + q.reason : ""))))))];
}

function turnView(s, t) {
  const f = t.feedback || {}, got = /^Level (\d)/.exec(f.assessment || "");
  return h("article", { class: "turn" }, h("div", { class: "n num" }, String(t.n)), h("div", {},
    h("div", { class: "q wrap" }, t.question),
    h("div", { class: "small soft" }, t.suggested ? (t.area ? AREAS[t.area] + ". " : "") + (t.reason || "") : "The interviewer's own question"),
    h("div", { class: "a wrap" }, t.answer || h("span", { class: "soft" }, "No answer")),
    h("div", { class: "f" }, h("div", { class: "row apart" }, meter(got ? +got[1] : 0), h("span", { class: "small soft num" }, secs(t.seconds))),
      h("p", { class: "wrap" }, f.assessment), evidence(s.id, f.evidence),
      f.follow_up ? h("p", { class: "wrap" }, h("b", {}, "Follow-up: "), f.follow_up) : null)));
}

function notesView(s) {
  const n = s.notes, part = (key, title, cls) => h("div", { class: "stack" }, h("h3", { class: cls }, title + " (" + (n ? n[key].length : 0) + ")"),
    n && n[key].length ? n[key].map(x => h("div", { class: "small wrap stack" }, h("div", {}, x.text), evidence(s.id, x.evidence, 3))) : null);
  const t = s.times, asked = s.turns.length;
  return [h("section", { class: "panel" }, h("div", { class: "row apart" }, h("h2", {}, "Questions"), h("span", { class: "num" }, asked + " of " + s.max_questions)),
      h("div", { class: "ticks", "aria-hidden": "true" }, Array.from({ length: s.max_questions }, (_, i) => h("i", { class: i < asked ? "done" : "" }))),
      h("div", { class: "small soft num" }, t.start ? "Preparation " + secs(t.start.max) + ". " : "", t.record ? "Slowest answer check " + secs(t.record.max) + "." : ""),
      s.judge ? h("div", { class: "small " + (s.judge === "model" ? "soft" : "open") }, JUDGES[s.judge]) : null),
    h("section", { class: "panel" }, h("h2", {}, "Live notes"), part("verified", "Verified", "good"), part("contradicted", "Contradicted", "bad"), part("unclear", "Still unclear", "open"))];
}

function reportView(s) {
  const r = s.report;
  if (!r) return [h("p", { class: "note" }, "The report appears when the interview ends.")];
  const c = s.check, limits = c ? c.limits : [];
  return [h("section", { class: "panel" }, h("div", { class: "verdict " + verdictClass(r.verdict) }, r.verdict), h("p", {}, r.summary), evidence(s.id, r.evidence)),
    h("section", { class: "panel" }, h("h2", {}, "Skill levels"), h("div", { class: "skills" }, ["ownership", "understanding", "design_reasoning"].map(a => { const k = r.skills[a] || {}; return h("div", { class: "stack" }, h("h3", {}, AREAS[a]), meter(k.level || 0, "Not shown"), k.reason ? h("div", { class: "small soft" }, cap(k.reason)) : null, evidence(s.id, k.evidence, 3)); }))),
    h("section", { class: "panel" }, h("h2", {}, "Projects"), h("ul", { class: "claims" }, r.projects.map(p => h("li", {}, h("span", { class: "tag " + verdictClass(p.verdict) }, p.verdict), h("h3", {}, p.name), p.reason ? h("div", {}, cap(p.reason)) : null, evidence(s.id, p.evidence))))),
    h("section", { class: "panel" }, h("h2", {}, "Job fit"), r.job_fit.length ? h("div", { class: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, ["Requirement", "Level", "Why", "Evidence"].map(x => h("th", {}, x)))), h("tbody", {}, r.job_fit.map(f => h("tr", {}, h("td", {}, f.requirement), h("td", {}, meter(f.level || 0, "Not shown")), h("td", { class: "small" }, cap(f.reason)), h("td", {}, evidence(s.id, f.evidence, 3))))))) : h("p", { class: "soft" }, "The job description lists no concrete requirement.")),
    r.heuristics.length ? h("section", { class: "panel" }, h("details", {}, h("summary", {}, "Rules and thresholds used (" + r.heuristics.length + ")"), h("div", { class: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, ["Rule", "Value here", "Threshold", "Result", "Where it comes from"].map(x => h("th", {}, x)))), h("tbody", {}, r.heuristics.map(x => h("tr", { class: "small" }, [x.name, x.raw_value, x.threshold, x.verdict, x.source].map(v => h("td", { class: "wrap" }, typeof v === "string" ? v : JSON.stringify(v)))))))))) : null,
    h("section", { class: "panel" }, h("h2", {}, "Checks and timing"),
      c ? h("p", { class: c.problems.length ? "bad" : "good" }, c.problems.length ? c.problems.length + " problems found by the harness" : "The harness found no problems in the format or the evidence.") : null,
      c && c.problems.length ? h("ul", {}, c.problems.map(p => h("li", { class: "small wrap" }, p.where + ": " + p.message))) : null,
      limits.length ? h("p", { class: "bad" }, "Time limit missed: " + limits.map(x => x.method + " took " + secs(x.seconds) + " (limit " + x.limit_seconds + " s)").join("; ")) : c ? h("p", {}, "No time limit was missed.") : null,
      h("div", { class: "scroll" }, h("table", { class: "num" }, h("thead", {}, h("tr", {}, ["Step", "Calls", "Average", "Slowest"].map(x => h("th", {}, x)))), h("tbody", {}, Object.entries(s.times).map(([m, t]) => h("tr", {}, h("td", {}, { start: "Preparation", suggest: "Suggest a question", asked: "Note the question", record: "Judge an answer", notes: "Notes", report: "Report" }[m] || m), h("td", {}, String(t.count)), h("td", {}, secs(t.total / t.count)), h("td", {}, secs(t.max))))))),
      h("p", { class: "small soft wrap" }, "Files: runs/" + s.id))];
}

function stepView(s, send) {
  const sug = s.suggestion || {}, q = sug.question, n = s.turns.length + 1;
  const busy = text => h("div", { class: "now" }, s.asked ? h("div", { class: "q wrap" }, s.asked) : null, s.pending ? h("div", { class: "wrap" }, s.pending) : null, h("p", { class: "busy soft" }, text));
  const end = h("button", { class: "quiet", onclick: () => send("end", {}) }, "End interview");
  if (s.step === "ask") {
    const own = h("textarea", { id: "own", "aria-label": "Your own question", placeholder: "Type your own question" });
    const askOwn = h("button", { disabled: true, onclick: () => send("ask", { question: own.value }) }, "Ask my question");
    own.addEventListener("input", () => { askOwn.disabled = !own.value.trim(); });
    return h("div", { class: "now" }, h("div", { class: "soft small" }, "Suggested question " + n),
      q ? [h("div", { class: "q wrap" }, q), h("div", { class: "small soft" }, (sug.area ? AREAS[sug.area] + ". " : "") + (sug.reason || "")), evidence(s.id, sug.evidence), h("div", { class: "row" }, h("button", { class: "main", onclick: () => send("ask", { question: "" }) }, "Ask this question"), end)]
        : [h("p", {}, sug.reason || "There is no further suggestion."), h("div", { class: "row" }, h("button", { class: "main", onclick: () => send("end", {}) }, "End and see the report"))],
      h("details", {}, h("summary", {}, "Ask something else instead"), h("div", { class: "stack" }, own, askOwn)));
  }
  if (s.step === "answer") {
    const box = h("textarea", { id: "answer", "aria-label": "Candidate's answer", placeholder: "The candidate's answer" });
    const go = () => send("answer", { answer: box.value });
    box.addEventListener("keydown", e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) go(); });
    const fill = async who => { try { const out = await api("example", { id: s.id, who }); if (out.answer) { box.value = out.answer; box.focus(); } else missing.hidden = false; } catch (err) { send.fail(err); } };
    const missing = h("p", { class: "small soft", hidden: true }, "No prepared answer was written for this question.");
    return h("div", { class: "now" }, h("div", { class: "soft small" }, "Question " + n), h("div", { class: "q wrap" }, s.asked), box,
      h("div", { class: "row" }, h("button", { class: "main", onclick: go }, "Send answer"), h("span", { class: "small soft" }, "Ctrl+Enter sends"), end),
      s.examples ? h("div", { class: "row small" }, h("span", { class: "soft" }, "Fill in a prepared answer:"), [["fluent", "Fluent"], ["nervous", "Short and nervous"], ["assisted", "Only read the code"]].map(([k, t]) => h("button", { class: "quiet", onclick: () => fill(k) }, t)), missing) : null);
  }
  if (s.step === "judging") return busy("Checking the answer against the code");
  if (s.step === "reporting") return busy("Writing the report");
  if (s.step === "thinking") return busy(s.asked ? "The prepared answer follows" : q ? "Asking question " + n : "Choosing the next question");
  if (s.step === "done") return h("p", { class: "note" }, s.turns.length >= s.max_questions ? "The interview reached " + s.max_questions + " questions." : s.suggestion && !s.suggestion.question ? s.suggestion.reason : "The interview was ended.");
  return null;
}

async function interview(id) {
  let tab = null, timer = null, gone = false, seen = {};
  const head = h("div", {}), tabs = h("div", { class: "tabs", role: "tablist" }), alert = h("div", {});
  const prep = h("div", {}), talk = h("div", { class: "talk" }), step = h("div", {}), side = h("aside", { class: "side stack" });
  const panes = { interview: h("div", { class: "two" }, h("div", { class: "talk" }, prep, talk, step), side), brief: h("div", { class: "stack" }), report: h("div", { class: "stack" }) };
  main.replaceChildren(head, alert, tabs, ...Object.values(panes));
  leave = () => { gone = true; clearTimeout(timer); };
  const fail = err => alert.replaceChildren(failure(err));
  const send = async (what, body) => {
    step.querySelectorAll("button").forEach(b => { b.disabled = true; });
    try { await api(what, { id, ...body }); alert.replaceChildren(); } catch (err) { fail(err); seen.step = null; }
    clearTimeout(timer); tick();
  };
  send.fail = fail;
  const show = name => { tab = name; for (const [k, el] of Object.entries(panes)) el.hidden = k !== name; tabs.querySelectorAll("button").forEach(b => b.setAttribute("aria-selected", String(b.dataset.tab === name))); };
  // a part is drawn again only when what it shows changed, so a half typed answer, a selection or an open list stays
  const draw = (name, key, el, make) => { const k = JSON.stringify(key); if (seen[name] === k) return false; seen[name] = k; el.replaceChildren(...[make()].flat(Infinity).filter(Boolean)); return true; };

  function paint(s) {
    draw("head", [s.live, s.mode, s.auto], head, () => h("div", { class: "row apart" }, h("div", {}, h("h1", {}, person(s.candidate)), h("div", { class: "soft" }, MODES[s.mode] + (s.auto ? ". " + WHO[s.auto] : ""))),
      s.live ? h("button", { class: "quiet", onclick: () => { if (confirm("Stop this interview without a report?")) send("stop", {}); } }, "Stop") : h("a", { href: "#/" }, "All interviews")));
    if (draw("tabs", [!!s.brief, !!s.report], tabs, () => [["interview", "Interview"], s.brief && ["brief", "Brief and plan"], s.report && ["report", "Report"]].filter(Boolean).map(([k, t]) => h("button", { type: "button", role: "tab", "data-tab": k, onclick: () => show(k) }, t))))
      show(s.report && (!tab || tab === "interview") ? "report" : tab || "interview");
    if (s.error) draw("error", s.error, alert, () => failure({ message: s.error }));
    draw("prep", [s.step === "preparing", Math.floor(s.step === "preparing" ? s.seconds : 0), s.log], prep, () => s.step !== "preparing" ? [] : h("div", { class: "now" }, h("p", { class: "busy" }, "Reading the resume, the code and the history: " + Math.floor(s.seconds) + " s"), h("p", { class: "small soft" }, "With the AI model on a computer without a GPU this takes one to two minutes."), h("div", { class: "log" }, s.log.join("\n"))));
    draw("brief", !!s.brief, panes.brief, () => s.brief ? briefView(s) : []);
    const before = talk.childElementCount;
    s.turns.slice(before).forEach(t => talk.append(turnView(s, t)));
    const stepped = draw("step", [s.step, s.suggestion, s.asked, s.pending, s.turns.length], step, () => stepView(s, send));
    draw("side", [s.notes, s.turns.length, s.times.start, s.judge, s.max_questions], side, () => s.brief ? notesView(s) : []);
    draw("report", [!!s.report, s.check], panes.report, () => reportView(s));
    if (stepped && s.live && tab === "interview") {
      const box = step.querySelector("#answer");
      if (box) box.focus({ preventScroll: true });
      if (s.turns.length) step.scrollIntoView({ block: "end", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    }
  }
  async function tick() {
    let s;
    try { s = await api("interview/" + id); } catch (err) { if (!gone) fail(err); return; }
    if (gone) return;
    paint(s);
    if (s.live) timer = setTimeout(tick, 600);
  }
  await tick();
}

// ---- ranking ----

async function ranking(id) {
  const out = await api("ranking/" + id);
  const run = out.runs;
  main.replaceChildren(h("div", { class: "row apart" }, h("h1", {}, "Ranking"), h("a", { href: "#/" }, "All interviews")),
    h("section", { class: "panel" }, h("ol", { class: "ranks" }, out.ranking.map((r, i) => h("li", {}, h("div", { class: "place num" }, String(i + 1)), h("div", { class: "stack" },
      h("div", { class: "row" }, h("h2", {}, run[r.candidate] ? h("a", { href: "#/i/" + run[r.candidate] }, person(r.candidate)) : person(r.candidate)), r.verdict ? h("span", { class: "tag " + verdictClass(r.verdict) }, r.verdict) : null),
      h("p", { class: "wrap" }, r.reason),
      r.position_if_author && r.position_if_author !== i + 1 ? h("p", { class: "open" }, "With authorship confirmed this would be position " + r.position_if_author + ".") : null)))),
      h("p", { class: "small soft" }, "Ranked in " + secs(out.seconds) + ". Files: runs/" + out.id)));
}

// ---- job description check and candidate search ----

async function job() {
  const text = h("textarea", { id: "job-text", class: "tall", placeholder: "Paste a job description" });
  const result = h("div", {}), found = h("div", {});
  let timer = null, gone = false;
  leave = () => { gone = true; clearTimeout(timer); };
  const list = (title, rows) => rows.length ? h("div", {}, h("h3", {}, title), h("ul", {}, rows.map(r => h("li", {}, r.quote.toLowerCase().startsWith(r.name.toLowerCase()) ? [h("b", {}, r.quote.slice(0, r.name.length)), r.quote.slice(r.name.length)] : [h("b", {}, r.name), ": " + r.quote])))) : null;
  const follow = async id => {
    let s;
    try { s = await api("search/" + id); } catch (err) { if (!gone) found.replaceChildren(failure(err)); return; }
    if (gone) return;
    if (s.running) { found.replaceChildren(h("section", { class: "panel" }, h("p", { class: "busy" }, "Searching GitHub and checking each account's code: " + s.seconds + " s"), h("div", { class: "log" }, s.log.join("\n")))); timer = setTimeout(() => follow(id), 1500); return; }
    const r = s.result;
    if (!r) { found.replaceChildren(h("section", { class: "panel" }, h("p", { class: "bad" }, "The search stopped before anyone was checked."), h("div", { class: "log" }, s.log.join("\n")))); return; }
    const card = c => h("li", {}, h("span", { class: "tag " + (c.verdict === "verified" ? "good" : "open") }, c.verdict === "verified" ? "Verified" : "Not verified"), h("div", { class: "stack" }, h("h3", {}, h("a", { href: c.profile, target: "_blank", rel: "noopener noreferrer" }, c.login)),
      h("div", {}, c.must_shown + " of " + c.must_total + " must-haves, " + c.nice_shown + " of " + c.nice_total + " nice-to-haves"),
      c.reasons.map(x => h("div", { class: "small soft" }, x)),
      c.shown.length ? h("ul", { class: "small" }, c.shown.map(x => h("li", { class: "wrap" }, x.name + ": ", x.links.length ? h("a", { href: x.links[0], target: "_blank", rel: "noopener noreferrer" }, x.found || "see the code") : x.found || "found", " in " + x.repo))) : null));
    found.replaceChildren(h("section", { class: "panel" }, h("h2", {}, "Candidates found"), r.stopped ? h("p", { class: "open" }, "Stopped early: " + r.stopped) : null, r.candidates.length ? h("ul", { class: "claims" }, r.candidates.map(card)) : h("p", {}, "No account fits these requirements.")));
  };
  // a refused ad: what it could ask for instead, from what it says; the draft goes into the box to be edited, never searched as is
  const advise = a => h("div", {}, h("h3", {}, "What it could ask for instead"),
    h("ul", {}, a.add.map(x => h("li", { class: "wrap" }, h("b", {}, x.kind === "must" ? "Must have: " : "Nice to have: "), x.line, h("div", { class: "small soft" }, x.why)))),
    a.vague_phrases.length ? h("ul", {}, a.vague_phrases.map(v => h("li", { class: "wrap" }, "\u201c" + v.phrase + "\u201d is too general: " + v.advice))) : null,
    a.left_to_interview.length ? h("p", { class: "small soft" }, "Code cannot show these, so they are left to the interview: " + a.left_to_interview.join(", ") + ".") : null,
    a.notes.map(n => h("p", { class: "small open" }, n)),
    h("div", { class: "row" }, h("button", { onclick: () => { text.value = a.draft; text.focus(); text.scrollIntoView(); } }, "Put this draft in the box to edit"),
      h("span", { class: "small soft" }, "Nothing is searched until you check it again.")));
  const check = async () => {
    found.replaceChildren();
    try {
      const r = await api("job", { text: text.value });
      const go = h("button", { class: "main", onclick: async () => { go.disabled = true; try { follow((await api("search", { text: text.value })).id); } catch (err) { found.replaceChildren(failure(err)); go.disabled = false; } } }, "Search GitHub for candidates");
      result.replaceChildren(h("section", { class: "panel" }, r.status === "refused" ? [h("h2", { class: "bad" }, "Too vague to search with"), h("ul", {}, r.reasons.map(x => h("li", {}, x)))] : [h("h2", { class: "good" }, "Clear enough: " + (r.title || "the job"))],
        r.advice ? advise(r.advice) : null,
        list("Must have", r.must), list("Nice to have", r.nice), list("Not checkable in code, left to the interview", r.not_checkable),
        r.status === "refused" ? null : h("div", { class: "row" }, go, h("span", { class: "small soft" }, "Uses the internet. Reads public profiles and code only and contacts no one."))));
    } catch (err) { result.replaceChildren(failure(err)); }
  };
  main.replaceChildren(h("section", { class: "panel" }, h("h1", {}, "Find candidates for a job"), h("p", { class: "soft" }, "Checks that the job description is concrete enough, then looks for public GitHub accounts whose own code shows the must-haves."), h("label", { class: "field" }, h("span", {}, "Job description"), text), h("button", { class: "main", onclick: check }, "Check the job description")), result, found);
}

// ---- pages ----

async function route() {
  if (leave) leave();
  leave = null;
  if (source.open) source.close();
  const path = location.hash.slice(2);
  const [page, run] = path.startsWith("i/") ? [interview, path.slice(2)] : path.startsWith("rank/") ? [ranking, path.slice(5)] : path === "job" ? [job] : [home];
  document.querySelectorAll("[data-nav]").forEach(a => { if ((a.dataset.nav === "job") === (page === job)) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
  scrollTo(0, 0);
  try { await page(run); } catch (err) { main.replaceChildren(failure(err), h("p", {}, h("a", { href: "#/" }, "All interviews"))); }
}
addEventListener("hashchange", route);
route();
