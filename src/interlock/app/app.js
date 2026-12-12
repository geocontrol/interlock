"use strict";
// Interlock app. Every piece of text goes in through textContent, never as HTML.
(() => {
const TOKEN = location.pathname.split("/")[1];
const BASE = `/${TOKEN}/`;
const $ = id => document.getElementById(id);
const main = $("main"), detail = $("detail");
const label = p => (p || "").replace(/_/g, " ");
const state = {project: null, tab: "overview", review: "suggest", jobs: {}};

function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (k === "on") for (const [ev, fn] of Object.entries(v)) e.addEventListener(ev, fn);
    else if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else if (k in e && typeof v !== "string") e[k] = v;
    else if (v !== null && v !== undefined && v !== false) e.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) e.append(kid instanceof Node ? kid : String(kid));
  return e;
}
const tag = (text, cls) => h("span", {class: "tag" + (cls ? " " + cls : ""), text});
const btn = (text, fn, cls) => h("button", {type: "button", class: cls || "", text, on: {click: fn}});
const linkBtn = (text, fn) => h("button", {type: "button", class: "link", text, on: {click: fn}});
const ext = (text, href) => h("a", {href, text, target: "_blank", rel: "noopener noreferrer"});

async function api(path, params) {
  const q = new URLSearchParams({project: state.project || "", ...(params || {})});
  const r = await fetch(`${BASE}api/${path}?${q}`, {cache: "no-store"});
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || r.status);
  return data;
}
async function post(path, body) {
  const r = await fetch(`${BASE}api/${path}`, {method: "POST", cache: "no-store",
    headers: {"Content-Type": "application/json", "X-Interlock-Token": TOKEN},
    body: JSON.stringify({project: state.project, ...body})});
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || r.status);
  return data;
}
function fail(where, err) {
  where.replaceChildren(h("p", {class: "err", text: "Something went wrong: " + err.message}));
}

// ---------- shell ----------
async function loadProjects() {
  const list = await api("projects");
  const sel = $("project");
  sel.replaceChildren(...list.map(p => h("option", {value: p.name, text: `${p.name} (${p.entities} entities)`})));
  const saved = sessionStorage.getItem("interlock-project");
  state.project = (list.find(p => p.name === saved) || list.find(p => p.current) || list[0] || {}).name || null;
  if (state.project) sel.value = state.project;
  if (!list.length) main.replaceChildren(h("p", {text: "No projects yet. Create one with `interlock project new <name>`."}));
}
$("project").addEventListener("change", e => {
  state.project = e.target.value; sessionStorage.setItem("interlock-project", state.project);
  closeDetail(); show(state.tab);
});
document.querySelectorAll(".tabs button").forEach(b => b.addEventListener("click", () => show(b.dataset.tab)));

function show(tab) {
  state.tab = tab;
  document.querySelectorAll(".tabs button").forEach(b => b.toggleAttribute("aria-current", b.dataset.tab === tab));
  document.querySelectorAll(".tabs button[aria-current]").forEach(b => b.setAttribute("aria-current", "page"));
  main.replaceChildren(h("p", {class: "muted", text: "Loading…"}));
  if (tab === "graph") closeDetail();  // the graph has its own evidence panel
  if (!state.project) return;
  ({overview: showOverview, review: showReview, orgs: showOrgs, search: showSearch, graph: showGraph,
    update: showUpdate, history: showHistory})[tab]().catch(err => fail(main, err));
}

