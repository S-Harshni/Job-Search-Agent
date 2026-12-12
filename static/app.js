"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const SOURCE_NAMES = { remotive: "Remotive", arbeitnow: "Arbeitnow", yc: "YC · Bright Data", sample: "Sample data" };
const state = { mode: "upload", file: null, running: false, t0: 0, timer: null, ycAvailable: false };

function el(tag, attrs = {}, text) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  return node;
}

/* ---------- status ---------- */
async function loadStatus() {
  const chip = $("#llm-chip");
  try {
    const res = await fetch("/api/status");
    const s = await res.json();
    chip.textContent = s.llm.enabled ? `LLM: ${s.llm.model}` : "LLM: off (deterministic)";
    chip.className = "chip " + (s.llm.enabled ? "on" : "off");
    chip.title = s.llm.enabled ? `Provider: ${s.llm.provider}` : "Set LLM_BASE_URL, LLM_API_KEY and LLM_MODEL to enable LLM summaries";
    for (const name of ["remotive", "arbeitnow", "yc"]) {
      const box = $(`input[name="src"][value="${name}"]`);
      if (!s.sources[name]) {
        box.checked = false;
        box.disabled = true;
        box.closest(".check").classList.add("disabled");
      }
    }
    state.ycAvailable = !!s.sources.yc;
    if (!s.sources.yc) $("#yc-note").textContent = `unavailable: ${s.yc_reason}`;
    else $("#yc-note").textContent = "via Bright Data MCP · slower";
  } catch {
    chip.textContent = "Server unreachable";
    chip.className = "chip off";
  }
}

/* ---------- tabs ---------- */
function setMode(mode) {
  state.mode = mode;
  for (const [id, m] of [["tab-upload", "upload"], ["tab-paste", "paste"]]) {
    const tab = $("#" + id);
    tab.setAttribute("aria-selected", String(m === mode));
    tab.tabIndex = m === mode ? 0 : -1;
  }
  $("#panel-upload").hidden = mode !== "upload";
  $("#panel-paste").hidden = mode !== "paste";
}
$$(".tabs button").forEach((btn) => {
  btn.addEventListener("click", () => setMode(btn.id === "tab-upload" ? "upload" : "paste"));
  btn.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      const next = state.mode === "upload" ? "paste" : "upload";
      setMode(next);
      $("#tab-" + next).focus();
    }
  });
});

/* ---------- file input ---------- */
const drop = $("#drop");
const fileInput = $("#file");
function setFile(file) {
  state.file = file || null;
  drop.classList.toggle("has-file", !!file);
  $("#drop-title").textContent = file ? `${file.name} · ${(file.size / 1024).toFixed(0)} KB` : "Drop a resume here or browse";
}
fileInput.addEventListener("change", () => setFile(fileInput.files[0]));
["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", (e) => { if (e.dataTransfer.files[0]) setFile(e.dataTransfer.files[0]); });
drop.tabIndex = 0;
drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.click(); } });

/* ---------- progress UI ---------- */
function resetProgress() {
  $$("#steps li").forEach((li) => li.removeAttribute("data-state"));
  $("#log").replaceChildren();
  $("#results").hidden = true;
  $("#demo-banner").hidden = true;
}
function log(text, cls = "ok") {
  const box = $("#log");
  const p = el("p", { class: cls });
  const secs = ((performance.now() - state.t0) / 1000).toFixed(1).padStart(4, " ");
  p.append(el("time", {}, `${secs}s`), document.createTextNode(text));
  box.append(p);
  box.scrollTop = box.scrollHeight;
}
function setStep(stage, status) {
  const li = $(`#steps li[data-stage="${stage}"]`);
  if (li && !(status === "warn" && li.dataset.state === "done")) li.dataset.state = status;
}
function startTimer() {
  state.t0 = performance.now();
  clearInterval(state.timer);
  state.timer = setInterval(() => { $("#timer").textContent = ((performance.now() - state.t0) / 1000).toFixed(1) + "s"; }, 100);
}
function stopTimer() { clearInterval(state.timer); }

