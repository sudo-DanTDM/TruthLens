"use strict";
(() => {
  const clip = document.getElementById("clip");
  let x = 50, y = 24, drift = null;
  const place = (nx, ny) => {
    x = Math.min(100, Math.max(0, nx)); y = Math.min(100, Math.max(0, ny));
    clip.style.setProperty("--x", `${x}%`); clip.style.setProperty("--y", `${y}%`);
  };
  const stop = () => { cancelAnimationFrame(drift); drift = null; };
  clip.addEventListener("pointermove", (e) => {
    stop();
    const r = clip.getBoundingClientRect();
    place(((e.clientX - r.left) / r.width) * 100, ((e.clientY - r.top) / r.height) * 100);
  });
  clip.addEventListener("pointerdown", (e) => clip.dispatchEvent(new PointerEvent("pointermove", e)));
  clip.addEventListener("keydown", (e) => {
    const d = { ArrowLeft: [-6, 0], ArrowRight: [6, 0], ArrowUp: [0, -8], ArrowDown: [0, 8] }[e.key];
    if (!d) return;
    e.preventDefault(); stop(); place(x + d[0], y + d[1]);
  });
  place(30, 24);
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  /* One pass over the story on load, then the lens rests until it is moved. */
  const path = [[12, 24], [68, 24], [30, 62], [30, 86], [30, 24]];
  const leg = 1300, start = performance.now() + 500;
  const step = (now) => {
    const t = Math.max(0, now - start) / leg, i = Math.floor(t);
    if (i >= path.length - 1) return;
    const k = t - i, ease = k * k * (3 - 2 * k), [a, b] = [path[i], path[i + 1]];
    place(a[0] + (b[0] - a[0]) * ease, a[1] + (b[1] - a[1]) * ease);
    drift = requestAnimationFrame(step);
  };
  drift = requestAnimationFrame(step);
})();
