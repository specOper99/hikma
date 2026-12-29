/* Google's Lighthouse against the demo: how fast a page is on a slow phone, whether everybody can use it, and whether it
   follows good practice. Five runs a page, the middle one counts. Lighthouse is not part of Hikma and is not fetched
   here: LIGHTHOUSE=<path to its cli/index.js> CHROME=<path> node scripts/lighthouse.mjs */
import { spawn, execFile } from "node:child_process";
import { appendFileSync, mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { promisify } from "node:util";

const PAGES = { Overview: "", Models: "#models", Health: "#health", Tools: "#tools" };
const GOALS = { performance: 90, accessibility: 100, "best-practices": 95 };
const RUNS = 5, PORT = process.env.HIKMA_DEMO_PORT || "8094", site = `http://127.0.0.1:${PORT}/`;
const cli = process.env.LIGHTHOUSE;
if (!cli) { console.error("LIGHTHOUSE is not set: the path of Lighthouse's cli/index.js"); process.exit(2); }

const demo = spawn("python3", ["-m", "hikma", "demo", "--port", PORT], { env: { ...process.env, PYTHONPATH: "src" }, stdio: "ignore" });
const out = mkdtempSync(join(tmpdir(), "lighthouse-")), run = promisify(execFile);
const say = [`| Page | ${Object.keys(GOALS).join(" | ")} |`, `|---|${"---|".repeat(Object.keys(GOALS).length)}`];
let bad = 0;
try {
  for (let i = 0; i < 60; i++) {
    if (await fetch(site + "readyz").then(r => r.ok, () => false)) break;
    await new Promise(r => setTimeout(r, 250));
  }
  for (const [name, hash] of Object.entries(PAGES)) {
    const got = [];
    for (let i = 0; i < RUNS; i++) {
      const file = join(out, `${name}-${i}.json`);
      const once = () => run(process.execPath, [cli, site + hash, "--quiet", "--output=json", `--output-path=${file}`, "--max-wait-for-load=15000",
        `--only-categories=${Object.keys(GOALS).join(",")}`, "--chrome-flags=--headless=new --no-sandbox"],
      { env: { ...process.env, CHROME_PATH: process.env.CHROME || "" }, timeout: 120000 });
      await once().catch(e => { console.error(`${name}: measured again, Lighthouse itself stopped (${String(e.stderr || e.message).trim().slice(0, 200)})`); return once(); });
      got.push(JSON.parse(readFileSync(file, "utf8")));
    }
    const cells = Object.entries(GOALS).map(([kind, goal]) => {
      const sorted = got.map(r => ({ r, s: Math.round((r.categories[kind].score || 0) * 100) })).sort((a, b) => a.s - b.s);
      const { r, s } = sorted[Math.floor(RUNS / 2)];
      if (s < goal) {
        bad++;
        for (const ref of r.categories[kind].auditRefs) {
          const a = r.audits[ref.id];
          if (ref.weight && a.score !== null && a.score < 0.9) console.error(`${name}, ${kind}: ${a.title} ${a.displayValue || ""}`);
        }
      }
      return s < goal ? `**${s}** (goal ${goal})` : s;
    });
    say.push(`| ${name} | ${cells.join(" | ")} |`);
  }
} finally { demo.kill(); }
console.log(say.join("\n"));
if (process.env.GITHUB_STEP_SUMMARY) appendFileSync(process.env.GITHUB_STEP_SUMMARY, say.join("\n") + "\n");
process.exit(bad ? 1 : 0);