function showError(msg) {
  const box = $("#form-error");
  box.textContent = msg;
  box.hidden = !msg;
}

/* ---------- rendering ---------- */
function renderSummary(text) {
  // Minimal, safe markdown: paragraphs and **bold**. Built with DOM nodes, never innerHTML.
  const root = $("#summary");
  root.replaceChildren();
  for (const para of text.split(/\n{2,}/)) {
    const p = el("p");
    para.split(/(\*\*[^*]+\*\*)/).forEach((part) => {
      if (/^\*\*[^*]+\*\*$/.test(part)) p.append(el("strong", {}, part.slice(2, -2)));
      else if (part) p.append(document.createTextNode(part.replace(/^[-*]\s+/gm, "• ")));
    });
    root.append(p);
  }
}

function renderProfile(profile) {
  $("#domain").textContent = profile.domain;
  $("#profile-meta").textContent = `${profile.words} words read · ${profile.skills.length} skills recognised from the taxonomy`;
  const ul = $("#skills");
  ul.replaceChildren();
  profile.skills.slice(0, 30).forEach((s) => {
    const li = el("li", {}, s);
    if (profile.skill_counts[s] > 1) li.append(el("b", {}, "×" + profile.skill_counts[s]));
    ul.append(li);
  });
  if (!profile.skills.length) ul.append(el("li", {}, "No taxonomy skills found"));
  const extra = $("#llm-skills");
  extra.replaceChildren(...profile.llm_skills.map((s) => el("li", {}, s)));
  $("#llm-skills-wrap").hidden = profile.llm_skills.length === 0;
}

function bar(label, value) {
  const row = el("div", { class: "bar" });
  const track = el("div", { class: "track" });
  const fill = el("div", { class: "fill" });
  fill.style.width = value === null ? "0%" : `${Math.round(value * 100)}%`;
  track.append(fill);
  row.append(el("span", {}, label), track, el("span", { class: "val" }, value === null ? "n/a" : `${Math.round(value * 100)}%`));
  return row;
}

function renderMatches(matches) {
  const list = $("#matches");
  list.replaceChildren();
  const tpl = $("#match-tpl");
  matches.forEach((m, i) => {
    const node = tpl.content.firstElementChild.cloneNode(true);
    const job = m.job;
    const ring = $(".ring", node);
    ring.classList.add(m.score >= 70 ? "high" : m.score >= 45 ? "mid" : "low");
    ring.setAttribute("aria-label", `Match score ${m.score} out of 100`);
    $(".arc", ring).style.strokeDashoffset = String(97.4 * (1 - m.score / 100));
    $(".score", ring).textContent = m.score;
    $(".m-title", node).textContent = job.title;
    const meta = [job.company || "Company not listed", job.location, job.job_type].filter(Boolean).join(" · ");
    $(".m-meta", node).textContent = meta;
    const matched = $(".m-matched", node);
    matched.classList.add("ok");
    m.matched_skills.slice(0, 6).forEach((s) => matched.append(el("li", {}, s)));
    $(".src", node).textContent = "via " + (SOURCE_NAMES[job.source] || job.source);
    if (job.salary) {
      const sal = $(".salary", node);
      sal.hidden = false;
      sal.textContent = job.salary;
      sal.title = "Salary as listed by the source";
    }
    const bars = $(".bars", node);
    bars.append(
      bar("Skill coverage", m.components.skill_coverage),
      bar("Text similarity", m.components.text_similarity),
      bar("Title fit", m.components.title_relevance),
    );
    const why = $(".why", node);
    m.explanation.forEach((line) => why.append(el("li", {}, line)));
    if (m.missing_skills.length) {
      $(".m-missing-wrap", node).hidden = false;
      const miss = $(".m-missing", node);
      m.missing_skills.forEach((s) => miss.append(el("li", {}, s)));
    }
    const a = $(".apply", node);
    a.href = job.url;
    a.textContent = job.source === "sample" ? "View posting (sample link)" : `View on ${SOURCE_NAMES[job.source] || "source"}`;
    if (i === 0) $("details", node).open = true;
    list.append(node);
  });
  $("#empty").hidden = matches.length > 0;
}

