"use strict";

// Small helper: el("p", {class: "soft"}, "text", child). Text is always added as text, never as HTML.
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "value") node.value = value;
    else if (key === "checked") node.checked = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat(3).filter((c) => c !== null && c !== undefined && c !== false && c !== ""));
  return node;
}

const main = document.getElementById("main");
const drawer = document.getElementById("drawer");
let options = null;
let view = 0; // rises on every page change so a slow reply can't draw over a newer page
let toastTimer;

function remember(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(key) || "";
    localStorage.setItem(key, value);
  } catch { /* storage can be blocked */ }
  return value || "";
}

async function api(path, { method = "GET", body, form } = {}) {
  const headers = { "X-Name": encodeURIComponent(remember("name")) };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let reply;
  try {
    reply = await fetch("/api/" + path, { method, headers, body: form || (body === undefined ? undefined : JSON.stringify(body)) });
  } catch {
    throw new Error("The server can't be reached. Check your connection and try again.");
  }
  if (reply.status === 401) { location.href = "/login"; throw new Error("Sign in first."); }
  const data = await reply.json().catch(() => ({}));
  if (!reply.ok) throw new Error(data.error || (data.detail ? "Something in that form isn't valid." : "Something went wrong on the server. Try again."));
  return data;
}

function toast(message) {
  const box = document.getElementById("toast");
  box.textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.textContent = ""; }, 5000);
}
const attempt = (work) => async (...args) => { try { await work(...args); } catch (error) { toast(error.message); } };

const plural = (n, one, many = one + "s") => `${n.toLocaleString("en-IN")} ${n === 1 ? one : many}`;
const when = (iso) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
const day = (iso) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
const isOpen = (task) => !["resolved", "dismissed"].includes(task.status);

function dueText(task) {
  if (!isOpen(task)) return `Closed ${day(task.resolved_at)}`;
  const minutes = Math.round((new Date(task.due_at) - Date.now()) / 60000);
  const size = Math.abs(minutes);
  const span = size < 60 ? plural(size, "minute") : size < 2880 ? plural(Math.round(size / 60), "hour") : plural(Math.round(size / 1440), "day");
  return minutes < 0 ? `${span} overdue` : `Due in ${span}`;
}
const level = (p) => el("span", { class: `level p${p}` }, options.priorities[p]);
const pill = (status) => el("span", { class: `pill ${status}` }, options.statuses[status]);
const select = (attrs, items, value) => el("select", { ...attrs, value: undefined }, items.map(([v, label]) => {
  const option = el("option", { value: v }, label);
  if (String(v) === String(value)) option.selected = true;
  return option;
}));

function metaOf(task) {
  return el("span", { class: "meta" },
    task.location && el("span", {}, task.location), el("span", {}, task.category_label),
    task.reports > 1 && el("span", {}, plural(task.reports, "report")), el("span", {}, task.assignee || "Not assigned"));
}
function taskRow(task) {
  return el("button", { class: "row", type: "button", onclick: () => openTask(task.id) },
    el("span", {}, el("span", { class: "name" }, task.title), metaOf(task)),
    el("span", { class: `due${task.overdue ? " late" : ""}` }, dueText(task)), el("span", {}, pill(task.status)));
}

// Tasks ------------------------------------------------------------------------------------------------------------

