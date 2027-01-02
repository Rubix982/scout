// Use the real page (_site, built by `make page`) at a phone's width and keep what it shows, for the video's product shots:
//   node docs/video/screens.mjs _site        writes docs/video/screens/*.jpg and screens/screens.js
// research: the list of new items, tall enough to scroll. hiring: the search as a name is typed in, letter by letter,
// then that company's panel.
// map: the map from the moment "Show all" is pressed until it stops moving, one picture for every 1/30 s
// of the page's own time, however long a picture takes.
import { spawn } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";

const site = path.resolve(process.argv[2] || "_site"), out = path.join(import.meta.dirname, "screens");
const W = 400, H = 1000, SCALE = 2.5, TYPED = "goodfire", MAP_FRAMES = 60;
// Labs' own posts, so that the list shown isn't a list of other people's papers.
const LABS = ["OpenAI", "Google DeepMind", "METR"];
const sources = JSON.parse(fs.readFileSync(path.join(site, "data/meta.json"), "utf8")).sources;
const RESEARCH = "?" + LABS.map((n) => "source=" + encodeURIComponent(sources.find((s) => s.name === n)?.id ?? n)).join("&");

const cache = path.join(os.homedir(), "Library/Caches/ms-playwright");
const shells = fs.existsSync(cache) ? fs.readdirSync(cache).filter((d) => d.startsWith("chromium_headless_shell")).sort().reverse()
  .flatMap((d) => fs.readdirSync(path.join(cache, d)).map((p) => path.join(cache, d, p, "chrome-headless-shell"))) : [];
const chrome = [process.env.CHROME, ...shells].filter(Boolean).find((c) => fs.existsSync(c));
if (!chrome) { console.error("no Chrome: set CHROME, or run `npx playwright install chromium-headless-shell`"); process.exit(1); }

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".woff2": "font/woff2" };
const server = http.createServer((req, res) => {
  const rel = decodeURIComponent(new URL(req.url, "http://x").pathname), file = path.join(site, rel === "/" ? "index.html" : rel);
  if (!file.startsWith(site) || !fs.existsSync(file) || !fs.statSync(file).isFile()) { res.writeHead(404).end(); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(file)] || "application/octet-stream" }).end(fs.readFileSync(file));
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${server.address().port}/`;

const profile = fs.mkdtempSync(path.join(os.tmpdir(), "scout-screens-"));
const proc = spawn(chrome, ["--headless", "--hide-scrollbars", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
const stop = () => { proc.kill(); server.close(); };
for (const s of ["SIGINT", "SIGTERM"]) process.on(s, () => { stop(); process.exit(130); });
setTimeout(() => { console.error("screens: gave up after 90 s"); stop(); process.exit(1); }, 90_000).unref();
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

try {
  const port = await new Promise((r) => { let s = ""; proc.stderr.on("data", (d) => { s += d; const m = s.match(/127\.0\.0\.1:(\d+)/); if (m) r(m[1]); }); });
  const tab = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((t) => t.type === "page");
  const ws = new WebSocket(tab.webSocketDebuggerUrl); await new Promise((r) => (ws.onopen = r));
  let id = 0, tick = () => {}; const pend = new Map();
  ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.method === "Emulation.virtualTimeBudgetExpired") tick(); pend.get(d.id)?.(d); pend.delete(d.id); };
  const send = (method, params = {}) => new Promise((ok, no) => { pend.set(++id, (d) => (d.error ? no(new Error(`${method}: ${d.error.message}`)) : ok(d.result))); ws.send(JSON.stringify({ id, method, params })); });
  const run = async (expression) => { const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || "page error"); return r.result.value; };
  const until = async (expression, what) => { for (let i = 0; i < 100; i++) { if (await run(`!!(${expression})`).catch(() => false)) return; await wait(100); } throw new Error(`the page never showed ${what}`); };
  const shoot = async (name, clip) => fs.writeFileSync(path.join(out, name + ".jpg"), Buffer.from((await send("Page.captureScreenshot", { format: "jpeg", quality: 88, ...(clip && { clip: { x: clip.x, y: clip.y, width: clip.w, height: clip.h, scale: 1 } }) })).data, "base64"));
  const size = (h) => send("Emulation.setDeviceMetricsOverride", { width: W, height: h, deviceScaleFactor: SCALE, mobile: false });
  const open = async (query, ready, what) => { await send("Page.navigate", { url: base + query }); await until(ready, what); await run("document.fonts.ready.then(() => 1)"); await wait(500); };
  const box = (expression) => run(`(() => { const r = (${expression}).getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; })()`);
  fs.rmSync(out, { recursive: true, force: true }); fs.mkdirSync(out, { recursive: true });

  await size(1900);
  await open(RESEARCH, "/[1-9]\\d* (items|of)/.test(document.querySelector('main')?.innerText)", "its research list"); await shoot("research");

  await size(H);
  const search = "document.querySelector('input[placeholder^=\"Search roles\"]')";
  await open("?tab=hiring&view=companies", `${search} && /compan(y|ies) ·/.test(document.body.innerText)`, "its roles"); await shoot("hiring0");
  const typed = await box(search); await run(`${search}.focus()`);
  for (let i = 0; i < TYPED.length; i++) { await send("Input.insertText", { text: TYPED[i] }); await wait(350); await shoot(`hiring${i + 1}`); }

  const row = `[...document.querySelectorAll('main button')].find((b) => b.textContent.trim().toLowerCase() === ${JSON.stringify(TYPED)})`;
  await until(row, "the company's row");   await run(`${row}.click()`); await wait(900); await shoot("panel");
  const FUNDER = process.argv[3] || "Menlo Ventures", named = (sel, text) => `[...document.querySelectorAll("${sel}")].find((e) => e.textContent.trim().startsWith(${JSON.stringify(text)}))`;
  const funder = await box(named("[role=dialog] li, [role=dialog] a", FUNDER));

  await size(1500);
  const all = "[...document.querySelectorAll('button')].find((b) => /^Show all/.test(b.textContent))", svg = "document.querySelector('svg[aria-label^=\"Map of\"]')";
  await open("?tab=map", `${svg} && ${all}`, "its map"); await wait(1500);
  const whole = await box(svg), h = Math.round(whole.w * 1.14), map = { ...whole, y: whole.y + (whole.h - h) / 2 + 14, h };   // the middle, where the map is, a little low for the names under its last row
   await shoot("map0", map);
  await send("Emulation.setVirtualTimePolicy", { policy: "pause" });
  await run(`${all}.click()`);
  for (let i = 1; i < MAP_FRAMES; i++) {
    const ran = new Promise((r) => (tick = r));
    await send("Emulation.setVirtualTimePolicy", { policy: "advance", budget: 1000 / 30 }); await ran;
    await shoot(`map${i}`, map);
  }
  fs.writeFileSync(path.join(out, "screens.js"), "// Written by screens.mjs.\nwindow.SCREENS = " + JSON.stringify({ w: W, typed, funder, letters: TYPED.length, map, mapFrames: MAP_FRAMES }) + ";\n");
  console.log(`screens: ${fs.readdirSync(out).length - 1} pictures of the real page`);
  ws.close();
} catch (e) { console.error(`screens: ${e.message}`); process.exitCode = 1; } finally { stop(); }
process.exit();
