// Copyright (C) 2026 Amit Benbenishty. SPDX-License-Identifier: AGPL-3.0-or-later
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

  setBusy(true);
  $("out").hidden = true;
  const t0 = Date.now();
  const tick = () => { $("status").textContent = `Reading the Methods… ${Math.round((Date.now() - t0) / 1000)} s` +
    ($("key-field").hidden ? "" : " (about two minutes)"); };
  tick();
  const timer = setInterval(tick, 1000);
  try {
    const body = { supplements: await Promise.all([...$("supps").files].map(fileToB64)) };
    if (file) body.file = await fileToB64(file); else body.text = text;
    if (key) body.api_key = key;
    const res = await fetch("api/check", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      credentials: "omit", cache: "no-store",
    });
    const data = await res.json().catch(() => ({ error: `The server answered ${res.status}.` }));
    if (!res.ok || data.error) throw new Error(data.error || `The server answered ${res.status}.`);
    lastResult = data;
    render(data);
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
$("file").addEventListener("change", () => { if ($("file").files.length) $("paste-box").open = false; });
init();