const filter = { status: "open", team: "", search: "" };
async function tasksPage(mine) {
  const list = el("div");
  const first = el("div");
  const tabs = [["open", "Open"], ["overdue", "Overdue"], ["waiting", "Waiting"], ["closed", "Closed"]];
  const heading = el("p", { class: "soft" });
  let run = 0;
  const load = attempt(async () => {
    const turn = ++run;
    const query = () => new URLSearchParams({ ...filter, limit: 100 });
    const data = await api("tasks?" + query());
    if (mine !== view || turn !== run) return;
    buttons.forEach((b) => b.setAttribute("aria-pressed", b.dataset.status === filter.status));
    exporter.href = "/api/tasks.csv?" + new URLSearchParams({ status: filter.status, team: filter.team });
    heading.textContent = `${plural(data.total, "task")}, most urgent first`;
    if (filter.status === "closed") heading.textContent = `${plural(data.total, "closed task")}, latest first`;
    const plain = filter.status === "open" && !filter.search;
    const top = plain ? data.tasks.find((t) => t.status !== "waiting") : null;
    first.replaceChildren(...(top ? [firstCard(top)] : []));
    if (!data.total) return list.replaceChildren(await nothing());
    const shown = [...data.tasks];
    const draw = () => {
      const groups = filter.status === "closed" ? [[null, shown]] : [1, 2, 3, 4].map((p) => [p, shown.filter((t) => t.priority === p)]);
      list.replaceChildren(...groups.filter(([, items]) => items.length).map(([p, items]) =>
        el("section", { class: `group p${p || 0}` }, p && el("h2", {}, options.priorities[p], el("span", {}, hint(p))),
          el("div", { class: "sheet" }, items.map(taskRow)))));
      if (shown.length < data.total) {
        list.append(el("button", { class: "button more", onclick: attempt(async () => {
          const q = query(); q.set("offset", shown.length);
          shown.push(...(await api("tasks?" + q)).tasks); draw();
        }) }, `Show more (${(data.total - shown.length).toLocaleString("en-IN")} left)`));
      }
    };
    draw();
  });
  const hours = (await api("settings")).due_hours;
  const hint = (p) => `within ${hours[p] % 24 || hours[p] < 48 ? plural(hours[p], "hour") : plural(hours[p] / 24, "day")}`;
  const buttons = tabs.map(([status, label]) => el("button", { type: "button", "data-status": status, onclick: () => { filter.status = status; load(); } }, label));
  const exporter = el("a", { class: "button", href: "/api/tasks.csv", download: true }, "Download list");
  let typing;
  main.replaceChildren(
    el("div", { class: "head" }, el("div", {}, el("h1", {}, "Tasks"), heading), exporter), first,
    el("div", { class: "tools" }, el("div", { class: "tabs", role: "group", "aria-label": "Show" }, buttons),
      select({ "aria-label": "Team", onchange: (e) => { filter.team = e.target.value; load(); } }, [["", "All teams"], ...options.teams.map((t) => [t, t])], filter.team),
      el("input", { type: "search", placeholder: "Search title, place, person or number", "aria-label": "Search tasks", value: filter.search,
        oninput: (e) => { clearTimeout(typing); typing = setTimeout(() => { filter.search = e.target.value; load(); }, 250); } })), list);
  refresh = load;
  await load();
}
async function nothing() {
  if (filter.search || filter.team || filter.status !== "open") {
    return el("div", { class: "empty" }, el("h2", {}, "No tasks match"), el("p", { class: "soft" }, "Try another view, team or search."));
  }
  const { feedback } = await api("summary");
  return feedback
    ? el("div", { class: "empty" }, el("h2", {}, "Everything is dealt with"), el("p", { class: "soft" }, "New tasks appear here as feedback comes in."))
    : el("div", { class: "empty" }, el("h2", {}, "Add your first feedback"), el("p", { class: "soft" }, "Upload reviews, complaints and staff notes in bulk. Each problem becomes a task with a priority, a team and a due time."), el("a", { class: "button primary", href: "#/import" }, "Add feedback"));
}
function firstCard(task) {
  const start = attempt(async () => { await api("tasks/" + task.id, { method: "PATCH", body: { status: "in_progress" } }); toast("Started"); refresh(); });
  return el("section", { class: `first p${task.priority}` },
    el("div", {}, el("h2", {}, `Do this first, ${dueText(task).toLowerCase()}`), el("p", { class: "title" }, task.title),
      el("p", { class: "why" }, [task.team, task.location].filter(Boolean).join(", ") + ". " + task.reasons.join(". ") + ".")),
    el("div", { class: "do" }, task.status === "new" && el("button", { class: "button primary", onclick: start }, "Start"),
      el("button", { class: `button${task.status === "new" ? "" : " primary"}`, onclick: () => openTask(task.id) }, "Open task")));
}

// One task ---------------------------------------------------------------------------------------------------------