// ---------- overview ----------
async function showOverview() {
  const d = await api("overview");
  $("counts").textContent = `${d.counts.entities} entities · ${d.counts.claims} links`;
  const tiles = h("div", {class: "tiles"},
    [["people", d.people], ["organisations", d.organisations], ["links", d.counts.claims],
     ["links you confirmed", d.reviewed.confirmed || 0], ["links you rejected", d.reviewed.rejected || 0],
     ["roles that have ended", d.ended]].map(([t, n]) => h("div", {class: "tile"}, h("b", {text: n.toLocaleString("en-GB")}), h("span", {text: t}))));
  const out = [h("h2", {text: "Overview"}), tiles,
    h("p", {class: "muted", text: "Sources: " + d.sources.map(([s, n]) => `${s} ${n}`).join(" · ")})];

  out.push(h("h2", {text: "Board members shared between your organisations (current roles)"}));
  out.push(d.shared.length ? table(["Organisation", "Organisation", "People"], d.shared.map(s =>
    [linkBtn(s.a, () => openEntity(s.a_id)), linkBtn(s.b, () => openEntity(s.b_id)), num(s.people)]))
    : h("p", {class: "muted", text: "None found by register ID. The same person can hold several IDs: check Review → Duplicates."}));

  out.push(h("h2", {text: "People on two or more boards now"}));
  out.push(d.boards.length ? table(["Person", "Boards", ""], d.boards.map(b =>
    [linkBtn(b.name, () => openEntity(b.id)), b.orgs.join("; "), num(b.orgs.length)])) : h("p", {class: "muted", text: "None."}));

  out.push(h("h2", {text: `Money: donations, gifts, visits and payments (${d.money_total})`}));
  out.push(h("p", {class: "muted", text: "Largest first, by the figure in the record. Click a row for its evidence."}));
  out.push(d.money.length ? table(["From", "Kind", "To", "Record", "Dates", "Source"], d.money.slice(0, 100).map(c =>
    [linkBtn(c.subject_name, () => openEntity(c.subject_id)), label(c.predicate), linkBtn(c.object_name, () => openEntity(c.object_id)),
     linkBtn((c.quote || c.record_id).slice(0, 90), () => openClaim(c)), dates(c), c.source])) : h("p", {class: "muted", text: "None."}));

  out.push(h("h2", {text: "Control and ownership around your organisations"}));
  out.push(d.control.length ? table(["Who", "Kind", "Of", "Dates", "Source"], d.control.map(c =>
    [linkBtn(c.subject_name, () => openEntity(c.subject_id)), label(c.predicate), linkBtn(c.object_name, () => openEntity(c.object_id)), dates(c), c.source]))
    : h("p", {class: "muted", text: "None recorded."}));
  main.replaceChildren(...out);
}
const num = n => h("span", {class: "num", text: String(n)});
const dates = c => (c.start || c.end) ? `${c.start || "?"} to ${c.end || "now"}` : "";
function table(heads, rows) {
  return h("div", {class: "tablewrap"}, h("table", {},
    h("thead", {}, h("tr", {}, heads.map(t => h("th", {text: t})))),
    h("tbody", {}, rows.map(r => h("tr", {}, r.map(c => h("td", {class: c && c.className === "num" ? "num" : ""}, c)))))));
}

// ---------- your organisations ----------
async function showOrgs() {
  const d = await api("overview");
  const filter = h("input", {type: "search", placeholder: "Filter", "aria-label": "Filter organisations"});
  const body = h("div");
  const draw = () => {
    const q = filter.value.toLowerCase();
    const rows = d.mine.filter(o => o.name.toLowerCase().includes(q));
    body.replaceChildren(table(["Organisation", "Register IDs", "Links", "Board now", "Money links", "Added"], rows.map(o =>
      [linkBtn(o.name, () => openEntity(o.id)), o.ids.filter(s => s !== "wikidata").join(", ") || h("span", {class: "muted", text: "none: find with resolve"}),
       num(o.links), num(o.board_now), num(o.money), o.added_by])));
  };
  filter.addEventListener("input", draw);
  draw();
  main.replaceChildren(h("h2", {text: `Your organisations (${d.mine.length})`}),
    h("p", {class: "muted", text: "The ones you added or seeded. Those with no register ID have no board data yet."}), filter, body);
}

