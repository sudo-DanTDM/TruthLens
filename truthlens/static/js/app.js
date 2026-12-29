"use strict";
/* Shared helpers. Everything user-supplied is added as text, never as HTML. */
const TL = (() => {
  const SVG = "http://www.w3.org/2000/svg";
  function build(el, props, kids) {
    for (const [k, v] of Object.entries(props || {})) {
      if (v == null || v === false) continue;
      if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k === "class") el.setAttribute("class", v);
      else if (k === "css") for (const [p, val] of Object.entries(v)) el.style.setProperty(p, val);
      else el.setAttribute(k, v === true ? "" : v);
    }
    el.append(...kids.flat(3).filter((c) => c != null && c !== false).map((c) => (c instanceof Node ? c : String(c))));
    return el;
  }
  const h = (tag, props, ...kids) => build(document.createElement(tag), props, kids);
  const s = (tag, props, ...kids) => build(document.createElementNS(SVG, tag), props, kids);
  const icon = (name) => s("svg", { class: "icon", "aria-hidden": "true" }, s("use", { href: `/static/img/icons.svg#${name}` }));

  async function api(path, { method = "GET", json } = {}) {
    const headers = { "X-CSRFToken": document.querySelector("meta[name=csrf-token]").content };
    if (json) headers["Content-Type"] = "application/json";
    let resp;
    try {
      resp = await fetch(path, { method, headers, body: json ? JSON.stringify(json) : undefined });
    } catch {
      throw new Error("The server cannot be reached. Check your connection and try again.");
    }
    if (resp.status === 401) { location.href = `/login?next=${encodeURIComponent(location.pathname)}`; }
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.error || `The server answered with error ${resp.status}.`);
    return data;
  }
  function toast(text) {
    const t = h("div", { class: "toast" }, text);
    document.getElementById("toasts").append(t);
    setTimeout(() => t.remove(), 5000);
  }
  const pct = (v) => `${Math.round(v * 100)}%`;
  /* A model score is never shown as certain. */
  const score = (v) => (v > 0.99 ? "Over 99%" : v < 0.01 ? "Under 1%" : pct(v));
  const date = (iso) => new Date(iso).toLocaleString([], { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  const size = (b) => (b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);
  const STATES = { queued: "Waiting", running: "Analysing", failed: "Failed", unavailable: "Unavailable" };
  const tag = (item) => (item.verdict
    ? h("span", { class: `tag v-${item.verdict}` }, icon(item.verdict), item.verdict_label)
    : h("span", {}, STATES[item.status] || item.status));

  function table(heads, rows) {
    return h("div", { class: "scroll" }, h("table", {},
      h("thead", {}, h("tr", {}, heads.map((t) => h("th", { scope: "col" }, t)))), h("tbody", {}, rows)));
  }
  function pager(data, go) {
    if (data.pages <= 1) return null;
    return h("div", { class: "pager" },
      h("button", { class: "btn plain small", disabled: data.page <= 1, onclick: () => go(data.page - 1) }, "Previous"),
      `Page ${data.page} of ${data.pages}`,
      h("button", { class: "btn plain small", disabled: data.page >= data.pages, onclick: () => go(data.page + 1) }, "Next"));
  }
  /* A list that reloads itself: filter buttons, paging, errors. */
  function list(box, url, render, empty) {
    const params = {};
    let ticket = 0;
    async function load(page = 1) {
      const mine = ++ticket;
      try {
        const query = new URLSearchParams({ ...params, page });
        const data = await api(`${url}?${query}`);
        if (mine !== ticket) return;
        if (!data.items.length && page > 1) return load(page - 1);
        box.replaceChildren(...(data.items.length ? [render(data.items, () => load(page)), pager(data, load)].filter(Boolean)
          : [h("p", { class: "empty" }, empty)]));
      } catch (e) {
        if (mine === ticket) box.replaceChildren(h("p", { class: "note error" }, e.message));
      }
    }
    return { load, set(k, v) { params[k] = v; return load(); } };
  }
  function segment(group, change) {
    group.addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      group.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", x === b));
      change(b.dataset.kind);
    });
  }
  const totals = (box, pairs) => box.replaceChildren(...pairs.map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, v))));

  document.querySelector(".menu-btn").addEventListener("click", (e) => {
    const open = document.getElementById("nav").classList.toggle("open");
    e.currentTarget.setAttribute("aria-expanded", open);
  });
  document.querySelectorAll("form[data-confirm]").forEach((f) => f.addEventListener("submit", (e) => {
    if (!confirm(f.dataset.confirm)) e.preventDefault();
  }));
  return { h, s, icon, api, toast, pct, score, date, size, tag, table, list, segment, totals };
})();