let refresh = () => {};
async function openTask(id) {
  try { drawTask(await api("tasks/" + id)); } catch (error) { return toast(error.message); }
  if (!drawer.open) drawer.showModal();
}
function drawTask(task) {
  const save = async (changes, message) => {
    drawTask(await api("tasks/" + task.id, { method: "PATCH", body: changes }));
    toast(message); refresh();
  };
  const change = (key, message, convert = (v) => v) => attempt(async (event) => {
    try { await save({ [key]: convert(event.target.value) }, message); } catch (error) { drawTask(task); throw error; }
  });
  const local = (iso) => { const d = new Date(iso); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };
  const closing = el("div");
  const askClose = (status) => {
    const note = el("textarea", { required: true, maxlength: 2000 });
    const done = status === "resolved";
    closing.replaceChildren(el("form", { class: "closing", onsubmit: attempt(async (e) => { e.preventDefault(); await save({ status, note: note.value }, done ? "Resolved" : "Dismissed"); }) },
      el("label", {}, done ? "What was done?" : "Why is no action needed?", note),
      el("div", { class: "acts" }, el("button", { class: "button primary" }, done ? "Resolve" : "Dismiss"),
        el("button", { class: "button", type: "button", onclick: () => closing.replaceChildren() }, "Cancel"))));
    note.focus();
  };
  const set = (status, label) => el("button", { class: "button", onclick: attempt(() => save({ status }, options.statuses[status])) }, label);
  const note = el("textarea", { "aria-label": "Note", placeholder: "Add a note for the team", maxlength: 2000 });
  const actions = isOpen(task)
    ? [el("button", { class: "button primary", onclick: () => askClose("resolved") }, "Resolve"),
      task.status !== "in_progress" && set("in_progress", task.status === "new" ? "Start" : "Continue"),
      task.status !== "waiting" && set("waiting", "Set to waiting"),
      el("button", { class: "button", onclick: () => askClose("dismissed") }, "Dismiss")]
    : [set("new", "Reopen")];
  const split = (entry) => attempt(async () => {
    const made = await api(`feedback/${entry.id}/task`, { method: "POST", body: { category: entry.category, priority: entry.priority } });
    toast(`Moved to task ${made.id}`); drawTask(made); refresh();
  });
  drawer.replaceChildren(el("div", { class: "task" },
    el("div", { class: "top" }, el("div", {}, el("p", {}, `Task ${task.id}, `, level(task.priority)), el("h1", {}, task.title)),
      el("button", { class: "button", onclick: () => drawer.close() }, "Close")),
    el("p", {}, pill(task.status), " ", el("span", { class: `due${task.overdue ? " late" : ""}` }, dueText(task))),
    task.resolution && el("div", { class: "closing" }, el("h2", {}, "Outcome"), el("p", {}, task.resolution)),
    el("div", { class: "acts" }, actions), closing,
    el("div", { class: "fields" },
      el("label", {}, "Priority", select({ onchange: change("priority", "Priority changed", Number) }, Object.entries(options.priorities), task.priority)),
      el("label", {}, "Team", select({ onchange: change("team", "Team changed") }, options.teams.map((t) => [t, t]), task.team)),
      el("label", {}, "Assigned to", el("input", { value: task.assignee, maxlength: 80, onchange: change("assignee", "Assigned") })),
      isOpen(task) && el("label", {}, "Due", el("input", { type: "datetime-local", value: local(task.due_at), onchange: change("due_at", "Due time changed", (v) => v && new Date(v).toISOString()) })),
      isOpen(task) && el("label", {}, "Work on it on", el("input", { type: "date", value: task.planned_for || "", onchange: change("planned_for", "Schedule changed") }))),
    el("section", {}, el("h2", {}, "Why this priority"), el("ul", { class: "why" }, task.reasons.map((r) => el("li", {}, r)))),
    el("section", {}, el("h2", {}, task.reports === 1 ? "What was reported" : `${plural(task.reports, "report")} of this`),
      task.feedback.map((f) => el("div", { class: "quote" }, el("p", {}, f.text),
        el("p", { class: "soft small" }, [f.author, f.channel, f.rating !== null && `${f.rating} out of 5`, day(f.reported_at)].filter(Boolean).join(", ")),
        task.reports > 1 && el("button", { class: "link small", onclick: split(f) }, "Not the same problem? Give it its own task"))),
      task.reports > task.feedback.length && el("p", { class: "soft small" }, `Showing the latest ${task.feedback.length}.`)),
    el("form", { class: "closing", onsubmit: attempt(async (e) => { e.preventDefault(); if (note.value.trim()) await save({ note: note.value }, "Note added"); }) }, note, el("div", {}, el("button", { class: "button" }, "Add note"))),
    el("section", {}, el("h2", {}, "History"), el("ul", { class: "log" }, task.history.map((h) =>
      el("li", {}, el("span", { class: "soft" }, when(h.at)), el("span", {}, (h.kind === "due" ? `Due time changed to ${when(h.detail.split(" ").pop())}` : h.detail) + (h.who ? `, by ${h.who}` : ""))))))));
}