// ---------- search ----------
async function showSearch() {
  const q = h("input", {type: "search", placeholder: "Name contains…", "aria-label": "Search names"});
  const type = h("select", {"aria-label": "Type"}, [["", "Anyone"], ["person", "People"], ["org", "Organisations"]].map(([v, t]) => h("option", {value: v, text: t})));
  const res = h("div");
  const run = async () => {
    try {
      const rows = await api("entities", {q: q.value, type: type.value, limit: 300});
      res.replaceChildren(table(["Name", "Type", "Links", "Status", "Found via"], rows.map(e =>
        [linkBtn(e.name, () => openEntity(e.id)), e.type, num(e.links), e.status, e.added_by])));
    } catch (err) { fail(res, err); }
  };
  let t; q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(run, 250); });
  type.addEventListener("change", run);
  main.replaceChildren(h("h2", {text: "Search"}), h("div", {class: "row"}, q, type), res);
  q.focus(); run();
}

// ---------- graph ----------
async function showGraph() {
  main.replaceChildren(h("h2", {text: "Graph"}),
    h("iframe", {class: "graph", title: "Graph of people and organisations", src: `${BASE}graph?project=${encodeURIComponent(state.project)}`}));
}

// ---------- entity and link detail ----------
function closeDetail() { detail.hidden = true; detail.replaceChildren(); }
async function openEntity(id) {
  detail.hidden = false;
  detail.replaceChildren(h("p", {class: "muted", text: "Loading…"}));
  let e;
  try { e = await api("entity", {id}); } catch (err) { return fail(detail, err); }
  const ids = h("p", {class: "ids"}, e.ids.map(i => i.url ? ext(`${i.scheme}:${i.value}`, i.url) : h("span", {text: `${i.scheme}:${i.value}`})));
  const links = h("ul", {class: "claims"}, e.claims.map(c => {
    const other = c.subject_id === e.id ? [c.object_name, c.object_id] : [c.subject_name, c.subject_id];
    return h("li", {class: c.review === "rejected" ? "decided" : ""},
      c.subject_id === e.id ? "" : "← ", h("span", {class: "pred", text: label(c.predicate)}), " ",
      linkBtn(other[0], () => openEntity(other[1])), h("br"),
      tag(c.source), tag(c.confidence, c.confidence === "low" ? "low" : ""), reviewTag(c.review),
      dates(c) ? tag(dates(c)) : "", c.notes.length ? tag(`${c.notes.length} note${c.notes.length > 1 ? "s" : ""}`) : "",
      " ", linkBtn("evidence", () => openClaim(c, e.id)));
  }));
  const removeArea = h("div", {class: "row"});
  const askRemove = () => removeArea.replaceChildren(
    h("span", {text: `Remove ${e.name} and its ${e.claims.length} links for good?`}),
    btn("Yes, remove", async () => {
      try { const r = await post("entity/remove", {id: e.id}); detail.replaceChildren(h("p", {class: "okmsg", text: `Removed, with ${r.claims} links and ${r.orphans} entities left unlinked.`})); show(state.tab); }
      catch (err) { fail(removeArea, err); }
    }, "danger"), btn("Cancel", () => removeArea.replaceChildren(btn("Remove…", askRemove, "danger"))));
  removeArea.append(btn("Remove…", askRemove, "danger"));
  detail.replaceChildren(btn("Close", closeDetail, "close"),
    h("h2", {text: e.name}), h("p", {class: "muted", text: `${e.type} · ${e.status} · ${e.added_by === "user" ? "added by you" : "found via " + e.added_by} · #${e.id}`}),
    ids, notesBlock(e.notes, {entity_id: e.id}, () => openEntity(e.id)),
    h("h3", {text: `${e.claims.length} link${e.claims.length === 1 ? "" : "s"}`}), links, removeArea);
}
const reviewTag = r => r === "confirmed" ? tag("confirmed by you", "ok") : r === "rejected" ? tag("rejected by you", "no") : null;

