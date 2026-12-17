// Copyright (C) 2026 CiteZero Ltd. SPDX-License-Identifier: AGPL-3.0-or-later
// Every value from the result is inserted as text (textContent), never as HTML: quotes come from papers.
"use strict";

const STEPS = [
  ["fixation", "Fixation"], ["retrieval", "Antigen retrieval"], ["permeabilization", "Permeabilisation"],
  ["blocking", "Blocking"], ["primary_incubation", "Primary incubation"],
  ["secondary_incubation", "Secondary incubation"], ["washes", "Washes"], ["detection", "Detection"],
  ["section_thickness", "Section thickness"],
];
const OUTCOME = { 0: "not found", 1: "named only", 2: "specified", X: "stated not done" };
const TECH = { WB: "Western blot", IHC: "Immunohistochemistry", IF: "Immunofluorescence",
               ICC: "Immunocytochemistry", FACS: "Flow cytometry" };

const PREP = { ffpe: "FFPE tissue", frozen_fixed: "frozen, fixed tissue", frozen_fresh: "fresh frozen tissue",
               tissue_section_unspecified: "tissue sections (type not stated)", tissue_microarray: "tissue microarray",
               archival_clinical: "archival clinical tissue", cultured_cells: "cultured cells",
               cell_suspension: "cells in suspension", whole_blood: "whole blood", organoid: "organoids",
               tissue_lysate: "tissue lysate", whole_mount: "whole mount", other: "other" };
const RUN_BY = { core_facility: "a core facility", cro: "a contract lab", automated_platform: "an automated platform",
                 vendor_kit: "a vendor kit", clinical_routine: "a clinical routine laboratory" };
const words = (list) => list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list.at(-1)}`;

const $ = (id) => document.getElementById(id);
let lastResult = null;
const READABLE = [".pdf", ".docx", ".txt", ".text", ".md"];
const ext = (n) => (n.match(/\.[^./]+$/) || [""])[0].toLowerCase();
const hidden = (f) => (f.webkitRelativePath || f.name).split("/").some((p) => p.startsWith("."));
const suppFiles = () => [...$("supps").files, ...$("supp-folder").files].filter((f) => !hidden(f));
let screens = [];
const FEEDBACK_TO = "info@citezero.org";
let verdicts = {};  // finding id -> {verdict, comment}  // one per supplementary file: {file, verdict, reason, example, chars, decision}

function el(tag, attrs = {}, ...children) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v; else n.setAttribute(k, v);
  }
  for (const c of children) {
    if (c == null) continue;
    n.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return n;
}

function quote(role, text) {
  return el("blockquote", { class: "q" }, el("span", { class: "role" }, role), text);
}

async function fileToB64(file) {
  const buf = new Uint8Array(await file.arrayBuffer());
  let bin = "";
  for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
  return { name: file.name, data: btoa(bin) };
}

async function init() {
  try {
    const info = await (await fetch("api/info")).json();
    $("version").textContent = `Version ${info.version}, prompt ${info.prompt_id}, rule ${info.rule_id}.`;
    if (info.local_credentials) {
      $("key-hint").textContent = "Optional here: leave blank to use this computer's own sign-in. " +
        "A key you type is used for this one check and never stored.";
      $("privacy-local").hidden = false;
      $("privacy-hosted").hidden = true;
    }
    $("form").dataset.local = info.local_credentials ? "1" : "";
    if (info.local_model) {
      $("model").textContent = info.model;
      $("key-field").hidden = true;
      $("cost").textContent = "It runs on your own model server, so there is no charge; time depends on your hardware.";
      $("privacy-local").hidden = true;
      $("privacy-hosted").hidden = true;
      $("privacy-own-model").hidden = false;
      $("privacy-own-model").textContent = info.local_model.on_this_computer
        ? "This page and the model both run on your own computer. Nothing leaves it, and nothing is stored."
        : `This page runs on your own computer. The extracted Methods text, the RRIDs found in it and the tool's ` +
          `fixed instructions go to the model server you chose, at ${info.local_model.host}, and nowhere else. ` +
          "Nothing is stored here.";
    }
  } catch { /* page still works; the server will say what is missing */ }
}