// Schedule ---------------------------------------------------------------------------------------------------------

let planTeam = "";
async function planPage(mine) {
  const body = el("div");
  const load = attempt(async () => {
    const plan = await api("plan?" + new URLSearchParams({ team: planTeam }));
    if (mine !== view) return;
    const name = (iso) => {
      const date = new Date(iso + "T12:00:00");
      const gap = Math.round((date - new Date(plan.today + "T12:00:00")) / 864e5);
      const full = date.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
      return [gap === 0 ? "Today" : gap === 1 ? "Tomorrow" : date.toLocaleDateString("en-IN", { weekday: "long" }), full];
    };
    if (!plan.days.length) return body.replaceChildren(el("div", { class: "empty" }, el("h2", {}, "Nothing to schedule"), el("p", { class: "soft" }, "Open tasks are placed on days here automatically.")));
    const sections = plan.days.map((d, i) => {
      const [title, date] = name(d.date);
      const rows = el("div", { class: "sheet" });
      const fill = (n) => {
        rows.replaceChildren(...d.tasks.slice(0, n).map((t) => el("button", { class: "row", type: "button", onclick: () => openTask(t.id) },
          level(t.priority), el("span", {}, el("span", { class: "name" }, t.title), el("span", { class: "meta" }, el("span", {}, t.team), t.location && el("span", {}, t.location), el("span", {}, t.assignee || "Not assigned"), t.fixed && el("span", {}, "Day set by hand"))),
          el("span", { class: `due${t.overdue || t.late ? " late" : ""}` }, t.overdue ? dueText(t) : t.late ? "Misses its due time" : dueText(t)))));
        if (d.tasks.length > n) rows.append(el("button", { class: "button", onclick: () => fill(d.tasks.length) }, `Show all ${d.tasks.length}`));
      };
      fill(i < 2 ? 25 : 10);
      return el("section", { class: "day" }, el("h2", {}, title, el("span", {}, date), el("span", {}, plural(d.tasks.length, "task"))), rows);
    });
    const shown = 14;
    body.replaceChildren(...(plan.late ? [el("p", { class: "notice" }, `${plural(plan.late, "task")} can't be finished by the due time at the current daily limits. Raise a team's limit in Settings, or move work to another team.`)] : []), ...sections.slice(0, shown));
    if (sections.length > shown) {
      const more = el("button", { class: "button more", onclick: () => more.replaceWith(...sections.slice(shown)) }, `Show ${plural(sections.length - shown, "later day")}`);
      body.append(more);
    }
  });
  main.replaceChildren(el("div", { class: "head" }, el("div", {}, el("h1", {}, "Schedule"), el("p", { class: "soft" }, "Open tasks spread over working days, most urgent first. To move one, open it and pick a day.")),
    select({ "aria-label": "Team", onchange: (e) => { planTeam = e.target.value; load(); } }, [["", "All teams"], ...options.teams.map((t) => [t, t])], planTeam)), body);
  refresh = load;
  await load();
}

// Feedback ---------------------------------------------------------------------------------------------------------