function renderResult(r) {
  $("#results").hidden = false;
  $("#demo-banner").hidden = !r.demo;
  renderProfile(r.profile);
  renderSummary(r.summary);
  $("#summary-mode").textContent = r.summary_mode === "llm" ? "LLM-written" : "Deterministic";
  $("#stat-count").textContent = r.matches.length;
  $("#stat-best").textContent = r.matches.length ? r.matches[0].score : "–";
  $("#stat-time").textContent = (r.elapsed_ms / 1000).toFixed(1) + "s";
  renderMatches(r.matches);
}

/* ---------- SSE over fetch ---------- */
async function* readSSE(response) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      const data = chunk.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trim()).join("\n");
      if (data) yield JSON.parse(data);
    }
  }
}

function handleEvent(ev) {
  if (ev.type === "meta") {
    log(`Run started · ${ev.demo ? "demo mode" : "live"} · sources: ${ev.sources.map((s) => SOURCE_NAMES[s] || s).join(", ")} · LLM ${ev.llm ? "on" : "off"}`);
  } else if (ev.type === "stage") {
    const stage = ev.stage === "source" ? "sources" : ev.stage;
    if (ev.stage !== "source") setStep(stage, ev.status);
    const cls = ev.status === "error" ? "err" : ev.status === "warn" ? "warn" : "ok";
    if (ev.detail) log(ev.detail, cls);
  } else if (ev.type === "result") {
    renderResult(ev);
    log(`Done in ${(ev.elapsed_ms / 1000).toFixed(1)}s`);
    $("#results").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  } else if (ev.type === "error") {
    log(ev.detail, "err");
    showError(ev.detail);
  }
}

async function run(demo) {
  if (state.running) return;
  showError("");
  const fd = new FormData();
  const sources = $$('input[name="src"]:checked').map((b) => b.value);
  if (!demo) {
    if (state.mode === "upload") {
      if (!state.file) return showError("Choose a resume file, or switch to Paste text.");
      fd.append("resume", state.file);
    } else {
      const text = $("#text").value.trim();
      if (text.length < 40) return showError("Paste at least a few lines about your experience and skills.");
      fd.append("text", text);
    }
    if (!sources.length) return showError("Pick at least one job source.");
  }
  fd.append("sources", sources.join(","));
  fd.append("keywords", demo ? "" : $("#keywords").value);
  fd.append("remote_only", demo ? "false" : String($("#remote").checked));
  fd.append("demo", String(demo));

  state.running = true;
  const btns = [$("#run"), $("#demo")];
  btns.forEach((b) => (b.disabled = true));
  (demo ? $("#demo") : $("#run")).textContent = "Working…";
  resetProgress();
  startTimer();
  try {
    const res = await fetch("/api/match", { method: "POST", body: fd });
    if (!res.ok) {
      let msg = `Request failed (${res.status})`;
      try { const j = await res.json(); msg = j.error || j.detail || msg; } catch { /* keep default */ }
      throw new Error(msg);
    }
    for await (const ev of readSSE(res)) handleEvent(ev);
  } catch (err) {
    showError(err.message || "Network error");
    log(err.message || "Network error", "err");
  } finally {
    stopTimer();
    state.running = false;
    btns.forEach((b) => (b.disabled = false));
    $("#run").textContent = "Find matches";
    $("#demo").textContent = "Try the demo";
  }
}

$("#form").addEventListener("submit", (e) => { e.preventDefault(); run(false); });
$("#demo").addEventListener("click", () => run(true));
loadStatus();
