// ads/render.mjs — terminal workflow for Meta ad creatives. No Solid, no Playwright.
//
//   node ads/render.mjs <clean|circle-inset|postit> [--slots path] [--out path] [--skip-qa]
//   node ads/render.mjs all
//
// The creative PNG is the ONLY output: pure image, no CTA / headline / buttons
// inside it. Meta primary text, headline and CTA button live OUTSIDE the image.

import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { pathToFileURL, fileURLToPath } from "node:url";

const execFileAsync = promisify(execFile);
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const ADS = path.join(ROOT, "ads");
const OUT = path.join(ADS, "out");

const PRESETS = {
  thoughtful:
    "thoughtful-blonde-middle-aged-woman-ponders-something-keeps-hand-near-face-has-healthy-skin-minimal-makeup-makes-choice-wears-white-blouse-poses-indoor-blank-copy-space-your-promotion.jpg",
  knees: "knees-xray.jpg",
  postit: "blank-postit.png",
};

const SCHEMAS = {
  clean: { required: ["backgroundImage"], optional: [] },
  "circle-inset": { required: ["backgroundImage", "circleImage"], optional: ["circleSide"] },
  postit: { required: ["lines"], optional: ["title", "footer"] },
};

function findChrome() {
  if (process.env.CHROME_PATH && fs.existsSync(process.env.CHROME_PATH)) return process.env.CHROME_PATH;
  const candidates = [
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "/c/Program Files/Google/Chrome/Application/chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
  ];
  for (const c of candidates) if (fs.existsSync(c)) return c;
  return null;
}