const look = { kind: "", search: "" };
async function feedbackPage(mine) {
  const list = el("div", { class: "sheet" });
  const foot = el("div");
  const count = el("p", { class: "soft" });
  let run = 0;
  const load = attempt(async (offset = 0) => {
    const turn = ++run;
    const data = await api("feedback?" + new URLSearchParams({ ...look, limit: 50, offset }));
    if (mine !== view || turn !== run) return;
    if (!offset) list.replaceChildren();
    count.textContent = plural(data.total, "entry", "entries");
    list.append(...data.feedback.map((f) => entryRow(f, load)));
    if (!data.total) list.append(el("div", { class: "empty" }, el("h2", {}, "Nothing here"), el("p", { class: "soft" }, look.kind === "unclear" ? "Entries that couldn't be sorted automatically wait here for you." : "Everything you import is listed here, including praise.")));
    const shown = offset + data.feedback.length;
    foot.replaceChildren(...(shown < data.total ? [el("button", { class: "button more", onclick: () => load(shown) }, "Show more")] : []));
  });
  let typing;
  main.replaceChildren(el("div", { class: "head" }, el("div", {}, el("h1", {}, "Feedback"), count)),
    el("div", { class: "tools" }, select({ "aria-label": "Type", onchange: (e) => { look.kind = e.target.value; load(); } }, [["", "All types"], ...Object.entries(options.kinds)], look.kind),
      el("input", { type: "search", placeholder: "Search words, place or source", "aria-label": "Search feedback", value: look.search, oninput: (e) => { clearTimeout(typing); typing = setTimeout(() => { look.search = e.target.value; load(); }, 250); } })), list, foot);
  refresh = () => load();
  await load();
}
function entryRow(f, reload) {
  const out = el("div", { class: "out" }, el("span", {}, options.kinds[f.kind]));
  if (f.task_id) out.append(el("button", { class: "link", onclick: () => openTask(f.task_id) }, `Task ${f.task_id}`));
  else {
    const form = () => {
      const category = select({}, Object.entries(options.categories), f.category);
      const priority = select({}, Object.entries(options.priorities), 3);
      out.replaceChildren(el("label", {}, "About", category), el("label", {}, "Priority", priority), el("button", { class: "button primary", onclick: attempt(async () => {
        await api(`feedback/${f.id}/task`, { method: "POST", body: { category: category.value, priority: Number(priority.value) } });
        toast("Task created"); reload();
      }) }, "Create task"));
    };
    out.append(el("button", { class: "link", onclick: form }, "Make a task"));
  }
  return el("article", { class: "entry" }, el("div", {}, el("p", { class: "words" }, f.text.length > 600 ? f.text.slice(0, 600) + "…" : f.text),
    el("p", { class: "meta" }, [f.location, f.channel, f.rating !== null && `${f.rating} out of 5`, day(f.reported_at)].filter(Boolean).map((x) => el("span", {}, x)))), out);
}

// Import -----------------------------------------------------------------------------------------------------------