function openClaim(c, backTo) {
  detail.hidden = false;
  const msg = h("p", {role: "status"});
  const setReview = st => async () => {
    try { await post("claim/review", {id: c.id, state: st}); c.review = st; msg.className = "okmsg"; msg.textContent = st === "machine" ? "Back to unreviewed." : `Marked ${st}.`; openClaim(c, backTo); }
    catch (err) { msg.className = "err"; msg.textContent = err.message; }
  };
  const rows = [["Source", c.source], ["Record", c.record_id], ["Dates", dates(c) || "not given"], ["Confidence", c.confidence],
    ["Your review", c.review === "machine" ? "not reviewed" : c.review], ["Licence", c.licence], ["Retrieved", c.retrieved]];
  detail.replaceChildren(btn("Close", closeDetail, "close"),
    backTo ? linkBtn("← back", () => openEntity(backTo)) : "",
    h("h2", {text: "Link and its evidence"}),
    h("p", {}, linkBtn(c.subject_name, () => openEntity(c.subject_id)), " ", h("span", {class: "pred", text: label(c.predicate)}), " ", linkBtn(c.object_name, () => openEntity(c.object_id))),
    ...rows.map(([k, v]) => h("p", {class: "muted"}, `${k}: `, h("code", {text: v || ""}))),
    c.quote ? h("blockquote", {text: c.quote}) : "",
    c.url ? h("p", {}, ext("Open the source record", c.url)) : "",
    h("div", {class: "row"}, btn("Confirm: the record says this", setReview("confirmed"), "primary"),
      btn("Reject: it doesn’t", setReview("rejected"), "danger"), c.review !== "machine" ? btn("Undo", setReview("machine")) : ""),
    msg, notesBlock(c.notes || [], {claim_id: c.id}, async () => {
      const e = await api("entity", {id: backTo || c.subject_id}); const fresh = e.claims.find(x => x.id === c.id); if (fresh) openClaim(fresh, backTo);
    }));
}

function notesBlock(notes, target, refresh) {
  const text = h("textarea", {"aria-label": "New note", placeholder: "Your note: what you checked, doubts, what to follow up"});
  const msg = h("p", {role: "status"});
  return h("div", {}, h("h3", {text: "Your notes"}),
    notes.length ? notes.map(n => h("div", {class: "note"}, h("span", {text: n.text}), " ",
      h("span", {class: "muted", text: n.created_at.slice(0, 16).replace("T", " ")}), " ",
      linkBtn("delete", async () => { try { await post("note/delete", {id: n.id}); refresh(); } catch (err) { msg.textContent = err.message; } })))
      : h("p", {class: "muted", text: "None yet. Notes stay in this project and are deleted with it."}),
    text, h("div", {class: "row"}, btn("Add note", async () => {
      if (!text.value.trim()) return;
      try { await post("note", {...target, text: text.value}); refresh(); } catch (err) { msg.className = "err"; msg.textContent = err.message; }
    })), msg);
}

// ---------- jobs ----------
async function startJob(kind, params) {
  const job = await post("jobs", {kind, params});
  state.jobs[`${state.project}:${kind}`] = job.id;
  return watchJob(job.id);
}
async function watchJob(id, onUpdate) {
  for (;;) {
    const r = await fetch(`${BASE}api/jobs/${id}`, {cache: "no-store"});
    const job = await r.json();
    if (!r.ok) throw new Error(job.error);
    $("jobstatus").textContent = job.state === "running" ? `Working: ${job.kind}… ${job.progress.slice(-1)[0] || ""}` : "";
    if (onUpdate) onUpdate(job);
    if (job.state !== "running") return job;
    await new Promise(res => setTimeout(res, 1200));
  }
}
async function existingJob(kind) {
  const id = state.jobs[`${state.project}:${kind}`];
  if (!id) return null;
  try { const r = await fetch(`${BASE}api/jobs/${id}`, {cache: "no-store"}); return r.ok ? await r.json() : null; } catch { return null; }
}