// Free screen: the server reads each supplementary file's text and says read / skip / unsure.
// No key and no model call. The user decides the unsure ones and can override the others.
async function screenSupps() {
  const all = suppFiles();
  const files = all.filter((f) => READABLE.includes(ext(f.name)));
  const unreadable = all.filter((f) => !READABLE.includes(ext(f.name))).map((f) => ({
    file: f.name, verdict: "skip", decision: "skip", fixed: true,
    reason: `the checker cannot read ${ext(f.name) || "files without an extension"} files (not uploaded)` }));
  const box = $("screen-list");
  box.replaceChildren();
  screens = [];
  if (!files.length) { screens = unreadable; renderScreens(); return; }
  box.append(el("p", { class: "hint" }, "Checking which files are worth reading (free)…"));
  try {
    const res = await fetch("api/screen", {
      method: "POST", headers: { "Content-Type": "application/json" }, credentials: "omit", cache: "no-store",
      body: JSON.stringify({ supplements: await Promise.all(files.map(fileToB64)) }),
    });
    const data = await res.json().catch(() => ({ error: `The server answered ${res.status}.` }));
    if (!res.ok || data.error) throw new Error(data.error || `The server answered ${res.status}.`);
    screens = data.screens.map((s) => ({ ...s, decision: s.verdict === "unsure" ? null : s.verdict }));
  } catch (e) {
    screens = files.map((f) => ({ file: f.name, verdict: "unsure", reason: `the screen failed: ${e.message}`, decision: null }));
  }
  screens = screens.concat(unreadable);
  renderScreens();
}

function renderScreens() {
  const box = $("screen-list");
  box.replaceChildren();
  if (!screens.length) return;
  box.append(el("p", { class: "hint" }, "Only files that describe antibody staining are worth reading: each one adds to " +
    "the cost. Change any choice below."));
  const ul = el("ul", { class: "screen" });
  screens.forEach((s, i) => {
    const label = { read: "Looks relevant", skip: "Probably not relevant", unsure: "Not sure: your choice" }[s.verdict];
    const li = el("li", { class: `screen-${s.verdict}` },
      el("strong", {}, s.file), " ", el("span", { class: "tag" }, label),
      el("p", { class: "meta" }, s.reason, s.chars ? ` · about ${Math.round(s.chars / 4).toLocaleString()} tokens` : ""));
    if (s.example) li.append(quote("from the file", s.example));
    if (s.fixed) { ul.append(li); return; }
    const choices = el("div", { class: "choices", role: "radiogroup", "aria-label": `Read ${s.file}?` });
    for (const d of ["read", "skip"]) {
      const id = `scr-${i}-${d}`;
      const input = el("input", { type: "radio", name: `scr-${i}`, id, value: d });
      input.checked = s.decision === d;
      input.addEventListener("change", () => { s.decision = d; });
      choices.append(input, el("label", { for: id }, d === "read" ? "Read" : "Skip"), " ");
    }
    li.append(choices);
    ul.append(li);
  });
  box.append(ul);
}

function setBusy(busy) {
  $("go").disabled = busy;
  $("form").setAttribute("aria-busy", busy ? "true" : "false");
}

