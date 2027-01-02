// Copied from patternbook (github.com/Rubix982/patternbook, video/lib/timeline.js) by make.sh.
// video/lib/timeline.js — keeps video/render.mjs's contract for a scene page, plays it in a browser for previewing,
// and holds the small motion helpers. A classic script (not a module), so pages open straight from disk.
//
//   <script src="../lib/timeline.js"></script>
//   <script>
//     Timeline.film({
//       secs: 36,
//       setup: async () => { /* load data, build the DOM */ },
//       draw: (t, frame) => { /* set every element for time t (seconds); nothing may depend on wall-clock time */ },
//     });
//   </script>
//
// Filmed (the page is opened with ?render): sets window.__info, __frame and __ready, and waits for fonts.
// Previewed (opened normally): plays in real time and loops; space pauses, arrow keys step a frame, ?t=12.5 opens frozen
// at 12.5 s. The preview's time readout is marked data-audit-skip, so the render's text audit ignores it.
//
// The draw function gets time in seconds, not progress: write scenes as windows of time (ramp(t, 4, 4.6)), so a
// scene can move without rewriting the others.
(function () {
  const q = new URLSearchParams(location.search);
  const filming = q.has("render");

  // ---- numbers ---------------------------------------------------------------------------------------------------
  const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
  // 0 before a, 1 after b, linear between
  const ramp = (t, a, b) => (b <= a ? (t >= a ? 1 : 0) : clamp((t - a) / (b - a)));
  const lerp = (a, b, u) => a + (b - a) * u;
  // A seeded generator (mulberry32): the same seed always gives the same numbers, so every render is the same.
  const seeded = (seed) => () => {
    seed |= 0; seed = (seed + 0x6d2b79f5) | 0;
    let r = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    r = (r + Math.imul(r ^ (r >>> 7), 61 | r)) ^ r;
    return ((r ^ (r >>> 14)) >>> 0) / 4294967296;
  };

  // ---- easing ----------------------------------------------------------------------------------------------------
  // cubicOut and cubicInOut are what an unguided agent uses for everything (C-044: all three videos). They are here so
  // a page can use them on purpose, not by default. Prefer motion from the look's own process (T-062, video/README.md).
  const cubicOut = (u) => 1 - Math.pow(1 - clamp(u), 3);
  const cubicInOut = (u) => (u = clamp(u), u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2);
  // n equal jumps: a counter, a stamp coming down, a page turned in steps
  const steps = (u, n) => Math.min(n, Math.floor(clamp(u) * n)) / n;

  // How a hand moves a thing: slow, fast, slow, with no jolt at either end (Flash and Hogan 1985). 0 before a, 1 after b.
  const glide = (t, a, b) => { const u = ramp(t, a, b); return u * u * u * (10 - 15 * u + 6 * u * u); };

  // ---- handing over ------------------------------------------------------------------------------------------------
  // One scene should grow out of the one before it, not replace it. Rectangles are { x, y, w, h } in the frame's pixels:
  // place(sheet, between(CARD, PAGE, glide(t, 5, 6))) opens a card into a page; start from the rectangle of the thing
  // that caused the next scene (a button, a row, a word), found with rectOf.
  const between = (a, b, u) => ({ x: lerp(a.x, b.x, u), y: lerp(a.y, b.y, u), w: lerp(a.w, b.w, u), h: lerp(a.h, b.h, u) });
  const rectOf = (el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; };
  const place = (el, r) => { el.style.left = r.x + "px"; el.style.top = r.y + "px"; el.style.width = r.w + "px"; el.style.height = r.h + "px"; };
  // The story's sentences in one place: [[0, "…"], [5, "…"]]. Each goes before the next comes in; start a sentence about
  // 0.4 s after the picture starts to move, so the eye is led and then told.
  function captions(el, says, t) {
    let i = 0; while (i + 1 < says.length && t >= says[i + 1][0]) i++;
    const next = i + 1 < says.length ? says[i + 1][0] : Infinity;
    el.textContent = says[i][1];
    show(el, Math.min(i ? ramp(t, says[i][0], says[i][0] + 0.35) : 1, 1 - ramp(t, next - 0.25, next)));
  }

  // ---- motion from a process ---------------------------------------------------------------------------------------
  // Time held for n frames at a time, as drawn animation is "on twos": hand-made texture changes every second frame.
  const held = (t, fps, n = 2) => Math.floor(t * fps / n) * n / fps;
  // Draw an SVG path at a pen's speed (pixels per second, in the path's own units), from time t0. A hand writes figures
  // at roughly 100–200 px/s at this size; returns how much of the path is drawn (0–1).
  function pen(pathEl, t, t0, pxPerSec) {
    const L = pathEl.__len || (pathEl.__len = pathEl.getTotalLength());
    const drawn = clamp((t - t0) * pxPerSec, 0, L);
    pathEl.style.strokeDasharray = `${L} ${L}`;
    pathEl.style.strokeDashoffset = String(L - drawn);
    pathEl.style.visibility = drawn > 0 ? "visible" : "hidden";
    return drawn / L;
  }
  // How long pen() takes for a path, so the next thing can start when the hand lifts.
  const penTime = (pathEl, pxPerSec) => (pathEl.__len || (pathEl.__len = pathEl.getTotalLength())) / pxPerSec;
  // Typed or written text: characters appear one at a time at an uneven rate (seeded), the way a hand or a typist works.
  // Returns the number of characters shown at time t; cps is characters per second on average.
  function typedCount(text, t, t0, cps, seed = 1) {
    const r = seeded(seed); let at = t0, n = 0;
    for (const ch of text) { at += (0.55 + 0.9 * r()) / cps * (ch === " " ? 0.6 : 1); if (at > t) break; n++; }
    return n;
  }

  // ---- DOM ---------------------------------------------------------------------------------------------------------
  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => [...root.querySelectorAll(s)];
  // Show an element with opacity o (0 hides it completely, so the text audit doesn't count it).
  function show(el, o = 1) { el.style.opacity = String(o); el.style.visibility = o > 0.001 ? "visible" : "hidden"; }

  // ---- the contract ------------------------------------------------------------------------------------------------
  // CSS animations, and animations made with animate() below, are put at the video's time before every frame: paused
  // and seeked, so a page can use @keyframes and still be filmed frame by frame. Declare them from the start (an
  // animation-delay in video seconds), not by adding a class in draw(). A CSS transition is finished at once, since it
  // starts whenever a style changes and has no place in the video's time: move things in draw() instead.
  function seekCSS(t) {
    if (!document.getAnimations) return;
    for (const a of document.getAnimations()) {
      if (typeof CSSTransition !== "undefined" && a instanceof CSSTransition) { a.finish(); continue; }
      a.pause(); a.currentTime = t * 1000;
    }
  }
  // An animation declared once, in video seconds (Web Animations API), that film() seeks every frame: no per-frame code.
  // animate($("#x"), [{ opacity: 0 }, { opacity: 1 }], { at: w("job", 0.4), dur: 0.6 }). It holds its last keyframe
  // after it ends; before it starts the element keeps its CSS, so set the starting state there. Several on one property
  // chain in the order they were made. Don't also set that property in draw(): an animation wins over inline styles.
  function animate(el, keyframes, { at = 0, dur = 0.6, ease = "cubic-bezier(.45,0,.2,1)", fill = "forwards", ...rest } = {}) {
    const a = el.animate(keyframes, { delay: at * 1000, duration: dur * 1000, easing: ease, fill, ...rest });
    a.pause(); return a;
  }

  function film({ secs, fps = +(q.get("fps") || 30), setup = async () => {}, draw }) {
    const frames = Math.round(secs * fps);
    let ready = false;
    const paint = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    window.__info = { frames, fps };
    window.__frame = async (i) => { seekCSS(i / fps); await draw(i / fps, i); await paint(); return true; };   // draw may be async (ink.js)
    (async () => {
      try {
        await setup();
        if (document.fonts) await document.fonts.ready;
        seekCSS(0); await draw(0, 0);
        await paint();
        ready = true;
        window.__ready = true;
        if (!filming) preview();
      } catch (e) { window.__error = String(e && e.message || e); console.error(e); }
    })();

    function preview() {
      const at = q.get("t");
      let t = at ? +at : 0, playing = !at, last = performance.now();
      const tag = document.createElement("div");
      tag.setAttribute("data-audit-skip", "");
      tag.style.cssText = "position:fixed;right:10px;bottom:10px;font:12px/1 ui-monospace,monospace;color:#fff;background:#000a;padding:6px 8px;border-radius:4px;z-index:99999";
      document.body.appendChild(tag);
      addEventListener("keydown", (e) => {
        if (e.code === "Space") { playing = !playing; e.preventDefault(); }
        if (e.code === "ArrowRight") { playing = false; t = Math.min(secs, t + 1 / fps); }
        if (e.code === "ArrowLeft") { playing = false; t = Math.max(0, t - 1 / fps); }
      });
      const loop = (now) => {
        if (playing) { t += (now - last) / 1000; if (t > secs) t = 0; }
        last = now;
        const i = Math.min(frames - 1, Math.floor(t * fps));
        seekCSS(i / fps); draw(i / fps, i);
        tag.textContent = `${(i / fps).toFixed(2)} s / ${secs} s${playing ? "" : " · paused"}`;
        requestAnimationFrame(loop);
      };
      requestAnimationFrame(loop);
    }
    return { frames, fps, get ready() { return ready; } };
  }

  // ---- reading time ------------------------------------------------------------------------------------------------
  // How long a text needs on screen to pass make.mjs's reading check (words / 3 + 0.5 s), plus a margin for the fades
  // and the check's 0.5 s sampling. Without the margin, 4 of 15 captions still failed by 0.2–0.5 s (2026-12-30).
  // Two contents of one sheet handing over: exact complements, so one of them is always at least half visible (the
  // empty-sheet check counts a content as shown above 0.3; two separate fades meet near 0.25 and leave the sheet
  // empty for a moment, which happened twice on 2026-12-31). show(a, out); show(b, inn) with [out, inn] = crossfade(u).
  const crossfade = (u) => { const v = Math.min(1, Math.max(0, u)); return [1 - v, v]; };
  const readFor = (text, margin = 0.7) => text.split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w)).length / 3 + 0.5 + margin;
  // The holds that give every caption its reading time, so they never have to be found by hand: for each caption whose
  // window (until the next one, or `end`) is too short, the story waits just before the next caption comes in. A hold
  // in the middle of a move stutters, so `at` moves a caption's hold to a still moment: { 7: 39.8 } holds caption 7 at
  // story time 39.8. Returns [[when, how long]] in story time, for clock().
  function holds(says, { end, at = {}, before = 0.45, margin = 0.7 } = {}) {
    const out = [];
    says.forEach(([t, text], i) => {
      const next = i + 1 < says.length ? says[i + 1][0] : end;
      if (next === undefined) return;
      const short = readFor(text, margin) - (next - t);
      if (short > 0.05) out.push([at[i] ?? next - before, +short.toFixed(2)]);
    });
    return out.sort((a, b) => a[0] - b[0]);
  }
  // A story clock that stops for each hold: story(s) turns time since the story began into story time, and extra is the
  // seconds the holds add to the film.
  function clock(pauses) {
    const story = (s) => { let t = s; for (const [a, d] of pauses) t = t <= a ? t : Math.max(a, t - d); return t; };
    return { story, extra: pauses.reduce((a, [, d]) => a + d, 0) };
  }

  // The story as a list of beats, timed from their content, so no time is typed in by hand: each beat lasts as long as
  // its caption needs (readFor), coming in `lead` s after the beat's picture starts to move (the README's handover
  // rule), or its moves take (`moves`, seconds from the beat's start), whichever is longer, and at least `min`.
  // A beat can carry role ("why", "turn" or "limits") and defines (the field words it explains), for the plain-story
  // check that video/make.mjs runs on B.story.
  // Scenes are written against beats: B.when("ask", 0.4) is 0.4 s into beat "ask". Returns the captions
  // for captions(), the beats' times, and the story's end. (The 2026-12-30 video had about 80 typed-in times, and
  // re-timing it took several rounds.)
  function beats(list, { gap = 0, margin = 0.7, lead = 0.4 } = {}) {
    let t = 0;
    const at = {}, says = [], story = [];
    for (const b of list) {
      const l = b.lead ?? lead, d = Math.max(b.say ? l + readFor(b.say, margin) : 0, b.moves || 0, b.min || 0);
      at[b.id] = { t0: t, t1: t + d, d };
      if (b.say) { says.push([t + l, b.say]); story.push({ id: b.id, say: b.say, at: t + l, end: t + d, role: b.role, defines: b.defines }); }
      t += d + gap;
    }
    const when = (id, dt = 0) => { if (!at[id]) throw new Error(`no beat "${id}"`); return at[id].t0 + dt; };
    // story: the narration for the plain-story check (window.__story = { beats: shifted by any opening, terms })
    return { at, says, end: t, when, story };
  }

  // The story for window.__story, in video time: each beat's caption time (at) and end shifted by the page's opening, so
  // a page writes window.__story = Timeline.story(B, OPEN, { terms }) and nothing else. The plain-story check reads the
  // captions; video/storyboard.mjs shoots each beat just before its end.
  function story(B, offset = 0, extra = {}) {
    return { beats: B.story.map((b) => ({ ...b, at: b.at + offset, end: b.end + offset })), ...extra };
  }

  // ---- things that move inside a scene ---------------------------------------------------------------------------
  // A video whose sheets slide while what's on them arrives whole and sits still reads as pictures, not animation
  // (2026-12-30, at 75% still frames: "make the animations actually animations ... 3D rotations, the bar filling up").
  // These make the inside of a scene move with what it says.
  // A number counting from one value to another as u goes 0 → 1 (with a bar, give both the same u).
  function count(el, from, to, u, digits = 0, suffix = "") { el.textContent = lerp(from, to, clamp(u)).toFixed(digits) + suffix; }
  // A bar filled to value / max of its track, u of the way there.
  function bar(el, value, max, u) { el.style.width = (100 * clamp(value / max) * clamp(u)) + "%"; }
  // One sheet turned over to show another on its back, both at rectangle r: u 0 → 1. A real 3D turn: give the stage a
  // perspective and both sheets backface-visibility: hidden. axis "Y" turns like a page, "X" like a flap.
  function flip(front, back, r, u, axis = "Y") {
    const a = 180 * clamp(u);
    place(front, r); place(back, r);
    front.style.transform = `rotate${axis}(${a}deg)`; back.style.transform = `rotate${axis}(${a - 180}deg)`;
    show(front, a < 90 ? 1 : 0); show(back, a >= 90 ? 1 : 0);
  }
  // A sheet hinged at one edge, swung up from lying `from` degrees back to facing the viewer: u 0 → 1.
  function hinge(el, u, { edge = "top", from = 80 } = {}) {
    const ax = edge === "top" || edge === "bottom" ? "X" : "Y", sign = edge === "top" || edge === "right" ? -1 : 1;
    el.style.transformOrigin = { top: "50% 0", bottom: "50% 100%", left: "0 50%", right: "100% 50%" }[edge];
    el.style.transform = `rotate${ax}(${sign * from * (1 - clamp(u))}deg)`;
  }
  // A tally of k out of n: one square per item on a canvas, turned over one after another from t0 across `span` s to
  // show its face (`on` for a 1, `off` for a 0). Returns how many 1s are face up, for a counter beside it
  // (count(el, …) or el.textContent). For any "k of n" result; first made for the 81 of 197 reversals (2026-12-30).
  function tally(canvas, flags, t, t0, { size = 34, cols = 25, span = 2.4, turn = 0.35, on = "#e76624", off = "#2b3346", back = "#3d4559", inset = 3 } = {}) {
    const c = canvas.getContext && canvas.getContext("2d");
    if (c) c.clearRect(0, 0, canvas.width, canvas.height);
    let up = 0;
    flags.forEach((f, k) => {
      const t1 = t0 + span * k / flags.length, th = Math.PI * glide(t, t1, t1 + turn), face = th >= Math.PI / 2;
      if (face && f) up++;
      if (!c) return;
      const x = (k % cols) * size, y = Math.floor(k / cols) * size, w = Math.abs(Math.cos(th)) * (size - 2 * inset);
      c.fillStyle = face ? (f ? on : off) : back;
      c.fillRect(x + size / 2 - w / 2, y + inset, w, size - 2 * inset);
    });
    return up;
  }
  // Text typed in at an uneven, seeded rate (the audit keeps only the finished text).
  function typed(el, text, t, t0, cps, seed = 1) { el.textContent = text.slice(0, typedCount(text, t, t0, cps, seed)); }
  // A link that may break only after a slash, never inside a word or at a hyphen (a long URL broke mid-word, then at a
  // hyphen, on an end card, 2026-12-30).
  function link(el, url) {
    el.textContent = "";
    url.split(/(?<=\/)/).forEach((part, i) => {
      if (i) el.append(document.createElement("wbr"));
      const span = document.createElement("span"); span.style.whiteSpace = "nowrap"; span.textContent = part; el.append(span);
    });
  }

  window.Timeline = { film, filming, clamp, ramp, lerp, seeded, cubicOut, cubicInOut, steps, glide, between, rectOf, place, captions, held, pen, penTime, typedCount, show, $, $$,
    readFor, holds, clock, beats, story, crossfade, count, bar, flip, hinge, tally, typed, link, animate, seekCSS };
})();