// ---------- review ----------
async function showReview() {
  const subs = [["suggest", "Name suggestions"], ["mentions", "Named in Parliament’s registers"], ["dups", "Possible duplicates"], ["links", "Links to check"]];
  const area = h("div");
  const bar = h("div", {class: "sub"}, subs.map(([k, t]) => h("button", {type: "button", text: t, "aria-pressed": String(state.review === k),
    on: {click: () => { state.review = k; showReview(); }}})));
  main.replaceChildren(h("h2", {text: "Review"}),
    h("p", {class: "muted", text: "Your decisions. Interlock never treats a name match as the same person or organisation until you say so. Every decision is kept in the history."}),
    bar, area);
  ({suggest: reviewSuggest, mentions: reviewMentions, dups: reviewDups, links: reviewLinks})[state.review](area).catch(err => fail(area, err));
}

async function reviewSuggest(area) {
  const source = h("select", {"aria-label": "Register"}, [["", "Parliament and donations"], ["parliament", "Parliament only"], ["electoral-commission", "Donations only"]].map(([v, t]) => h("option", {value: v, text: t})));
  const list = h("div");
  const run = async () => {
    list.replaceChildren(h("p", {class: "muted", text: "Checking every person by first and last name. The first run can take several minutes; later runs use the cache."}));
    try { drawSuggest(await startJob("suggest", {source: source.value}), list); } catch (err) { fail(list, err); }
  };
  area.replaceChildren(h("p", {text: "People in the project who share a first and last name with an MP, a peer or a political donor. A shared name is a lead, not a match: open the register entry before confirming."}),
    h("div", {class: "row"}, source, btn("Find suggestions", run, "primary")), list);
  const prev = await existingJob("suggest");
  if (prev && prev.state === "running") { list.replaceChildren(h("p", {class: "muted", text: "Still running…"})); drawSuggest(await watchJob(prev.id), list); }
  else if (prev) drawSuggest(prev, list);
}
function drawSuggest(job, list) {
  if (job.state === "failed") return list.replaceChildren(h("p", {class: "err", text: job.error}));
  const groups = job.result.groups;
  const open = groups.filter(g => !g.decided).length;
  list.replaceChildren(h("p", {class: "muted", text: `${groups.length} people to check, ${open} still open.` + (job.result.failed ? ` ${job.result.failed} lookups failed; run again to retry.` : "")}),
    ...groups.map(g => {
      const boxes = g.candidates.map((c, i) => h("input", {type: "checkbox", value: String(i), "aria-label": `${c.label} ${c.scheme}:${c.value}`}));
      const msg = h("span", {role: "status"});
      const card = h("div", {class: "card" + (g.decided ? " decided" : "")},
        h("p", {}, linkBtn(g.entity.name, () => openEntity(g.entity.id)), " ", tag(g.source), g.decided ? tag(g.decided, g.decided === "confirmed" ? "ok" : "no") : ""),
        h("ul", {class: "claims"}, g.candidates.map((c, i) => h("li", {}, h("label", {class: "inline"}, boxes[i], h("span", {}, h("b", {text: c.label}), ` (${c.scheme}:${c.value})`)),
          h("br"), h("span", {class: "muted", text: `${c.description} · why: ${c.reason}` + (c.held_by ? ` · already held by #${c.held_by}: confirming merges them` : "")})))),
        g.decided ? "" : h("div", {class: "row"},
          btn("Confirm ticked", async () => {
            const picks = boxes.filter(b => b.checked).map(b => +b.value);
            if (!picks.length) { msg.textContent = "Tick at least one."; return; }
            try { await post("suggest/decide", {job: job.id, index: g.index, picks}); g.decided = "confirmed"; drawSuggest(job, list); } catch (err) { msg.textContent = err.message; }
          }, "primary"),
          btn("None of these", async () => { try { await post("suggest/decide", {job: job.id, index: g.index, reject: true}); g.decided = "rejected"; drawSuggest(job, list); } catch (err) { msg.textContent = err.message; } }),
          msg));
      return card;
    }));
}