async function submit(ev) {
  ev.preventDefault();
  const file = $("file").files[0];
  const text = $("text").value;
  const key = $("key").value.trim();
  if (!file && !text.trim()) { $("status").textContent = "Choose a file or paste the Methods text."; return; }
  if (!key && !$("form").dataset.local) { $("status").textContent = "Type your API key."; $("key").focus(); return; }
  const undecided = screens.filter((s) => !s.decision);
  if (undecided.length) {
    $("status").textContent = `Choose Read or Skip for ${undecided.map((s) => s.file).join(", ")}.`;
    return;
  }

  setBusy(true);
  $("out").hidden = true;
  const t0 = Date.now();
  const tick = () => { $("status").textContent = `Reading the Methods… ${Math.round((Date.now() - t0) / 1000)} s` +
    ($("key-field").hidden ? "" : " (about two minutes)"); };
  tick();
  const timer = setInterval(tick, 1000);
  try {
    const chosen = new Set(screens.filter((s) => s.decision === "read").map((s) => s.file));
    const supps = suppFiles().filter((f) => chosen.has(f.name));
    if (supps.length > 10) throw new Error(`${supps.length} files are marked Read; at most 10 can be read in one check.`);
    const body = { supplements: await Promise.all(supps.map(fileToB64)),
                   screen: screens.map(({ file, verdict, decision, reason }) => ({ file, verdict, decision, reason })) };
    if (file) body.file = await fileToB64(file); else body.text = text;
    if (key) body.api_key = key;
    const res = await fetch("api/check", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      credentials: "omit", cache: "no-store",
    });
    const data = await res.json().catch(() => ({ error: `The server answered ${res.status}.` }));
    if (!res.ok || data.error) throw new Error(data.error || `The server answered ${res.status}.`);
    lastResult = data;
    verdicts = {};
    render(data);
    updatePreview();
    $("status").textContent = `Done in ${Math.round((Date.now() - t0) / 1000)} s.`;
  } catch (e) {
    $("status").textContent = e.message || "The check failed.";
  } finally {
    clearInterval(timer);
    setBusy(false);
  }
}

function render(r) {
  const prots = r.protocols || [], findings = r.findings || [];
  $("summary").textContent =
    `${prots.length} protocol${prots.length === 1 ? "" : "s"} found, ${findings.length} possible gap` +
    `${findings.length === 1 ? "" : "s"}. Read by ${(r.model || {}).model_served || "the model"}, ` +
    `rule ${r.rule_id}.`;

  const box = $("protocols");
  box.replaceChildren();
  if (!prots.length) box.append(el("p", {}, "No antibody-staining protocol was found in this text."));
  for (const p of prots) box.append(protocolCard(p, findings.filter((f) => f.protocol_id === p.protocol_id).length));

  const ol = $("findings");
  ol.replaceChildren();
  $("findings-title").hidden = !findings.length;
  for (const f of findings) {
    const li = el("li", { id: `f-${f.id}` },
      el("p", { class: "msg" }, el("span", { class: "pid" }, f.protocol_id), " ", f.message));
    for (const e of f.evidence || []) li.append(quote(e.role, e.quote || e.table_row || ""));
    if (f.question) li.append(el("p", { class: "ask" }, el("strong", {}, "Ask: "), f.question));
    li.append(findingFeedback(f));
    ol.append(li);
  }

  const info = $("info");
  info.replaceChildren();
  const items = r.also_worth_stating || [];
  if (items.length) {
    info.append(el("h3", {}, "Also worth stating"), el("p", { class: "meta" },
      "Steps the rule does not require, shown for information."));
    const ul = el("ul");
    for (const i of items) ul.append(el("li", {}, el("span", { class: "pid" }, i.protocol_id), " ", i.message));
    info.append(ul);
  }

  const notes = $("notes");
  notes.replaceChildren();
  const skipped = (r.supplements_screen || []).filter((s) => s.decision === "skip");
  if (skipped.length) {
    notes.append(el("h3", {}, "Supplementary files not read"), el("p", { class: "meta" },
      "Steps described only in these files show as possible gaps."));
    const ul = el("ul");
    for (const s of skipped) ul.append(el("li", {}, el("strong", {}, s.file), `: ${s.reason}`));
    notes.append(ul);
  }
  const dropped = r.dropped || [];
  if (dropped.length || (r.notes || []).length) notes.append(el("h3", {}, "Notes"));
  if (dropped.length) {
    const d = el("details", {}, el("summary", {},
      `${dropped.length} item${dropped.length === 1 ? " was" : "s were"} dropped because the quote or identifier ` +
      "was not found word for word in your text"));
    const ul = el("ul");
    for (const x of dropped) ul.append(el("li", {}, `${x.where}: ${x.reason.replaceAll("_", " ")}`,
      x.quote ? el("span", { class: "dq" }, ` “${x.quote}”`) : null));
    d.append(ul);
    notes.append(d);
  }
  if ((r.notes || []).length) {
    const ul = el("ul");
    for (const n of r.notes) ul.append(el("li", {}, n));
    notes.append(ul);
  }
  $("out").hidden = false;
  $("out-title").focus?.();
  $("out").scrollIntoView({ behavior: "smooth", block: "start" });
}

