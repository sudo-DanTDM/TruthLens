"use strict";
(() => {
  const { h, icon, api, toast, pct, score: shown, date, size } = TL;
  const box = document.getElementById("result"), id = box.dataset.id, own = box.dataset.own === "1";
  const section = (title, ...kids) => h("section", {}, h("h2", {}, title), kids);
  const facts = (pairs) => h("dl", { class: "kv" }, pairs.filter((p) => p && p[1] != null && p[1] !== "").map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]));

  function meter(name, score, note) {
    return h("div", { class: "meter" },
      h("div", { class: "meter-top" }, h("span", {}, name), h("span", {}, score == null ? "Not scored" : shown(score))),
      score == null ? null : h("div", { class: "track", role: "img", "aria-label": `${name}: ${shown(score)}. Under 40% is low, 70% or more is high.` },
        h("span"), h("span"), h("span"), h("i", { css: { left: `${score * 100}%` } })),
      h("small", {}, note));
  }

  function waiting(a) {
    let title = box.querySelector(".waiting h1"), bar = box.querySelector("progress"), text = box.querySelector(".waiting p");
    if (!bar) {
      title = h("h1"); bar = h("progress", { max: 100, value: 0, "aria-label": "Progress" }); text = h("p");
      box.replaceChildren(h("div", { class: "waiting" }, h("div", { class: "scan", "aria-hidden": "true" }, h("i")), title, bar, text));
    }
    if (title.textContent !== a.stage) title.textContent = a.stage;
    bar.value = a.progress;
    text.textContent = a.kind === "media" ? "Videos can take a minute or two. You can leave this page and find the result in your dashboard." : "This usually takes under half a minute.";
  }

  function stopped(a) {
    const again = a.kind === "media" ? "/detect/media" : "/detect/news";
    box.replaceChildren(h("div", { class: "waiting" },
      h("h1", {}, a.status === "unavailable" ? "Analysis unavailable" : "Analysis stopped"),
      h("p", {}, a.error), h("p", {}, a.status === "unavailable" ? "No result is shown, because TruthLens does not guess." : ""),
      h("a", { class: "btn", href: again }, "Try another"), actions(a)));
  }

  function actions(a) {
    return h("div", { class: "actions" },
      h("button", { class: "btn plain small", onclick: report }, icon("flag"), "Report"),
      h("button", { class: "btn plain small", onclick: remove }, icon("trash"), "Delete"));
  }
  async function remove() {
    if (!confirm("Delete this result and its file? This cannot be undone.")) return;
    try { await api(`/api/analyses/${id}`, { method: "DELETE" }); location.href = own ? "/dashboard" : "/admin"; } catch (e) { toast(e.message); }
  }
  const dialog = document.getElementById("report-dialog");
  const report = () => { dialog.returnValue = ""; dialog.showModal(); };
  dialog.addEventListener("close", async () => {
    if (dialog.returnValue !== "send") return;
    const f = dialog.querySelector("form").elements;
    try { await api(`/api/analyses/${id}/report`, { method: "POST", json: { reason: f.reason.value, note: f.note.value } }); f.note.value = ""; toast("Report sent. An administrator will review it."); }
    catch (e) { toast(e.message); }
  });

  function header(a) {
    return h("div", { class: `verdict b-${a.verdict}` },
      h("div", {}, h("p", { class: "subject" }, a.title), h("h1", { class: `v-${a.verdict}` }, icon(a.verdict), a.verdict_label), h("p", {}, a.summary)),
      h("div", { class: "conf" }, a.confidence == null ? "No confidence score: too little evidence" : [h("b", {}, pct(a.confidence)), "AI confidence, not proof"]));
  }

  function mediaMain(a) {
    const m = a.media, d = m.details, video = a.media_type === "video";
    const original = () => (video ? h("video", { src: m.original, controls: true, preload: "metadata" }) : h("img", { src: m.original, alt: "Uploaded picture" }));
    const marked = () => h("img", { src: m.annotated, alt: d.heat_map ? "Picture with faces outlined and the areas behind the score shaded" : "Picture with faces outlined" });
    const shot = h("div", { class: "shot" }, m.annotated ? marked() : original());
    const seg = m.annotated && h("div", { class: "seg shot-switch", role: "group", "aria-label": "View" },
      h("button", { "aria-pressed": "true", "data-kind": "marked" }, video ? "Key frame" : "Marked areas"), h("button", { "aria-pressed": "false", "data-kind": "original" }, "Original"));
    if (seg) TL.segment(seg, (k) => shot.replaceChildren(k === "marked" ? marked() : original()));
    const line = d.timeline && d.timeline.some((p) => p.score != null) && section("Score over time");
    if (line) Charts.timeline(line, d.timeline, 0.7);
    return [
      h("section", {}, seg && h("div", { class: "row" }, seg), shot,
        d.region && h("p", {}, d.region), d.limits && h("p", { class: "note warn" }, d.limits),
        d.missing.map((t) => h("p", { class: "note error" }, t))),
      section("Detector scores",
        meter("Face manipulation", m.forgery_score, m.forgery_score == null ? "No usable face, so this model did not decide anything."
          : video ? `Average over the frames that show the highest-scoring person. ${m.frames_analysed} frames were sampled.` : "Highest score among the faces found."),
        meter("AI-generated picture", m.ai_image_score, video ? "Built for still pictures, so on video it can raise doubt but not decide." : "Whether the whole picture looks like generator output."),
        d.faces.length > 1 && facts(d.faces.map((f, i) => [`Face ${i + 1}`, shown(f.score)]))),
      line,
      d.metadata && section("File details", h("ul", { class: "steps" }, d.metadata.notes.map((n) => h("li", {}, n)))),
    ];
  }

  function highlight(news) {
    const text = `${news.headline}\n${news.body}`.trim(), marks = [];
    news.details.language.patterns.forEach((p) => p.matches.forEach((m) => marks.push({ ...m, label: p.label })));
    marks.sort((a, b) => a.start - b.start);
    const out = []; let at = 0;
    for (const m of marks) {
      if (m.start < at) continue;
      out.push(text.slice(at, m.start), h("mark", { title: m.label }, text.slice(m.start, m.end))); at = m.end;
    }
    out.push(text.slice(at));
    return h("div", { class: "reading", tabindex: 0, role: "region", "aria-label": "Text with misleading language highlighted" }, out);
  }

  const STANCE = { contradicts: "Contradicts", supports: "Supports", related: "Related" };
  function newsMain(a) {
    const n = a.news, d = n.details;
    return [
      section("Claims and sources", d.claims.map((c) => h("div", { class: "claim" }, h("blockquote", {}, c.claim),
        c.evidence.length ? h("ul", { class: "ev" }, c.evidence.map((e) => h("li", {}, h("span", { class: `stance ${e.stance}` }, STANCE[e.stance]),
          h("div", {}, h("a", { href: e.url, target: "_blank", rel: "noopener noreferrer" }, e.title), e.text && h("div", {}, e.text),
            h("small", {}, [e.publisher, e.rating && `rated it "${e.rating}"`, e.date].filter(Boolean).join(", "))))))
          : h("p", {}, "No matching report was found in the sources that answered.")))),
      section("Language", d.language.patterns.length
        ? [highlight(n), h("dl", { class: "kv", css: { "margin-top": "1.2rem" } }, d.language.patterns.map((p) => [h("dt", {}, `${p.label} (${p.count})`), h("dd", {}, p.why)]))]
        : h("p", {}, "No sensational or misleading phrases were found.")),
      section("Text scores",
        meter("Fake-news writing style", n.classifier_score, n.classifier_score == null ? d.style_note : "Compares style with known fake articles. It does not check facts."),
        meter("Misleading language", n.language_score, "Based on the phrases highlighted above.")),
      d.missing.map((t) => h("p", { class: "note error" }, t)),
    ];
  }

  const NEWS_STATUS = { authentic: "Main claim reported by trusted sources", manipulated: "Contradicted by trusted sources", suspicious: "Not verified, warning signs found", inconclusive: "Not verified" };
  const MEDIA_STATUS = { authentic: "No manipulation found by the detectors", manipulated: "Manipulation signs found", suspicious: "Possible manipulation, not confirmed", inconclusive: "Could not be assessed" };
  function side(a) {
    const m = a.media, n = a.news;
    return [
      section("What to do next", h("ol", { class: "steps" }, a.next_steps.map((t) => h("li", {}, t)))),
      section("Details", facts([
        ["Category", a.kind === "media" ? (a.media_type === "video" ? "Deepfake check, video" : "Deepfake check, picture") : "News check"],
        ["Verification", n && n.details.satire ? "Published by a satire site" : (a.kind === "media" ? MEDIA_STATUS : NEWS_STATUS)[a.verdict]], ["Checked", date(a.finished_at)],
        m && ["Faces found", m.faces_found], m && ["Frames analysed", m.frames_analysed],
        m && ["Size", `${m.details.width} × ${m.details.height}, ${size(m.size)}`], m && ["SHA-256", m.sha256],
        n && n.url && ["Article", h("a", { href: n.url, target: "_blank", rel: "noopener noreferrer" }, n.details.domain)]])),
      n && section("Sources searched", h("dl", { class: "kv" }, n.details.sources.map((s) => [h("dt", {}, s.name), h("dd", {}, s.ok ? "Answered" : `Unavailable. ${s.message}`)]))),
      actions(a),
    ];
  }

  let errors = 0;
  async function poll() {
    let a;
    try { a = await api(`/api/analyses/${id}`); errors = 0; } catch (e) {
      if (++errors < 5) return setTimeout(poll, 3000);
      return box.replaceChildren(h("p", { class: "note error" }, e.message));
    }
    if (a.status === "queued" || a.status === "running") { waiting(a); return setTimeout(poll, 1000); }
    if (a.status !== "done") return stopped(a);
    const cols = h("div", { class: "cols" }, h("div", {}, a.kind === "media" ? mediaMain(a) : newsMain(a)), h("div", {}, side(a)));
    box.replaceChildren(header(a), cols);
  }
  poll();
})();