async function reviewMentions(area) {
  const list = h("div");
  const run = async () => {
    list.replaceChildren(h("p", {class: "muted", text: "Searching the latest Commons register and the Lords register… about a minute."}));
    try { drawMentions(await startJob("mentions", {}), list); } catch (err) { fail(list, err); }
  };
  area.replaceChildren(h("p", {text: "Register entries that name your organisations. Nothing is added until you confirm that the entries mean that organisation."}),
    h("div", {class: "row"}, btn("Search the registers", run, "primary")), list);
  const prev = await existingJob("mentions");
  if (prev && prev.state === "running") drawMentions(await watchJob(prev.id), list);
  else if (prev) drawMentions(prev, list);
}
function drawMentions(job, list) {
  if (job.state === "failed") return list.replaceChildren(h("p", {class: "err", text: job.error}));
  const orgs = job.result.orgs;
  list.replaceChildren(
    ...(job.result.warnings || []).map(w => h("p", {class: "err", text: w})),
    h("p", {class: "muted", text: `${orgs.length} organisations named.`}),
    ...orgs.map(o => {
      const msg = h("span", {role: "status"});
      const decide = d => async () => { try { await post("mentions/decide", {job: job.id, org: o.org.id, decision: d}); o.decided = d === "confirm" ? "confirmed" : "rejected"; drawMentions(job, list); } catch (err) { msg.textContent = err.message; } };
      return h("div", {class: "card" + (o.decided ? " decided" : "")},
        h("p", {}, linkBtn(o.org.name, () => openEntity(o.org.id)), ` · ${o.rows.length} entr${o.rows.length === 1 ? "y" : "ies"}, ${o.people} MP${o.people === 1 ? "" : "s"} or peer${o.people === 1 ? "" : "s"} `,
          o.decided ? tag(o.decided, o.decided === "confirmed" ? "ok" : "no") : ""),
        h("ul", {class: "claims"}, o.rows.map(r => h("li", {}, h("b", {text: r.member}), ` · ${label(r.predicate)} · “${r.named}”`, r.quote ? h("blockquote", {text: r.quote}) : ""))),
        o.decided ? "" : h("div", {class: "row"}, btn(`Yes, these mean ${o.org.name}`, decide("confirm"), "primary"), btn("No", decide("reject")), msg));
    }));
}

async function reviewDups(area) {
  const pairs = await api("duplicates");
  let shown = 50;
  const draw = () => area.replaceChildren(
    h("p", {text: "Pairs that may be the same person or organisation, recorded twice under different IDs. Merging joins their links."}),
    h("p", {class: "muted", text: pairs.length ? `${pairs.length} suggestions, controlling bodies first.` : "No suggestions."}),
    ...pairs.slice(0, shown).map(p => {
      const msg = h("span", {role: "status"});
      const done = t => { p.done = t; draw(); };
      return h("div", {class: "card" + (p.done ? " decided" : "")},
        h("p", {}, linkBtn(p.a.name, () => openEntity(p.a.id)), h("span", {class: "muted", text: ` (${p.a.ids || "no IDs"})`}), "  ~  ",
          linkBtn(p.b.name, () => openEntity(p.b.id)), h("span", {class: "muted", text: ` (${p.b.ids || "no IDs"})`}), p.done ? tag(p.done, "ok") : ""),
        h("p", {class: "muted", text: "Why: " + p.why}),
        p.done ? "" : h("div", {class: "row"},
          btn("Same: merge", async () => { try { await post("merge", {keep: p.a.id, drop: p.b.id}); done("merged"); } catch (err) { msg.textContent = err.message; } }, "primary"),
          btn("Not the same", async () => { try { await post("duplicates/dismiss", {a: p.a.id, b: p.b.id}); done("dismissed"); } catch (err) { msg.textContent = err.message; } }),
          msg));
    }),
    shown < pairs.length ? btn(`Show 50 more (${pairs.length - shown} left)`, () => { shown += 50; draw(); }) : "");
  draw();
}