// ---------- feedback: built here, shown to the user, sent only by their own action
function findingFeedback(f) {
  const box = el("div", { class: "fb", role: "radiogroup", "aria-label": `Is finding ${f.id} right?` });
  box.append(el("span", { class: "meta" }, "Is this right? "));
  const comment = el("input", { type: "text", class: "fb-comment", placeholder: "What is wrong? (optional)",
                                "aria-label": `Comment on finding ${f.id}` });
  comment.hidden = true;
  comment.addEventListener("input", () => { (verdicts[f.id] ||= {}).comment = comment.value; updatePreview(); });
  for (const [v, label] of [["right", "Right"], ["wrong", "Wrong"], ["unsure", "Not sure"]]) {
    const id = `fb-${f.id}-${v}`;
    const input = el("input", { type: "radio", name: `fb-${f.id}`, id, value: v });
    input.addEventListener("change", () => {
      (verdicts[f.id] ||= {}).verdict = v;
      comment.hidden = v === "right";
      updatePreview();
    });
    box.append(input, el("label", { for: id }, label), " ");
  }
  box.append(comment);
  return box;
}

function feedbackPayload() {
  const r = lastResult || {};
  const withQuotes = $("fb-quotes").checked;
  return {
    tool: "G-CAP", engine_version: r.engine_version, prompt_id: r.prompt_id, rule_id: r.rule_id,
    model: (r.model || {}).model_served, input: r.input ? { sha256: r.input.sha256, chars: r.input.chars,
      source_kind: r.input.source_kind } : null,
    findings: (r.findings || []).filter((f) => verdicts[f.id]).map((f) => ({
      id: f.id, protocol_id: f.protocol_id, message: f.message, verdict: verdicts[f.id].verdict || null,
      comment: verdicts[f.id].comment || "",
      ...(withQuotes ? { quotes: (f.evidence || []).map((e) => e.quote || e.table_row || "") } : {}) })),
    missed: $("fb-missed").value.trim(), general: $("fb-general").value.trim(),
    quotes_included: withQuotes,
  };
}

function feedbackText() {
  const p = feedbackPayload();
  const lines = [`G-CAP feedback. Version ${p.engine_version}, prompt ${p.prompt_id}, rule ${p.rule_id}, model ${p.model}.`,
    p.input ? `Input: ${p.input.source_kind}, ${p.input.chars} characters, sha256 ${p.input.sha256}.` : "", ""];
  for (const f of p.findings) {
    lines.push(`${f.id} (${f.protocol_id}) ${f.verdict || "no answer"}: ${f.message}`);
    if (f.comment) lines.push(`  comment: ${f.comment}`);
    for (const q of f.quotes || []) lines.push(`  quote: "${q}"`);
  }
  if (p.missed) lines.push("", `Missed or wrong: ${p.missed}`);
  if (p.general) lines.push("", `General: ${p.general}`);
  lines.push("", p.quotes_included ? "Quoted sentences from the paper are included." :
    "No quoted sentences are included (finding messages may still name antibodies or targets).");
  return lines.filter((l, i) => l !== "" || i > 0).join("\n");
}

function updatePreview() { if ($("fb-preview")) $("fb-preview").textContent = feedbackText(); }

function emailFeedback() {
  const body = feedbackText();
  if (body.length > 1800) {
    $("fb-status").textContent = "Too long for an email link: use Download or Copy, then attach or paste it.";
    return;
  }
  window.location.href = `mailto:${FEEDBACK_TO}?subject=${encodeURIComponent("G-CAP feedback")}&body=${encodeURIComponent(body)}`;
  $("fb-status").textContent = "Your mail program should open with the message. Nothing was sent from this page.";
}

