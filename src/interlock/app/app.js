"use strict";
// Interlock app. Every piece of text goes in through textContent, never as HTML.
(() => {
const TOKEN = location.pathname.split("/")[1];
const BASE = `/${TOKEN}/`;
const $ = id => document.getElementById(id);
const main = $("main"), detail = $("detail");
const label = p => ({has_significant_control_over: "controls"}[p] || (p || "").replace(/_/g, " "));
const state = {project: null, tab: "overview", review: "dups", jobs: {}};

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
  sel.replaceChildren(...list.map(p => h("option", {value: p.name, text: p.name})));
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
  $("counts").textContent = `${d.counts.entities.toLocaleString("en-GB")} entities · ${d.counts.claims.toLocaleString("en-GB")} links`;
  const tiles = h("div", {class: "tiles"},
    [["people", d.people], ["organisations", d.organisations], ["links", d.counts.claims],
     ["links you confirmed", d.reviewed.confirmed || 0], ["links you rejected", d.reviewed.rejected || 0],
     ["roles that have ended", d.ended]].map(([t, n]) => h("div", {class: "tile"}, h("b", {text: n.toLocaleString("en-GB")}), h("span", {text: t}))));
  const panel = (title, note, body, cls) => h("section", {class: "panel" + (cls ? " " + cls : "")},
    h("h2", {text: title}), note ? h("p", {class: "muted", text: note}) : "", h("div", {class: "pbody"}, body));
  const none = t => h("p", {class: "muted", text: t});
  const shared = panel("Board members shared between your organisations", "Current roles, matched by register ID.",
    d.shared.length ? table(["Organisation", "Organisation", ["People", "num"]], d.shared.map(s =>
      [linkBtn(s.a, () => openEntity(s.a_id)), linkBtn(s.b, () => openEntity(s.b_id)), num(s.people)]))
      : none("None found by register ID. The same person can hold several IDs: check Review → Possible duplicates."));
  const control = panel("Control and ownership", "Around the organisations you added or seeded.",
    d.control.length ? table(["Who", ["Kind", "hide-sm"], "Of", ["Dates", "hide-sm"]], d.control.map(c =>
      [linkBtn(c.subject_name, () => openEntity(c.subject_id)), label(c.predicate), linkBtn(c.object_name, () => openEntity(c.object_id)),
       h("span", {class: "nowrap", text: dates(c)})]))
      : none("None recorded."));
  const moneyP = panel(`Money: donations, gifts, visits and payments (${d.money_total})`, "Largest first, by the figure in the record.",
    d.money.length ? table(["From", ["Kind", "hide-sm"], "To", ["Amount", "num"], ["Dates", "hide-sm"], ""], d.money.slice(0, 100).map(c =>
      [linkBtn(c.subject_name, () => openEntity(c.subject_id)), h("span", {class: "nowrap", text: label(c.predicate)}), linkBtn(c.object_name, () => openEntity(c.object_id)),
       h("span", {class: "num", text: money(c) ? "£" + money(c).toLocaleString("en-GB") : ""}), h("span", {class: "nowrap", text: dates(c)}), linkBtn("evidence", () => openClaim(c))]))
      : none("None."), "wide");
  const boards = panel("People on two or more boards now", "Every current board seat they hold, not only yours.",
    d.boards.length ? table(["Person", "Boards", ["", "num"]], d.boards.map(b =>
      [linkBtn(b.name, () => openEntity(b.id)), b.orgs.join("; "), num(b.orgs.length)])) : none("None."), "wide");
  main.replaceChildren(
    h("div", {class: "pagehead"}, h("h2", {text: "Overview"}),
      h("p", {class: "muted", text: "Sources: " + d.sources.map(([s, n]) => `${s} ${n.toLocaleString("en-GB")}`).join(" · ")})),
    tiles,
    h("div", {class: "dash"}, h("div", {class: "col"}, shared, moneyP), h("div", {class: "col"}, control, boards)));
}
const num = n => h("span", {class: "num", text: String(n)});
const dates = c => (c.start || c.end) ? `${c.start || "?"} – ${c.end || "now"}` : "";
function table(heads, rows, cls) {
  // heads: strings, or [text, className] to style a column (e.g. "num", "hide-sm")
  const hc = heads.map(x => Array.isArray(x) ? x[1] : "");
  return h("div", {class: "tablewrap"}, h("table", {class: cls || ""},
    h("thead", {}, h("tr", {}, heads.map((x, i) => h("th", {class: hc[i], text: Array.isArray(x) ? x[0] : x})))),
    h("tbody", {}, rows.map(r => h("tr", {}, r.map((c, i) => h("td", {class: (c && c.className === "num") ? "num" : hc[i]}, c)))))));
}

// ---------- your organisations ----------
const SOURCE_NAMES = {"charity-commission": "Charity Commission", "wikidata": "Wikidata", "wikipedia": "Wikipedia"};
const leanTag = l => h("span", {class: "tag lean" + (l.kind === "described_as" ? " soft" : ""), title:
  l.kind === "described_as" ? `Wikipedia: “${l.quote}”` : `Wikidata: political ${l.kind}`, text: l.value});
function refreshOrgs() {
  const keep = [...main.querySelectorAll("input,select")].map(x => x.value);
  showOrgs().then(() => main.querySelectorAll("input,select").forEach((x, i) => { if (keep[i] !== undefined && [...(x.options || [{value: keep[i]}])].some(o => o.value === keep[i])) { x.value = keep[i]; x.dispatchEvent(new Event("change")); x.dispatchEvent(new Event("input")); } }));
}
async function showOrgs() {
  const d = await api("overview");
  const filter = h("input", {type: "search", placeholder: "Filter by name or mission", "aria-label": "Filter organisations"});
  const terms = [...new Set(d.mine.flatMap(o => o.leaning.map(l => l.value)))].sort();
  const lean = h("select", {"aria-label": "Political description"},
    h("option", {value: "", text: "Any political description"}), h("option", {value: "__any", text: "Has one from a source"}),
    h("option", {value: "__none", text: "None found"}), ...terms.map(t => h("option", {value: t, text: t})));
  const mine = [...new Set(d.mine.flatMap(o => o.tags))].sort();
  const tagSel = h("select", {"aria-label": "Your tags"},
    h("option", {value: "", text: "Any of your tags"}), h("option", {value: "__any", text: "Tagged by you"}),
    h("option", {value: "__none", text: "Not tagged yet"}), ...mine.map(t => h("option", {value: t, text: t})));
  const body = h("div");
  const draw = () => {
    const q = filter.value.toLowerCase();
    const rows = d.mine.filter(o => (o.name.toLowerCase().includes(q) || (o.mission && o.mission.text.toLowerCase().includes(q)))
      && (!lean.value || (lean.value === "__any" ? o.leaning.length : lean.value === "__none" ? !o.leaning.length : o.leaning.some(l => l.value === lean.value)))
      && (!tagSel.value || (tagSel.value === "__any" ? o.tags.length : tagSel.value === "__none" ? !o.tags.length : o.tags.includes(tagSel.value))));
    body.replaceChildren(h("p", {class: "muted", text: `${rows.length} shown.`}),
      table(["Organisation", "What it does", "Political description (sources)", "Your tags", ["Register IDs", "hide-sm"], ["Links", "num"], ["Board now", "num"], ["Money", "num"]], rows.map(o =>
      [linkBtn(o.name, () => openEntity(o.id)),
       o.mission ? h("span", {class: "mission"}, o.mission.text.length > 160 ? o.mission.text.slice(0, 157) + "…" : o.mission.text,
         h("span", {class: "muted", text: ` · ${SOURCE_NAMES[o.mission.source] || o.mission.source}`})) : h("span", {class: "muted", text: "not found"}),
       o.leaning.length ? h("span", {}, o.leaning.slice(0, 4).map(leanTag)) : h("span", {class: "muted", text: "none found"}),
       h("span", {}, o.tags.map(t => myTag(t)), btn(o.tags.length ? "edit" : "+ tag", () => openEntity(o.id, {focusTag: true}), "small quiet")),
       o.ids.filter(s => s !== "wikidata").join(", ") || h("span", {class: "muted", text: "none"}),
       num(o.links), num(o.board_now), num(o.money)])));
  };
  filter.addEventListener("input", draw);
  lean.addEventListener("change", draw);
  tagSel.addEventListener("change", draw);
  draw();
  const anyFacts = d.mine.some(o => o.mission || o.leaning.length);
  main.replaceChildren(h("h2", {text: `Your organisations (${d.mine.length})`}),
    h("p", {class: "muted", text: "The ones you added or seeded. A political description is what a source says, with its quote: hover a tag, or open the organisation. Interlock doesn’t judge leaning itself. Registered charities must not be party-political, whatever their reputation."}),
    anyFacts ? "" : h("p", {class: "card", text: "No missions or political descriptions yet: run “Fetch profiles” in Update data, or `interlock profile`."}),
    h("div", {class: "row"}, filter, lean, tagSel), body);
}

// ---------- search ----------
async function showSearch() {
  const q = h("input", {type: "search", placeholder: "Name contains…", "aria-label": "Search names"});
  const type = h("select", {"aria-label": "Type"}, [["", "Anyone"], ["person", "People"], ["org", "Organisations"]].map(([v, t]) => h("option", {value: v, text: t})));
  const res = h("div");
  const run = async () => {
    try {
      const rows = await api("entities", {q: q.value, type: type.value, limit: 300});
      res.replaceChildren(h("p", {class: "muted", text: rows.length === 300 ? "Showing the 300 most-linked matches." : `${rows.length} match${rows.length === 1 ? "" : "es"}, most-linked first.`}),
        table(["Name", ["Type", "hide-sm"], ["Links", "num"], ["Status", "hide-sm"], ["Found via", "hide-sm"]], rows.map(e =>
          [linkBtn(e.name, () => openEntity(e.id)), e.type === "org" ? "organisation" : e.type, num(e.links), e.status, e.added_by])));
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
function closeDetail() {
  const back = detail._opener; detail.hidden = true; detail.replaceChildren(); detail._opener = null;
  if (back && document.body.contains(back)) back.focus();
}
document.addEventListener("keydown", ev => { if (ev.key === "Escape" && !detail.hidden) closeDetail(); });
const SCHEMES = {"cc-trustee": "Charity Commission trustee", "cc-charity": "Charity Commission charity", "ch-officer": "Companies House officer",
  "ch-company": "Companies House company", "ch-psc": "Companies House controller", "wikidata": "Wikidata", "parl-member": "Parliament member",
  "parl-party": "Parliament party", "parl-text": "named in a register", "ec-donor": "Electoral Commission donor", "ec-entity": "Electoral Commission recipient"};
const schemeName = s => SCHEMES[s] || s;
const reviewTag = r => r === "confirmed" ? tag("confirmed by you", "ok") : r === "rejected" ? tag("rejected by you", "no") : null;
const GENERIC_RE = /^(an? )?((british|uk|united kingdom|english|london|scottish|welsh)[- ]based )?((british|uk|english|scottish|welsh) )?(think[- ]?tank|organi[sz]ation|charity|company)( (in|of|based in|from) (the )?(uk|united kingdom|england|london|britain))?\.?$/i;
const KIND_TITLES = {description: "Wikidata’s description", activities: "What it says it does (its own words, to the Charity Commission)",
  objects: "Its legal objects", summary: "Wikipedia’s summary"};
function about(e) {
  const f = e.facts || [];
  if (!f.length) return "";
  const by = k => f.filter(x => x.kind === k);
  const src = x => h("p", {class: "src"}, x.url ? ext(SOURCE_NAMES[x.source] || x.source, x.url) : (SOURCE_NAMES[x.source] || x.source), ` · ${x.licence} · retrieved ${x.retrieved.slice(0, 10)}`);
  const text = (k) => by(k).map(x => h("div", {class: "fact"}, h("h4", {text: KIND_TITLES[k]}),
    k === "objects" && x.value.length > 400 ? h("details", {}, h("summary", {text: x.value.slice(0, 200) + "…"}), h("p", {text: x.value})) : h("p", {text: x.value}), src(x)));
  const struct = [...by("alignment"), ...by("ideology")];
  const words = by("described_as");
  const web = by("website")[0];
  return h("section", {class: "about"}, h("h3", {text: "About"}),
    ...["activities", "summary", "description", "objects"].flatMap(k => k === "description" && by(k).every(x => GENERIC_RE.test(x.value.trim())) ? [] : text(k)),
    h("div", {class: "fact"}, h("h4", {text: "Political description"}),
      struct.length || words.length ? "" : h("p", {class: "muted", text: "None found in Wikidata or Wikipedia. That isn’t the same as neutral."}),
      ...struct.map(x => h("p", {}, leanTag(x), h("span", {class: "muted", text: ` political ${x.kind}, recorded in `}), ext("Wikidata", x.url))),
      ...[...new Set(words.map(x => x.quote))].map(q => { const ws = words.filter(x => x.quote === q);
        return h("div", {}, ws.map(leanTag), h("blockquote", {text: q}), src(ws[0])); }),
      h("p", {class: "muted small", text: "What sources say, not Interlock’s judgement. Words matched in Wikipedia’s text can be about something else in the sentence: read the quote."})),
    web ? h("p", {}, h("span", {class: "muted", text: "Website: "}), ext(web.value.replace(/^https?:\/\//, ""), web.value.startsWith("http") ? web.value : "https://" + web.value)) : "");
}
const myTag = (t, onRemove) => h("span", {class: "tag mine", title: "Your tag"}, t,
  onRemove ? h("button", {type: "button", class: "x", "aria-label": `Remove your tag ${t}`, text: "×", on: {click: onRemove}}) : "");
function tagBlock(e, focus) {
  const listId = "alltags";
  const input = h("input", {type: "text", list: listId, placeholder: "e.g. centre-right, check funding", "aria-label": "New tag", maxlength: "60"});
  const msg = h("span", {class: "err", role: "status"});
  const save = async (tag, remove) => {
    try { await post("tag", {id: e.id, tag, remove}); openEntity(e.id, {focusTag: !remove}); if (state.tab === "orgs") refreshOrgs(); }
    catch (err) { msg.textContent = err.message; }
  };
  input.addEventListener("keydown", ev => { if (ev.key === "Enter" && input.value.trim()) save(input.value); });
  const block = h("section", {class: "mytags"}, h("h3", {}, "Your tags ", h("span", {class: "muted small", text: "your own judgement, kept apart from the sources"})),
    h("p", {}, e.tags.length ? e.tags.map(t => myTag(t, () => save(t, true))) : h("span", {class: "muted", text: "None yet."})),
    h("div", {class: "row"}, input, btn("Add tag", () => input.value.trim() && save(input.value)), msg),
    h("datalist", {id: listId}, (e.all_tags || []).map(t => h("option", {value: t}))));
  if (focus) setTimeout(() => input.focus(), 0);
  return block;
}
async function openEntity(id, opts) {
  const opener = document.activeElement;
  detail.hidden = false;
  detail.replaceChildren(h("p", {class: "muted", text: "Loading…"}));
  let e;
  try { e = await api("entity", {id}); } catch (err) { return fail(detail, err); }
  const ids = h("ul", {class: "ids"}, e.ids.map(i => h("li", {}, h("span", {class: "muted", text: schemeName(i.scheme) + " "}),
    i.url ? ext(i.value, i.url) : h("code", {text: i.value}))));
  // Group links by kind and direction: "Directors (120)" for incoming, "Director of (3)" for outgoing.
  const groups = new Map();
  for (const c of e.claims) {
    const out = c.subject_id === e.id;
    const key = (out ? "out:" : "in:") + c.predicate;
    if (!groups.has(key)) groups.set(key, {out, predicate: c.predicate, items: []});
    groups.get(key).items.push(c);
  }
  const sorted = [...groups.values()].sort((a, b) => b.items.length - a.items.length);
  const linkRow = c => {
    const other = c.subject_id === e.id ? [c.object_name, c.object_id] : [c.subject_name, c.subject_id];
    return h("li", {class: c.review === "rejected" ? "decided" : ""},
      linkBtn(other[0], () => openEntity(other[1])), " ",
      h("span", {class: "muted", text: dates(c) || "no dates"}), h("br"),
      tag(c.source), c.confidence === "low" ? tag("low confidence", "low") : "", reviewTag(c.review),
      c.notes.length ? tag(`${c.notes.length} note${c.notes.length > 1 ? "s" : ""}`) : "",
      " ", linkBtn("evidence", () => openClaim(c, e.id)));
  };
  const sections = sorted.map(g => {
    const now = g.items.filter(c => !c.end), ended = g.items.filter(c => c.end);
    return h("section", {class: "lgroup"},
      h("h4", {}, g.out ? label(g.predicate) : label(g.predicate) + " this", h("span", {class: "muted", text: ` ${g.items.length}` + (ended.length ? `, ${ended.length} ended` : "")})),
      now.length ? h("ul", {class: "claims"}, now.map(linkRow)) : "",
      ended.length ? h("details", {}, h("summary", {text: `${ended.length} ended`}), h("ul", {class: "claims"}, ended.map(linkRow))) : "");
  });
  const removeArea = h("div", {class: "row"});
  const askRemove = () => removeArea.replaceChildren(
    h("span", {text: `Remove ${e.name} and its ${e.claims.length} links for good?`}),
    btn("Yes, remove", async () => {
      try { const r = await post("entity/remove", {id: e.id}); detail.replaceChildren(btn("Close", closeDetail, "close"), h("p", {class: "okmsg", text: `Removed, with ${r.claims} links and ${r.orphans} entities left unlinked.`})); show(state.tab); }
      catch (err) { fail(removeArea, err); }
    }, "danger"), btn("Cancel", () => removeArea.replaceChildren(btn("Remove from project…", askRemove, "quiet"))));
  removeArea.append(btn("Remove from project…", askRemove, "quiet"));
  const kind = e.type === "org" ? "Organisation" : e.type === "person" ? "Person" : "Entity";
  detail.replaceChildren(btn("Close", closeDetail, "close"),
    h("p", {class: "eyebrow", text: kind}), h("h2", {id: "detail-title", tabindex: "-1", text: e.name}),
    h("p", {class: "muted", text: `${e.status} · ${e.added_by === "user" ? "added by you" : e.added_by === "seed" ? "seeded by you" : "found via " + e.added_by} · #${e.id}`}),
    ids, e.type === "org" ? tagBlock(e, opts && opts.focusTag) : "", about(e),
    h("h3", {text: `${e.claims.length} link${e.claims.length === 1 ? "" : "s"}`}),
    ...(e.claims.length ? sections : [h("p", {class: "muted", text: "No links yet. Fetch them in Update data once this has a register ID."})]),
    notesBlock(e.notes, {entity_id: e.id}, () => openEntity(e.id)), removeArea);
  if (!(opts && opts.focusTag)) $("detail-title").focus();
  detail._opener = opener;
}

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
  const msg = h("p", {role: "status"});
  const box = h("div");
  const openForm = () => {
    const text = h("textarea", {"aria-label": "New note", placeholder: "What you checked, doubts, what to follow up"});
    box.replaceChildren(text, h("div", {class: "row"}, btn("Save note", async () => {
      if (!text.value.trim()) { msg.textContent = "Write something first."; return; }
      try { await post("note", {...target, text: text.value}); refresh(); } catch (err) { msg.className = "err"; msg.textContent = err.message; }
    }, "primary"), btn("Cancel", () => box.replaceChildren(addBtn))));
    text.focus();
  };
  const addBtn = btn("Add a note", openForm);
  box.append(addBtn);
  return h("div", {class: "notes"}, h("h3", {text: notes.length ? `Your notes (${notes.length})` : "Your notes"}),
    notes.map(n => h("div", {class: "note"}, h("p", {text: n.text}),
      h("span", {class: "muted", text: n.created_at.slice(0, 16).replace("T", " ")}), " ",
      linkBtn("delete", async () => { try { await post("note/delete", {id: n.id}); refresh(); } catch (err) { msg.textContent = err.message; } }))),
    notes.length ? "" : h("p", {class: "muted", text: "Notes stay in this project and are deleted with it."}),
    box, msg);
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
  const subs = [["dups", "Possible duplicates"], ["links", "Money links to check"], ["suggest", "Name suggestions"], ["mentions", "Named in Parliament’s registers"]];
  const area = h("div");
  const counts = {};
  const bar = h("div", {class: "sub", role: "group", "aria-label": "Review queues"});
  const drawBar = () => bar.replaceChildren(...subs.map(([k, t]) => h("button", {type: "button", "aria-pressed": String(state.review === k),
    on: {click: () => { state.review = k; showReview(); }}}, t, counts[k] !== undefined ? h("span", {class: "count", text: String(counts[k])}) : "")));
  drawBar();
  main.replaceChildren(h("h2", {text: "Review"}),
    h("p", {class: "muted", text: "Interlock never treats a name match as the same person or organisation until you say so. Every decision is kept in the history."}),
    bar, area);
  // Counts for each queue: cheap ones from the project, the others from this session's last run.
  Promise.all([api("duplicates"), api("overview"), existingJob("suggest"), existingJob("mentions")]).then(([d, o, s, m]) => {
    counts.dups = d.length;
    counts.links = o.money.filter(c => c.review === "machine").length;
    if (s && s.result) counts.suggest = s.result.groups.filter(g => !g.decided).length;
    if (m && m.result) counts.mentions = m.result.orgs.filter(g => !g.decided).length;
    drawBar();
  }).catch(() => {});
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
  const side = (x) => h("div", {class: "side"}, linkBtn(x.name, () => openEntity(x.id)),
    h("ul", {class: "ids"}, (x.id_list || []).map(i => h("li", {class: "muted", text: schemeName(i.scheme)}))),
    (x.id_list || []).length ? "" : h("p", {class: "muted", text: "no register ID"}));
  const draw = () => area.replaceChildren(
    h("p", {text: "Each pair may be one person or organisation recorded twice, in different registers. Open either name to compare their links. Merging joins them; “Not the same” is remembered."}),
    h("p", {class: "muted", text: pairs.length ? `${pairs.length} pairs, controlling bodies first.` : "No suggestions."}),
    h("div", {class: "cards"}, ...pairs.slice(0, shown).map(p => {
      const msg = h("span", {role: "status"});
      const done = t => { p.done = t; draw(); };
      return h("div", {class: "card pair" + (p.done ? " decided" : "")},
        h("div", {class: "sides"}, side(p.a), h("span", {class: "vs", "aria-hidden": "true", text: "≈"}), side(p.b)),
        h("p", {class: "muted", text: "Why: " + p.why}),
        p.done ? h("p", {}, tag(p.done, "ok")) : h("div", {class: "row"},
          btn("Same: merge", async () => { try { await post("merge", {keep: p.a.id, drop: p.b.id}); done("merged"); } catch (err) { msg.textContent = err.message; } }, "primary"),
          btn("Not the same", async () => { try { await post("duplicates/dismiss", {a: p.a.id, b: p.b.id}); done("dismissed"); } catch (err) { msg.textContent = err.message; } }),
          msg));
    })),
    shown < pairs.length ? btn(`Show 50 more (${pairs.length - shown} left)`, () => { shown += 50; draw(); }) : "");
  draw();
}

const money = c => { const m = [...(c.quote || "").matchAll(/£([0-9][0-9,]*(?:\.[0-9]+)?)/g)].map(x => +x[1].replace(/,/g, "")); return m.length ? Math.max(...m) : null; };
async function reviewLinks(area) {
  const d = await api("overview");
  const open = d.money.filter(c => c.review === "machine");
  const errLine = h("p", {class: "err", role: "status"});
  const draw = () => area.replaceChildren(
    h("p", {text: "Donations, gifts, visits and payments, largest first. Open the evidence to check the record, then confirm or reject it here."}),
    h("p", {class: "muted", text: `${open.filter(c => !c.done).length} not yet reviewed.`}),
    errLine,
    open.length ? table(["From", ["Kind", "hide-sm"], "To", ["Amount", "num"], "", ""], open.slice(0, 150).map(c => {
      const decide = st => async () => { try { await post("claim/review", {id: c.id, state: st}); c.done = st; draw(); } catch (err) { errLine.textContent = err.message; } };
      return [linkBtn(c.subject_name, () => openEntity(c.subject_id)), h("span", {class: "nowrap", text: label(c.predicate)}),
        linkBtn(c.object_name, () => openEntity(c.object_id)),
        h("span", {class: "num", text: money(c) ? "£" + money(c).toLocaleString("en-GB") : ""}),
        linkBtn("evidence", () => openClaim(c)),
        c.done ? tag(c.done, c.done === "confirmed" ? "ok" : "no")
               : h("span", {class: "nowrap"}, btn("Confirm", decide("confirmed"), "small"), " ", btn("Reject", decide("rejected"), "small"))];
    })) : h("p", {class: "muted", text: "Nothing waiting."}));
  draw();
}

// ---------- update data ----------
async function showUpdate() {
  const field = (lab, control, hint) => h("label", {class: "field"}, h("span", {class: "flabel", text: lab}), control, hint ? h("span", {class: "muted", text: hint}) : "");
  const depth = h("select", {}, [1, 2, 3].map(n => h("option", {value: String(n), text: `${n} step${n > 1 ? "s" : ""} out`})));
  const source = h("select", {}, [["", "All sources"], ["companies-house", "Companies House"], ["charity-commission", "Charity Commission"],
    ["parliament", "Parliament"], ["electoral-commission", "Donations register"], ["wikidata", "Wikidata (slow)"]].map(([v, t]) => h("option", {value: v, text: t})));
  const all = h("input", {type: "checkbox"});
  const max = h("input", {type: "number", value: "100", min: "1", max: "1000"});
  const log = h("div", {class: "log", hidden: true});
  const go = btn("Fetch links", async () => {
    go.disabled = true; log.hidden = false; log.textContent = "Starting…";
    try {
      const job = await post("jobs", {kind: "expand", params: {depth: +depth.value, source: source.value, all: all.checked, max_lookups: +max.value}});
      const fin = await watchJob(job.id, j => { log.textContent = j.progress.join("\n"); log.scrollTop = log.scrollHeight; });
      log.textContent = fin.progress.join("\n") + (fin.error ? "\n" + fin.error : "");
    } catch (err) { log.textContent = err.message; }
    go.disabled = false;
  }, "primary");
  main.replaceChildren(h("h2", {text: "Update data"}),
    h("p", {class: "lead", text: "Fetch board seats, ownership, control and donations for the people and organisations you’ve confirmed."}),
    h("div", {class: "card form"},
      h("div", {class: "fields"},
        field("How far", depth, "1 step: their own links. 2 steps: the links of everyone they’re linked to."),
        field("From", source),
        field("Online lookups at most", max, "Cached answers (30 days) and the donations file don’t count.")),
      h("label", {class: "inline"}, all, "Start from every entity, not only the ones you confirmed (best with one source, such as the donations register)"),
      h("div", {class: "row"}, go)),
    h("div", {class: "card form"}, h("h3", {text: "Profiles"}),
      h("p", {class: "muted", text: "What each of your organisations says it does, and how Wikidata and Wikipedia describe its politics. About a minute for 130 organisations; cached for 30 days."}),
      h("div", {class: "row"}, btn("Fetch profiles", async ev => {
        const b2 = ev.target; b2.disabled = true; log.hidden = false; log.textContent = "Starting…";
        try {
          const job = await post("jobs", {kind: "profile", params: {}});
          const fin = await watchJob(job.id, j => { log.textContent = j.progress.join("\n"); });
          log.textContent = fin.progress.join("\n") + (fin.error ? "\n" + fin.error : "");
        } catch (err) { log.textContent = err.message; }
        b2.disabled = false;
      }))),
    log,
    h("p", {class: "muted", text: "Adding names, seeding from Wikidata and matching IDs (resolve) are still done on the command line."}));
}

// ---------- history ----------
const ACTIONS = {expand: "fetched links", link_id: "linked an ID", merge_confirmed: "confirmed a merge", confirm: "confirmed an ID", merge: "merged", review_claim: "reviewed a link",
  note_added: "added a note", tag_added: "added your tag", tag_removed: "removed your tag", profile: "fetched a profile", note_deleted: "deleted a note", duplicate_dismissed: "said not the same", suggestion_rejected: "rejected a suggestion",
  remove: "removed", add: "added", export: "exported", no_match: "marked no match", candidates: "found candidates"};
function describe(r) {
  const d = r.detail;
  if (r.action === "expand") return `${d.new_claims} new link${d.new_claims === 1 ? "" : "s"}, ${d.new_entities} new entit${d.new_entities === 1 ? "y" : "ies"}` + (d.source ? ` from ${d.source}` : "");
  if (r.action === "review_claim") return `link #${r.target_id} → ${d.state}` + (d.reason && d.reason !== "via app" ? ` (${d.reason})` : "");
  if (r.action === "merge") return `#${d.merged} into #${r.target_id}`;
  if (r.action === "link_id" || r.action === "confirm") return `${schemeName(d.scheme)} ${d.value ?? ""}` + (d.via ? ` via ${d.via}` : "");
  return Object.entries(d).filter(([, v]) => v !== null && v !== undefined).map(([k, v]) => `${label(k)}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(", ");
}
async function showHistory() {
  const rows = await api("history", {limit: 1000});
  const routine = r => r.action === "expand" && !r.detail.new_claims;
  const all = h("input", {type: "checkbox"});
  const body = h("div");
  const draw = () => {
    const list = rows.filter(r => all.checked || !routine(r)).slice(0, 300);
    body.replaceChildren(table(["When", "What", "Details"], list.map(r => [
      h("span", {class: "nowrap", text: r.at.replace("T", " ").slice(0, 16)}),
      r.target_type === "entity" && r.target_id && r.action !== "remove" ? linkBtn(ACTIONS[r.action] || label(r.action), () => openEntity(r.target_id)) : (ACTIONS[r.action] || label(r.action)),
      h("span", {class: "muted", text: describe(r).slice(0, 180)})])));
  };
  all.addEventListener("change", draw);
  draw();
  main.replaceChildren(h("h2", {text: "History"}),
    h("p", {class: "muted", text: "Every change and decision in this project, newest first. The log can’t be edited."}),
    h("label", {class: "inline"}, all, `Show lookups that found nothing new (${rows.filter(routine).length})`), body);
}

loadProjects().then(() => show("overview")).catch(err => fail(main, err));
})();