function resolveImage(ref, slotsPath) {
  if (ref in PRESETS) return pathToFileURL(path.join(ROOT, PRESETS[ref])).href;
  if (/^https?:\/\//.test(ref)) return ref;
  const abs = path.isAbsolute(ref) ? ref : path.resolve(path.dirname(slotsPath), ref);
  if (!fs.existsSync(abs)) throw new Error(`image not found: ${ref} (resolved to ${abs})`);
  return pathToFileURL(abs).href;
}

function validate(template, slots) {
  const schema = SCHEMAS[template];
  if (!schema) throw new Error(`unknown template: ${template} (expected clean, circle-inset, postit)`);
  for (const k of schema.required) {
    if (!(k in slots) || slots[k] === "" || slots[k] == null) throw new Error(`missing required slot: ${k}`);
  }
  for (const k of Object.keys(slots)) {
    if (!schema.required.includes(k) && !schema.optional.includes(k))
      throw new Error(`unknown slot for ${template}: ${k} (no CTA/headline slots — those are Meta fields)`);
  }
  if ("circleSide" in slots && !["left", "right"].includes(slots.circleSide))
    throw new Error(`circleSide must be "left" or "right"`);
  if ("lines" in slots) {
    if (!Array.isArray(slots.lines)) throw new Error(`lines must be an array of bullet strings`);
    if (slots.lines.length < 2 || slots.lines.length > 7)
      throw new Error(`lines must have 2-7 bullets (got ${slots.lines.length})`);
    slots.lines.forEach((l, i) => {
      if (typeof l !== "string" || !l.trim()) throw new Error(`lines[${i}] must be a non-empty string`);
      if (l.length > 55) throw new Error(`lines[${i}] too long (${l.length} chars, max 55 per bullet)`);
    });
  }
}

function pngSize(p) {
  const b = fs.readFileSync(p);
  if (b.readUInt32BE(0) !== 0x89504e47) throw new Error("not a PNG file");
  return { width: b.readUInt32BE(16), height: b.readUInt32BE(20) };
}

function unescapeHtml(s) {
  return s.replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
}

async function runOne(template, slotsPath, outPath, skipQa) {
  const slots = JSON.parse(fs.readFileSync(slotsPath, "utf8"));
  validate(template, slots);

  const imageUrls = { postit: pathToFileURL(path.join(ROOT, PRESETS.postit)).href };
  const injected = { ...slots };
  for (const k of ["backgroundImage", "circleImage"]) {
    if (k in injected) {
      const url = resolveImage(injected[k], slotsPath);
      imageUrls[injected[k]] = url;
      injected[k] = injected[k]; // keep original key; template resolves via IMAGE_URLS
    }
  }

  const tpl = fs.readFileSync(path.join(ADS, "templates", template, "template.html"), "utf8");
  const payload =
    `<script>window.SLOTS=${JSON.stringify(injected)};window.IMAGE_URLS=${JSON.stringify(imageUrls)};</script>`;
  if (!tpl.includes("<!--SLOTS-->")) throw new Error("template missing <!--SLOTS--> placeholder");

  fs.mkdirSync(OUT, { recursive: true });
  const finalHtml = path.join(OUT, `${template}.final.html`);
  const qaHtml = path.join(OUT, `${template}.qa.html`);
  fs.writeFileSync(finalHtml, tpl.replace("<!--SLOTS-->", payload));

  const chrome = findChrome();
  if (!chrome) {
    console.error("Chrome not found. Set CHROME_PATH env var to your chrome binary.");
    console.error("No Playwright needed — plain Chrome headless does the rendering.");
    process.exit(2);
  }
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "ad-render-"));
  const base = [ "--headless=new", "--no-first-run", "--no-default-browser-check",
    `--user-data-dir=${profile}`, "--hide-scrollbars", "--force-device-scale-factor=1",
    "--window-size=1080,1080" ];

  // 1. screenshot the creative
  await execFileAsync(chrome, [...base, `--screenshot=${outPath}`, pathToFileURL(finalHtml).href], { timeout: 90000 });
  const size = pngSize(outPath);
  const bytes = fs.statSync(outPath).size;

  // 2. QA via headless DOM dump (real layout measurements)
  let qa = null;
  if (!skipQa) {
    fs.writeFileSync(qaHtml, tpl.replace("<!--SLOTS-->", payload));
    const { stdout } = await execFileAsync(chrome, [...base, "--virtual-time-budget=10000", "--dump-dom", pathToFileURL(qaHtml).href + "?qa=1"], { timeout: 90000, maxBuffer: 8 * 1024 * 1024 });
    const m = stdout.match(/<pre id="qa-output">([\s\S]*?)<\/pre>/);
    if (!m) throw new Error("QA output not found in dumped DOM");
    qa = JSON.parse(unescapeHtml(m[1]));
  }

  const dimOk = size.width === 1080 && size.height === 1080;
  console.log(`\n=== ${template} ===`);
  console.log(`slots : ${slotsPath}`);
  console.log(`html  : ${finalHtml}`);
  console.log(`png   : ${outPath} (${size.width}x${size.height}, ${(bytes / 1024).toFixed(0)}KB) ${dimOk ? "OK" : "FAIL-dimensions"}`);
  if (qa) {
    for (const c of qa.checks) console.log(`  [${c.pass ? "pass" : "FAIL"}] ${c.name}${c.detail ? " — " + c.detail : ""}`);
    console.log(qa.pass && dimOk ? "QA: PASS" : "QA: FAIL");
  }
  return { template, outPath, size, qa, pass: dimOk && (!qa || qa.pass) };
}

const args = process.argv.slice(2);
let templates = [];
let slotsOverride = null, outOverride = null, skipQa = false;
for (let i = 0; i < args.length; i++) {
  if (args[i] === "--slots") slotsOverride = args[++i];
  else if (args[i] === "--out") outOverride = args[++i];
  else if (args[i] === "--skip-qa") skipQa = true;
  else templates.push(args[i]);
}
if (templates.length === 0) {
  console.log("Usage: node ads/render.mjs <clean|circle-inset|postit|all> [--slots path] [--out path] [--skip-qa]");
  process.exit(1);
}
if (templates.includes("all")) templates = ["clean", "circle-inset", "postit"];

let allPass = true;
for (const t of templates) {
  const slotsPath = path.resolve(slotsOverride || path.join(ADS, "slots", `${t}.example.json`));
  const outPath = path.resolve(outOverride || path.join(OUT, `${t}-1080x1080.png`));
  try {
    const r = await runOne(t, slotsPath, outPath, skipQa);
    allPass = allPass && r.pass;
  } catch (e) {
    console.error(`\n=== ${t} === ERROR: ${e.message}`);
    allPass = false;
  }
}
process.exit(allPass ? 0 : 1);