function downloadFeedback() {
  const blob = new Blob([JSON.stringify(feedbackPayload(), null, 1)], { type: "application/json" });
  const a = el("a", { href: URL.createObjectURL(blob), download: "g-cap-feedback.json" });
  document.body.append(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 0);
  $("fb-status").textContent = `Saved. Send it to ${FEEDBACK_TO} if you like.`;
}

async function copyFeedback() {
  try { await navigator.clipboard.writeText(feedbackText()); $("fb-status").textContent = `Copied. Paste it into an email to ${FEEDBACK_TO}.`; }
  catch { $("fb-status").textContent = "Copy did not work here: open 'What will be sent' and copy it by hand."; }
}

function protocolCard(p, nFindings) {
  const title = [p.protocol_id, TECH[p.technique] || p.technique, p.label].filter(Boolean).join(" · ");
  const card = el("article", { class: "card" },
    el("h3", {}, title, el("span", { class: "count" }, nFindings ? `${nFindings} possible gap${nFindings === 1 ? "" : "s"}` : "no gaps found")));
  const sample = (p.prep_type || {}).value;
  card.append(el("p", { class: "meta" }, `Sample: ${sample ? (PREP[sample] || sample.replaceAll("_", " ")) : "not stated"}`,
    p.inherits_from && p.inherits_evidence ? ` · follows ${p.inherits_from}` : ""));
  if (p.anchor) card.append(quote("protocol", p.anchor.quote));
  if (p.outsourced) {
    const o = p.outsourced;
    card.append(el("p", { class: "note" },
      `Run by ${words((o.kinds || []).map((k) => RUN_BY[k] || k.replaceAll("_", " "))) || "another party"}` +
      `${o.provider ? ` (${o.provider})` : ""}. Conditions may sit in the provider's or instrument's protocol ` +
      "rather than the paper; they still count as not stated here."));
    if (o.evidence) card.append(quote("outsourced", o.evidence.quote));
  }
  const table = el("table", {},
    el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "Step"), el("th", { scope: "col" }, "What the text gives"),
      el("th", { scope: "col" }, "Result"))));
  const tb = el("tbody");
  for (const [k, label] of STEPS) {
    const s = (p.steps || {})[k];
    if (!s || !s.applicable) continue;
    const gap = s.rule_result === "possible_gap";
    tb.append(el("tr", { class: gap ? "gap" : "ok" },
      el("th", { scope: "row" }, label, s.essential ? el("span", { class: "ess", title: "essential step" }, " *") : null),
      el("td", {}, OUTCOME[s.outcome] ?? String(s.outcome), s.provenance === "inherited" ? el("span", { class: "tag" }, "inherited") : null),
      el("td", {}, el("span", { class: "badge" }, gap ? "Possible gap" : "OK"))));
  }
  table.append(tb);
  card.append(el("div", { class: "table-wrap" }, table));
  return card;
}

function download() {
  if (!lastResult) return;
  const blob = new Blob([JSON.stringify(lastResult, null, 1)], { type: "application/json" });
  const a = el("a", { href: URL.createObjectURL(blob), download: "gapcheck-result.json" });
  document.body.append(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 0);
}

$("form").addEventListener("submit", submit);
$("download").addEventListener("click", download);
$("fb-email").addEventListener("click", emailFeedback);
$("fb-download").addEventListener("click", downloadFeedback);
$("fb-copy").addEventListener("click", copyFeedback);
for (const id of ["fb-missed", "fb-general", "fb-quotes"]) $(id).addEventListener("input", updatePreview);
$("fb-quotes").addEventListener("change", updatePreview);
$("supps").addEventListener("change", screenSupps);
$("supp-folder").addEventListener("change", screenSupps);
$("file").addEventListener("change", () => { if ($("file").files.length) $("paste-box").open = false; });
init();
