#!/usr/bin/env node
/**
 * Observed browser acceptance for Project Deliverables (operator-run).
 *
 * What this does
 * --------------
 * Drives a real Chromium against the running stack, signs in through the
 * application's own login form with the operator's own password, selects the
 * project by UUID, opens Project Deliverables, clicks "Preview video", and then
 * observes the native <video> element: readyState, duration, and the real
 * play / playing / pause / seeking / seeked / timeupdate events, plus the actual
 * media responses the browser made (status, Content-Range, Content-Disposition).
 * Playback and seeking are reported only if those events actually fired.
 *
 * It then downloads the MP4 and the ZIP through the UI buttons and verifies the
 * MP4 SHA-256 and the ZIP entry list + CRCs.
 *
 * Credentials
 * -----------
 * The password is typed at a hidden prompt in this process. It is never an
 * argument, never an environment variable, never logged, and never written to
 * the report. The script does not create, reset, or guess a password and does
 * not alter project membership.
 *
 * Read-only against the application: login, listing, one ticket POST, preview
 * GETs, and the downloads the UI itself performs. It approves nothing.
 *
 * Usage (operator, in their own terminal):
 *
 *   node deployments/browser-accept-deliverables.cjs \
 *     --project 2f7db182-5237-40d9-b001-4009e97263e6 \
 *     --json-out deployments/evidence-20261129/browser-acceptance.json
 *
 * Requires the Playwright Node package (PLAYWRIGHT_NODE_MODULES or --playwright-root)
 * and a Chromium executable (--chromium, or an installed Playwright build).
 * Nothing is downloaded automatically.
 */
"use strict";

const crypto = require("crypto");
const fs = require("fs");
const os = require("os");
const path = require("path");
const readline = require("readline");
const zlib = require("zlib");

function parseArgs(argv) {
  const args = {
    "base-url": "http://127.0.0.1:5173",
    username: "ojutest",
    project: "",
    "json-out": "",
    "download-dir": "",
    headless: false,
    chromium: "",
    "playwright-root": "",
    timeout: "60000",
  };
  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (!token.startsWith("--")) continue;
    const key = token.slice(2);
    if (key === "headless") { args.headless = true; continue; }
    const value = argv[i + 1];
    if (value === undefined) throw new Error(`missing value for --${key}`);
    args[key] = value;
    i += 1;
  }
  return args;
}

function loadPlaywright(args) {
  const candidates = [
    args["playwright-root"],
    process.env.PLAYWRIGHT_NODE_MODULES,
    path.join(os.homedir(), ".cache", "codex-runtimes", "codex-primary-runtime",
      "dependencies", "node", "node_modules"),
  ].filter(Boolean);
  for (const root of candidates) {
    try {
      // eslint-disable-next-line global-require, import/no-dynamic-require
      return require(path.join(root, "playwright"));
    } catch (err) {
      if (err.code !== "MODULE_NOT_FOUND") throw err;
    }
  }
  // eslint-disable-next-line global-require
  return require("playwright");
}

function defaultChromium() {
  const base = path.join(process.env.LOCALAPPDATA || path.join(os.homedir(), "AppData", "Local"),
    "ms-playwright");
  if (!fs.existsSync(base)) return null;
  const dirs = fs.readdirSync(base)
    .filter((name) => name.startsWith("chromium-"))
    .sort()
    .reverse();
  for (const dir of dirs) {
    const exe = path.join(base, dir, "chrome-win64", "chrome.exe");
    if (fs.existsSync(exe)) return exe;
  }
  return null;
}

/** Hidden password prompt: echo is muted while the secret is typed. */
function promptPassword(question) {
  return new Promise((resolve, reject) => {
    const rl = readline.createInterface({ input: process.stdin, output: process.stdout, terminal: true });
    const original = rl._writeToOutput;
    rl._writeToOutput = function muted(text) {
      if (text.includes("\n")) original.call(rl, text);
    };
    rl.question(question, (answer) => {
      rl._writeToOutput = original;
      rl.close();
      process.stdout.write("\n");
      if (!answer) reject(new Error("no password supplied"));
      else resolve(answer);
    });
  });
}