async function reviewLinks(area) {
  const d = await api("overview");
  const ents = await api("entities", {limit: 2000});
  area.replaceChildren(h("p", {text: "Low-confidence links (parsed from free text) and money links are the ones most worth checking at source. Open one, check the record, then confirm or reject it."}));
  const low = d.money.filter(c => c.review === "machine");
  area.append(h("h3", {text: `Money links not yet reviewed (${low.length})`}),
    low.length ? table(["From", "Kind", "To", "Record"], low.slice(0, 100).map(c =>
      [c.subject_name, label(c.predicate), c.object_name, linkBtn((c.quote || c.record_id).slice(0, 90), () => openClaim(c))])) : h("p", {class: "muted", text: "None."}),
    h("p", {class: "muted", text: `Tip: low-confidence links show a red tag in any entity’s list (${ents.length} entities in this project).`}));
}

// ---------- update data ----------
async function showUpdate() {
  const depth = h("select", {"aria-label": "Steps out"}, [1, 2, 3].map(n => h("option", {value: String(n), text: `${n} step${n > 1 ? "s" : ""} out`})));
  const source = h("select", {"aria-label": "Source"}, [["", "All sources"], ["companies-house", "Companies House"], ["charity-commission", "Charity Commission"],
    ["parliament", "Parliament"], ["electoral-commission", "Donations register"], ["wikidata", "Wikidata (slow)"]].map(([v, t]) => h("option", {value: v, text: t})));
  const all = h("input", {type: "checkbox"});
  const max = h("input", {type: "number", value: "100", min: "1", max: "1000", "aria-label": "Online lookups at most"});
  const log = h("div", {class: "log", text: "Nothing run yet in this session."});
  const go = btn("Fetch links", async () => {
    go.disabled = true; log.textContent = "Starting…";
    try {
      const job = await post("jobs", {kind: "expand", params: {depth: +depth.value, source: source.value, all: all.checked, max_lookups: +max.value}});
      const fin = await watchJob(job.id, j => { log.textContent = j.progress.join("\n"); log.scrollTop = log.scrollHeight; });
      log.textContent = fin.progress.join("\n") + (fin.error ? "\n" + fin.error : "");
    } catch (err) { log.textContent = err.message; }
    go.disabled = false;
  }, "primary");
  main.replaceChildren(h("h2", {text: "Update data"}),
    h("p", {text: "Fetch links for the entities you confirmed, from the public registers. Answers are cached for 30 days, so rerunning is quick and only new lookups count towards the limit."}),
    h("div", {class: "row"}, depth, source, h("label", {class: "inline"}, all, "Start from every entity (best with one source, e.g. the donations register)"),
      h("label", {class: "inline"}, "Online lookups at most", max), go), log,
    h("p", {class: "muted", text: "Adding names, seeding from Wikidata and matching IDs (resolve) are still done on the command line."}));
}

// ---------- history ----------
async function showHistory() {
  const rows = await api("history", {limit: 300});
  main.replaceChildren(h("h2", {text: "History"}), h("p", {class: "muted", text: "Every change and decision in this project, newest first. The log can’t be edited."}),
    table(["When", "What", "On", "Details"], rows.map(r => [r.at.replace("T", " ").slice(0, 16), label(r.action), `${r.target_type} ${r.target_id ?? ""}`,
      h("code", {text: Object.entries(r.detail).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(", ").slice(0, 160)})])));
}

loadProjects().then(() => show("overview")).catch(err => fail(main, err));
})();
