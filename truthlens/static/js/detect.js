"use strict";
(() => {
  const { h, api, size } = TL;
  const error = document.getElementById("form-error"), go = document.getElementById("go");
  const fail = (text) => { error.textContent = text || ""; error.hidden = !text; };

  const media = document.getElementById("media-form");
  if (media) {
    const input = document.getElementById("file"), drop = document.getElementById("drop");
    const empty = drop.querySelector(".drop-empty"), preview = drop.querySelector(".drop-preview");
    const line = document.getElementById("file-line"), bar = document.getElementById("upload-bar");
    let file = null, link = null;

    const choose = (f) => {
      if (link) URL.revokeObjectURL(link);
      file = link = null;
      let problem = "";
      if (f) {
        const ext = f.name.split(".").pop().toLowerCase(), video = ext === "mp4";
        const limit = video ? 100 : 15;
        if (!["jpg", "jpeg", "png", "mp4"].includes(ext)) problem = "Choose a JPG or PNG picture, or an MP4 video.";
        else if (f.size > limit * 1048576) problem = `That ${video ? "video" : "picture"} is too large. The limit is ${limit} MB.`;
        else if (!f.size) problem = "That file is empty.";
        else {
          file = f; link = URL.createObjectURL(f);
          preview.replaceChildren(video ? h("video", { src: link, muted: true, preload: "metadata" }) : h("img", { src: link, alt: "Preview of the chosen picture" }));
          line.textContent = `${f.name} (${size(f.size)}). Click the preview to choose another file.`;
        }
      }
      fail(problem);
      empty.hidden = !!file; preview.hidden = line.hidden = !file; go.disabled = !file;
    };
    input.addEventListener("change", () => choose(input.files[0]));
    ["dragenter", "dragover"].forEach((n) => drop.addEventListener(n, (e) => { e.preventDefault(); drop.classList.add("over"); }));
    ["dragleave", "drop"].forEach((n) => drop.addEventListener(n, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
    drop.addEventListener("drop", (e) => { if (e.dataTransfer.files.length) choose(e.dataTransfer.files[0]); });

    media.addEventListener("submit", (e) => {
      e.preventDefault();
      if (!file) return;
      fail(); go.disabled = input.disabled = true; bar.hidden = false;
      const meter = bar.querySelector("progress"), body = new FormData(), xhr = new XMLHttpRequest();
      body.append("file", file);
      const done = (text) => { fail(text); go.disabled = input.disabled = false; bar.hidden = true; meter.value = 0; };
      xhr.open("POST", "/api/analyses/media");
      xhr.setRequestHeader("X-CSRFToken", document.querySelector("meta[name=csrf-token]").content);
      xhr.upload.onprogress = (p) => { if (p.lengthComputable) meter.value = (p.loaded / p.total) * 100; };
      xhr.onerror = () => done("The upload was interrupted. Check your connection and try again.");
      xhr.onload = () => {
        let data = {};
        try { data = JSON.parse(xhr.responseText); } catch { /* handled below */ }
        if (xhr.status === 202) location.href = data.url;
        else done(data.error || `The server answered with error ${xhr.status}.`);
      };
      xhr.send(body);
    });
  }

  const news = document.getElementById("news-form");
  if (news) {
    const tabs = [...news.querySelectorAll("[role=tab]")];
    const select = (tab) => {
      tabs.forEach((t) => {
        t.setAttribute("aria-selected", t === tab); t.tabIndex = t === tab ? 0 : -1;
        document.getElementById(t.getAttribute("aria-controls")).hidden = t !== tab;
      });
      fail();
    };
    tabs.forEach((t, i) => {
      t.addEventListener("click", () => select(t));
      t.addEventListener("keydown", (e) => {
        const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
        if (d) { const n = tabs[(i + d + tabs.length) % tabs.length]; select(n); n.focus(); }
      });
    });
    news.addEventListener("submit", async (e) => {
      e.preventDefault();
      const mode = tabs.find((t) => t.getAttribute("aria-selected") === "true").id, f = news.elements;
      const v = (n) => f[n].value.trim();
      let json, problem = "";
      if (mode === "t-headline") { json = { headline: v("headline") }; if (!json.headline) problem = "Enter a headline or claim."; }
      else if (mode === "t-article") { json = { headline: v("article_headline"), text: v("text") }; if (!json.text) problem = "Paste the article text."; }
      else { json = { url: v("url") }; if (!/^https?:\/\/\S+\.\S+/i.test(json.url)) problem = "Enter a full web address that starts with http:// or https://."; }
      if (problem) return fail(problem);
      fail(); go.disabled = true;
      try { location.href = (await api("/api/analyses/news", { method: "POST", json })).url; }
      catch (err) { fail(err.message); go.disabled = false; }
    });
  }
  /* A page restored with the Back button keeps its old state, so reset it. */
  addEventListener("pageshow", (e) => { if (e.persisted) location.reload(); });
})();