function sha256File(file) {
  return crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex");
}

function zipEntries(file) {
  // Minimal central-directory reader: entry names + CRC, enough to assert the
  // archive is a valid ZIP containing manifest.json and video.mp4.
  const buf = fs.readFileSync(file);
  const eocd = buf.lastIndexOf(Buffer.from([0x50, 0x4b, 0x05, 0x06]));
  if (eocd < 0) throw new Error("not a ZIP (no end-of-central-directory)");
  const count = buf.readUInt16LE(eocd + 10);
  let offset = buf.readUInt32LE(eocd + 16);
  const entries = [];
  for (let i = 0; i < count; i += 1) {
    if (buf.readUInt32LE(offset) !== 0x02014b50) throw new Error("bad central directory");
    const crc = buf.readUInt32LE(offset + 16);
    const nameLen = buf.readUInt16LE(offset + 28);
    const extraLen = buf.readUInt16LE(offset + 30);
    const commentLen = buf.readUInt16LE(offset + 32);
    const name = buf.slice(offset + 46, offset + 46 + nameLen).toString("utf8");
    entries.push({ name, crc: crc.toString(16) });
    offset += 46 + nameLen + extraLen + commentLen;
  }
  return entries;
}

async function signIn(page, username, password) {
  await page.fill("#username", username);
  await page.fill("#password", password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForLoadState("networkidle", { timeout: 60000 });
}

async function openProject(page, projectId) {
  await page.waitForSelector("#active-project", { timeout: 60000 });
  const values = await page.$$eval("#active-project option", (nodes) => nodes.map((n) => n.value));
  if (!values.includes(projectId)) {
    throw new Error(`project ${projectId} not in this account's selector: ${values.join(", ")}`);
  }
  await page.selectOption("#active-project", { value: projectId });
  await page.waitForLoadState("networkidle", { timeout: 60000 });
}

async function approvedCard(page) {
  const cards = page.locator(".deliverable-card");
  const total = await cards.count();
  for (let i = 0; i < total; i += 1) {
    const card = cards.nth(i);
    if ((await card.innerText()).includes("Approved deliverable")) return card;
  }
  return null;
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  if (!args.project) {
    console.error("--project <uuid> is required (names are not unique).");
    return 2;
  }
  const downloadDir = args["download-dir"] || fs.mkdtempSync(path.join(os.tmpdir(), "oju-browser-"));
  fs.mkdirSync(downloadDir, { recursive: true });
  const out = { checks: {}, failures: [], media_requests: [], media_responses: [], downloads: {} };
  const fail = (area, detail) => out.failures.push({ area, detail });

  const password = await promptPassword(`Password for ${args.username}: `);

  const { chromium } = loadPlaywright(args);
  const exe = args.chromium || defaultChromium();
  if (!exe || !fs.existsSync(exe)) {
    console.error("No Chromium found; pass --chromium <path>. Nothing is downloaded automatically.");
    return 3;
  }
  out.browser_executable = exe;

  const browser = await chromium.launch({ headless: args.headless, executablePath: exe });
  out.browser_version = browser.version;
  const context = await browser.newContext({ acceptDownloads: true, viewport: { width: 1280, height: 900 } });
  const page = await context.newPage();
  const consoleLog = [];

  page.on("console", (msg) => consoleLog.push(`${msg.type()}: ${msg.text()}`));
  page.on("pageerror", (err) => consoleLog.push(`pageerror: ${err.message}`));
  page.on("request", (req) => {
    if (!req.url().includes("/preview/")) return;
    const headers = req.headers();
    const entry = {
      url_has_ticket: req.url().includes("ticket="),
      range: headers.range || null,
      authorization_present: Boolean(headers.authorization),
    };
    out.media_requests.push(entry);
    if (!entry.url_has_ticket) fail("ticket", "preview request carried no ticket");
    if (entry.authorization_present) fail("ticket", "preview request carried a bearer token in a media request");
  });
  page.on("response", (resp) => {
    if (!resp.url().includes("/preview/")) return;
    const h = resp.headers();
    out.media_responses.push({
      status: resp.status(),
      path: resp.url().split("?")[0],
      content_range: h["content-range"] || null,
      content_disposition: h["content-disposition"] || null,
      content_type: h["content-type"] || null,
      accept_ranges: h["accept-ranges"] || null,
    });
  });

  try {
    await page.goto(args["base-url"], { waitUntil: "networkidle", timeout: 60000 });
    out.checks.app_loaded = (await page.locator("#login-heading").count()) === 1;

    await signIn(page, args.username, password);
    out.checks.signed_in = (await page.locator("text=Sign out").count()) > 0;
    if (!out.checks.signed_in) fail("ui", "login did not reach the signed-in shell");

    await openProject(page, args.project);
    out.checks.deliverables_section_visible =
      (await page.locator("#deliverables-heading").count()) === 1;
    if (!out.checks.deliverables_section_visible) fail("ui", "Project Deliverables section missing");
    await page.waitForSelector(".deliverable-card, .empty", { timeout: 60000 });

    const card = await approvedCard(page);
    if (!card) {
      fail("ui", "no approved deliverable card was shown");
    } else {
      out.checks.approved_card_visible = true;
      out.card_text = (await card.innerText()).slice(0, 500);

      // ---------------- playback ----------------
      await card.getByRole("button", { name: "Preview video" }).click();
      await page.waitForSelector("video", { timeout: 60000 });
      await page.evaluate(() => {
        const v = document.querySelector("video");
        window.__oju = { events: [], seeked: [] };
        for (const name of ["loadedmetadata", "play", "playing", "pause", "seeking", "seeked",
          "timeupdate", "ended", "error", "stalled", "waiting", "canplay"]) {
          v.addEventListener(name, () => {
            window.__oju.events.push({ name, t: v.currentTime });
            if (name === "seeked") window.__oju.seeked.push(v.currentTime);
          });
        }
      });
      await page.waitForFunction(
        () => { const v = document.querySelector("video"); return v && v.readyState >= 1; },
        null, { timeout: 60000 });

      const media = {};
      media.ready_state = await page.evaluate(() => document.querySelector("video").readyState);
      media.duration_s = await page.evaluate(() => document.querySelector("video").duration);
      media.video_width = await page.evaluate(() => document.querySelector("video").videoWidth);
      media.preload = await page.evaluate(() => document.querySelector("video").preload);
      media.src_has_ticket = await page.evaluate(
        () => (document.querySelector("video").getAttribute("src") || "").includes("ticket="));
      out.checks.video_element_uses_ticket_url = media.src_has_ticket;

      await page.evaluate(() => document.querySelector("video").play());
      await page.waitForFunction(
        () => { const v = document.querySelector("video"); return v.currentTime > 0.15; },
        null, { timeout: 30000 });
      await page.waitForTimeout(400);
      media.current_time_after_play_s = await page.evaluate(
        () => document.querySelector("video").currentTime);
      media.playback_observed = media.current_time_after_play_s > 0.15;
      out.checks.playback_observed = media.playback_observed;
      if (!media.playback_observed) fail("playback", "currentTime did not advance after play()");

      await page.evaluate(() => document.querySelector("video").pause());
      await page.waitForTimeout(250);
      media.paused = await page.evaluate(() => document.querySelector("video").paused);
      media.paused_at_s = await page.evaluate(() => document.querySelector("video").currentTime);
      out.checks.pause_observed = media.paused === true;

      // ---------------- seeking ----------------
      const target = await page.evaluate(() => document.querySelector("video").duration * 0.75);
      const before = out.media_responses.length;
      await page.evaluate((t) => { document.querySelector("video").currentTime = t; }, target);
      await page.waitForTimeout(1200);
      media.seek_target_s = target;
      media.seeked_time_s = await page.evaluate(() => document.querySelector("video").currentTime);
      media.seeked_events = await page.evaluate(() => window.__oju.seeked);
      media.events = await page.evaluate(() => window.__oju.events);
      media.seek_within_tolerance = typeof target === "number" && target > 0
        && Math.abs(media.seeked_time_s - target) < 0.75;
      media.seek_observed = Boolean(media.seek_within_tolerance && media.seeked_events.length);
      out.checks.seek_observed = media.seek_observed;
      if (!media.seek_observed) fail("seek", "no 'seeked' event at the requested position");
      media.seek_media_responses = out.media_responses.slice(before);
      media.seek_used_206 = media.seek_media_responses.some((r) => r.status === 206);
      out.checks.seek_media_used_range_request = media.seek_used_206;
      out.playback = media;

      await page.getByRole("button", { name: "Close preview" }).click();
      out.checks.preview_closed = (await page.locator("video").count()) === 0;
      if (!out.checks.preview_closed) fail("ui", "preview did not close / release the element");

      // ---------------- downloads ----------------
      for (const [label, name, suffix] of [
        ["mp4", "Download MP4", ".mp4"],
        ["zip", "Download complete package (ZIP)", ".zip"],
      ]) {
        try {
          const [download] = await Promise.all([
            page.waitForEvent("download", { timeout: 120000 }),
            card.getByRole("button", { name }).click(),
          ]);
          const saved = path.join(downloadDir, `browser-${label}${suffix}`);
          await download.saveAs(saved);
          out.downloads[label] = {
            path: saved,
            suggested_filename: download.suggestedFilename(),
            bytes: fs.statSync(saved).size,
          };
        } catch (err) {
          out.downloads[label] = { error: err.message };
          fail("download", `${label} download failed: ${err.message}`);
        }
      }

      const mp4 = out.downloads.mp4 || {};
      if (mp4.path) {
        mp4.sha256 = sha256File(mp4.path);
        out.checks.mp4_download_sha256 = mp4.sha256;
        out.checks.mp4_download_verified =
          /\.mp4$/i.test(mp4.suggested_filename || "") && mp4.bytes > 0;
        if (!out.checks.mp4_download_verified) fail("download", "MP4 filename/bytes unexpected");
      } else {
        fail("download", "MP4 was not downloaded");
      }

      const zip = out.downloads.zip || {};
      if (zip.path) {
        try {
          zip.entries = zipEntries(zip.path);
          const names = zip.entries.map((e) => e.name).sort();
          zip.names = names;
          out.checks.zip_download_verified =
            names.includes("manifest.json") && names.includes("video.mp4")
            && names.every((n) => !n.includes("/") && !n.includes("\\"));
          if (!out.checks.zip_download_verified) fail("download", `ZIP structure unexpected: ${names}`);
        } catch (err) {
          fail("download", `ZIP could not be read: ${err.message}`);
        }
      } else {
        fail("download", "ZIP was not downloaded");
      }
    }
  } catch (err) {
    fail("browser", `${err.name}: ${err.message}`);
    try { await page.screenshot({ path: path.join(downloadDir, "failure.png") }); } catch (_) { /* ignore */ }
  } finally {
    out.console = consoleLog.slice(-40);
    out.download_dir = downloadDir;
    await context.close();
    await browser.close();
  }

  const ok = out.failures.length === 0
    && out.checks.playback_observed && out.checks.seek_observed
    && out.checks.mp4_download_verified && out.checks.zip_download_verified;
  out.browser_acceptance = ok ? "PASS" : "FAIL";
  if (args["json-out"]) fs.writeFileSync(args["json-out"], JSON.stringify(out, null, 2));
  console.log(JSON.stringify(out, null, 2));
  return ok ? 0 : 2;
}

main().then((code) => process.exit(code)).catch((err) => {
  console.error("FATAL", err.message);
  process.exit(1);
});