async function importPage(mine) {
  const stage = el("div");
  const problems = el("div");
  const show = (data) => {
    problems.replaceChildren(...data.problems.map((p) => el("p", { class: "notice" }, p)));
    if (data.tables.length) confirmTables(data.tables, stage, mine);
  };
  const send = attempt(async (files) => {
    if (!files.length) return;
    const form = new FormData();
    for (const file of files) form.append("files", file);
    status.textContent = "Reading…";
    try { show(await api("import/preview", { method: "POST", form })); } finally { status.textContent = ""; picker.value = ""; }
  });
  const status = el("p", { role: "status" });
  const picker = el("input", { type: "file", multiple: true, hidden: true, accept: options.formats.join(","), onchange: (e) => send(e.target.files) });
  const drop = el("div", { class: "drop",
    ondragover: (e) => { e.preventDefault(); drop.classList.add("over"); }, ondragleave: () => drop.classList.remove("over"),
    ondrop: (e) => { e.preventDefault(); drop.classList.remove("over"); send(e.dataTransfer.files); } },
    el("p", {}, "Drop files here, or"), el("button", { class: "button primary", onclick: () => picker.click() }, "Choose files"), picker, status);
  const text = el("textarea", { placeholder: "Paste reviews, a WhatsApp chat export, emails or shift notes. One per line, or leave a blank line between longer ones." });
  const single = el("input", { type: "checkbox" });
  stage.append(el("div", { class: "ways" },
    el("section", { class: "panel" }, el("h2", {}, "Upload files"), drop, el("p", { class: "soft small" }, "Excel, CSV, JSON, Word, PDF, email (.eml), web page, text, or a ZIP of these. Several files at once is fine, up to 50 MB.")),
    el("section", { class: "panel" }, el("h2", {}, "Paste or type"), el("label", {}, "Feedback", text), el("label", { class: "check" }, single, "This is all one entry"),
      el("div", {}, el("button", { class: "button primary", onclick: attempt(async () => { if (!text.value.trim()) throw new Error("Paste some feedback first."); show(await api("import/text", { method: "POST", body: { text: text.value, one_entry: single.checked } })); }) }, "Continue")))));
  const past = el("div");
  main.replaceChildren(el("div", { class: "head" }, el("div", {}, el("h1", {}, "Add feedback"), el("p", { class: "soft" }, "Reviews, complaints, support tickets, call notes and staff notes can all go in together."))), problems, stage, past);
  refresh = () => {};
  const rows = await api("imports");
  if (mine !== view || !rows.length) return;
  past.replaceChildren(el("section", { style: "margin-top:2rem" }, el("h2", {}, "Earlier imports"), el("div", { class: "panel scroll" }, el("table", {},
    el("thead", {}, el("tr", {}, ["Name", "When", "Added", "Already there", "New tasks", "Result"].map((h) => el("th", {}, h)))),
    el("tbody", {}, rows.map((r) => el("tr", {}, el("td", {}, r.name), el("td", {}, when(r.created_at)), el("td", {}, String(r.added)), el("td", {}, String(r.duplicates)), el("td", {}, String(r.tasks)), el("td", {}, r.status === "failed" ? r.error : r.status === "running" ? "Working" : "Done"))))))));
}
function confirmTables(tables, stage, mine) {
  const forms = tables.map((t) => {
    const include = el("input", { type: "checkbox", checked: true });
    const plain = t.columns.length === 1;
    const picks = Object.fromEntries(Object.entries(options.fields).map(([key]) => [key, select({}, [["", "Not in this file"], ...t.columns.map((c) => [c, c])], t.mapping[key] || "")]));
    const channel = el("input", { placeholder: "Google reviews", maxlength: 60 });
    const place = el("input", { placeholder: "Koramangala store", maxlength: 120 });
    const node = el("section", { class: "panel table" }, el("label", { class: "check" }, include, el("h2", {}, `${t.name}: ${plural(t.rows, "entry", "entries")}`)),
      t.notes.map((n) => el("p", { class: "soft small" }, n)),
      el("div", { class: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, t.columns.map((c) => el("th", {}, c)))), el("tbody", {}, t.sample.map((r) => el("tr", {}, t.columns.map((c) => el("td", {}, r[c] || ""))))))),
      !plain && el("div", {}, el("h3", {}, "Check the columns"), el("div", { class: "fields" }, Object.entries(options.fields).map(([key, label]) => el("label", {}, label, picks[key])))),
      el("div", { class: "fields" }, el("label", {}, "Source, if the file doesn't say", channel), el("label", {}, "Location, if the file doesn't say", place)));
    return { node, read: () => ({ table: t.table, include: include.checked, channel: channel.value, location: place.value, mapping: Object.fromEntries(Object.entries(picks).map(([k, s]) => [k, s.value]).filter(([, v]) => v)) }) };
  });
  const go = el("button", { class: "button primary", onclick: async () => {
    go.disabled = true;
    try { await follow((await api("import", { method: "POST", body: { tables: forms.map((f) => f.read()) } })).imports, stage, mine); } catch (error) { toast(error.message); go.disabled = false; }
  } }, "Import");
  stage.replaceChildren(...forms.map((f) => f.node), el("div", { class: "acts more" }, go, el("button", { class: "button", onclick: route }, "Start over")));
}
async function follow(ids, stage, mine) {
  const bar = el("progress", { max: 1, value: 0 });
  const line = el("p", {}, "Sorting feedback…");
  stage.replaceChildren(el("section", { class: "panel" }, el("h2", {}, "Importing"), bar, line));
  for (;;) {
    const jobs = await Promise.all(ids.map((id) => api("imports/" + id)));
    if (mine !== view) return;
    const sum = (key) => jobs.reduce((n, j) => n + j[key], 0);
    bar.max = sum("total") || 1; bar.value = sum("done");
    line.textContent = `${sum("done").toLocaleString("en-IN")} of ${plural(sum("total"), "entry", "entries")}`;
    if (jobs.every((j) => j.status !== "running")) {
      const { by_kind: kinds } = await api("summary");
      const failed = jobs.filter((j) => j.status === "failed");
      stage.replaceChildren(el("section", { class: "panel" }, el("h2", {}, failed.length ? "Import stopped early" : "Import finished"),
        failed.map((j) => el("p", { class: "error" }, `${j.name}: ${j.error}`)),
        el("p", {}, `${plural(sum("added"), "entry", "entries")} added, which created ${plural(sum("tasks"), "new task")}.`),
        sum("duplicates") > 0 && el("p", { class: "soft" }, `${plural(sum("duplicates"), "entry was", "entries were")} already there, so skipped.`),
        sum("empty") > 0 && el("p", { class: "soft" }, `${plural(sum("empty"), "row")} had no feedback text.`),
        kinds.unclear > 0 && el("p", {}, `${plural(kinds.unclear, "entry", "entries")} in Feedback couldn't be sorted automatically. `, el("a", { href: "#/feedback", onclick: () => { look.kind = "unclear"; } }, "Look through them")),
        el("div", { class: "acts" }, el("a", { class: "button primary", href: "#/" }, "Go to tasks"), el("button", { class: "button", onclick: route }, "Add more"))));
      return;
    }
    await new Promise((r) => setTimeout(r, 600));
  }
}

// Overview ---------------------------------------------------------------------------------------------------------

async function overviewPage(mine) {
  const s = await api("summary");
  if (mine !== view) return;
  const bars = (items) => {
    const top = Math.max(1, ...items.map((i) => i[1]));
    return el("div", { class: "bars" }, items.map(([label, n, cls]) => el("div", { class: "bar" }, el("span", {}, label), el("span", {}, el("i", { class: cls, style: `width:${(n / top) * 100}%` })), el("b", {}, n.toLocaleString("en-IN")))));
  };
  const sorted = (o) => Object.entries(o).sort((a, b) => b[1] - a[1]);
  const line = el("p", { class: "sum" }, el("b", {}, plural(s.open, "task")), " open and ", el("b", {}, s.overdue ? `${s.overdue.toLocaleString("en-IN")} overdue` : "none overdue"), ". ",
    s.resolved_30_days ? `${plural(s.resolved_30_days, "task")} resolved in the last 30 days, ${Math.round((s.resolved_on_time / s.resolved_30_days) * 100)}% on time. Half took ${s.typical_hours < 1 ? "under an hour" : plural(s.typical_hours, "hour") + " or less"}.` : "Nothing has been resolved in the last 30 days.");
  const panel = (title, ...body) => el("section", { class: "panel" }, el("h2", {}, title), body);
  main.replaceChildren(el("div", { class: "head" }, el("h1", {}, "Overview")), line, el("div", { class: "two" },
    panel("Rising this week", s.rising.length ? el("div", { class: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, ["Problem", "Location", "This week", "Usual week"].map((h) => el("th", {}, h)))), el("tbody", {}, s.rising.map((r) => el("tr", {}, el("td", {}, r.category), el("td", {}, r.location || "Not given"), el("td", {}, String(r.this_week)), el("td", {}, String(r.usual))))))) : el("p", { class: "soft" }, "No problem is being reported clearly more often than in the four weeks before.")),
    panel("Open tasks by priority", bars([1, 2, 3, 4].map((p) => [options.priorities[p], s.by_priority[p] || 0, `p${p}`]))),
    panel("Open tasks by team", bars(sorted(s.by_team))), panel("Open tasks by subject", bars(sorted(s.by_category))),
    panel("All feedback by type", bars(Object.entries(options.kinds).map(([k, label]) => [label, s.by_kind[k] || 0]))),
    panel("Tasks by status", bars(Object.entries(options.statuses).map(([k, label]) => [label, s.by_status[k] || 0])))));
  refresh = () => overviewPage(mine);
}

// Settings ---------------------------------------------------------------------------------------------------------

async function settingsPage(mine) {
  const s = await api("settings");
  if (mine !== view) return;
  const number = (value, max) => el("input", { type: "number", min: 1, max, value, inputmode: "numeric" });
  const hours = Object.fromEntries([1, 2, 3, 4].map((p) => [p, number(s.due_hours[p], 8760)]));
  const daily = number(s.daily_capacity, 1000);
  const caps = Object.fromEntries(options.teams.map((t) => [t, el("input", { type: "number", min: 1, max: 1000, value: s.team_capacity[t] || "", placeholder: "Same as above" })]));
  const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].map((name, i) => [name, el("input", { type: "checkbox", checked: s.working_days.includes(i) })]);
  const zone = el("input", { value: s.timezone });
  const reopen = el("input", { type: "number", min: 0, max: 365, value: s.reopen_days });
  const name = el("input", { value: remember("name"), maxlength: 80, autocomplete: "name" });
  const error = el("p", { class: "error", role: "alert" });
  const word = el("input", { "aria-label": "Type DELETE to confirm", placeholder: "Type DELETE", autocomplete: "off" });
  const save = async (event) => {
    event.preventDefault(); error.textContent = "";
    remember("name", name.value.trim());
    try {
      await api("settings", { method: "PUT", body: { due_hours: Object.fromEntries(Object.entries(hours).map(([p, i]) => [p, i.value])), daily_capacity: daily.value,
        team_capacity: Object.fromEntries(Object.entries(caps).filter(([, i]) => i.value).map(([t, i]) => [t, i.value])), working_days: days.flatMap(([, box], i) => (box.checked ? [i] : [])), timezone: zone.value.trim(), reopen_days: reopen.value } });
      toast("Settings saved");
    } catch (problem) { error.textContent = problem.message; }
  };
  main.replaceChildren(el("div", { class: "head" }, el("h1", {}, "Settings")), el("div", { class: "settings" }, el("form", { class: "settings", onsubmit: save },
    el("section", { class: "panel" }, el("h2", {}, "You"), el("label", {}, "Your name, shown in task history on this device", name)),
    el("section", { class: "panel" }, el("h2", {}, "Hours allowed for each priority"), el("div", { class: "fields" }, [1, 2, 3, 4].map((p) => el("label", {}, options.priorities[p], hours[p]))), el("p", { class: "soft small" }, "Applies to new tasks. Existing due times stay as they are.")),
    el("section", { class: "panel" }, el("h2", {}, "Schedule"), el("label", {}, "Tasks a team can finish in a day", daily), el("h3", {}, "Different for a team"), el("div", { class: "fields" }, options.teams.map((t) => el("label", {}, t, caps[t]))),
      el("fieldset", { class: "days" }, el("legend", {}, "Working days"), days.map(([label, box]) => el("label", { class: "check" }, box, label))), el("label", {}, "Time zone", zone), el("label", {}, "Reopen a resolved task if it's reported again within this many days", reopen)),
    error, el("div", {}, el("button", { class: "button primary" }, "Save settings"))),
    el("section", { class: "panel" }, el("h2", {}, "Delete all feedback and tasks"), el("p", { class: "soft" }, "This can't be undone. Settings are kept."), el("div", { class: "acts" }, word, el("button", { class: "button danger", onclick: attempt(async () => { await api("data?confirm=" + encodeURIComponent(word.value), { method: "DELETE" }); word.value = ""; toast("Everything was deleted"); }) }, "Delete everything"))),
    options.password && el("div", {}, el("button", { class: "button", onclick: attempt(async () => { await api("logout", { method: "POST" }); location.href = "/login"; }) }, "Sign out"))));
  refresh = () => {};
}

// Start ------------------------------------------------------------------------------------------------------------

const pages = { "": tasksPage, plan: planPage, feedback: feedbackPage, import: importPage, overview: overviewPage, settings: settingsPage };
async function route() {
  const name = location.hash.replace(/^#\/?/, "");
  const page = pages[name] || tasksPage;
  const mine = ++view;
  document.querySelectorAll("#nav a").forEach((a) => (a.getAttribute("href") === "#/" + (pages[name] ? name : "") ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  try {
    options = options || (await api("options"));
    await page(mine);
    if (mine === view) { document.title = `${main.querySelector("h1").textContent}, Feedback Engine`; scrollTo(0, 0); }
  } catch (error) {
    if (mine === view) main.replaceChildren(el("div", { class: "empty" }, el("h2", {}, "This page didn't load"), el("p", {}, error.message), el("button", { class: "button", onclick: route }, "Try again")));
  }
}
drawer.addEventListener("click", (event) => { if (event.target === drawer) drawer.close(); });
addEventListener("hashchange", route);
setInterval(() => { if (!document.hidden && !drawer.open && location.hash.replace(/^#\/?/, "") === "" && scrollY < 200) refresh(); }, 60000);
route();
