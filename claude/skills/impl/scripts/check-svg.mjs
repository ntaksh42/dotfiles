#!/usr/bin/env node
// Checks a PR overview SVG for problems that are easy to miss in the source
// (clipped, overlapping or tiny text) and renders it the way the PR page shows it.
//
// Usage: node check-svg.mjs <file.svg>
// Writes <file>.png (the image alone, for hosts that do not accept SVG) and
// <file>.preview.png (light and dark page stacked).
// Uses the installed Edge or Chrome; set IMPL_BROWSER to choose another Chromium.
// Exit codes: 0 no problem, 1 a problem was found, 2 usage or no browser.
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { isMain } from "./host.mjs";

export function findBrowser() {
  const { env } = process;
  const windows = [env.ProgramFiles, env["ProgramFiles(x86)"], env.LOCALAPPDATA].filter(Boolean)
    .flatMap((root) => [join(root, "Microsoft/Edge/Application/msedge.exe"), join(root, "Google/Chrome/Application/chrome.exe")]);
  return [env.IMPL_BROWSER, ...windows,
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/microsoft-edge",
  ].find((path) => path && existsSync(path));
}

// Runs inside the page. Must not use anything from this file.
function inspect(svgSource) {
  const parsed = new DOMParser().parseFromString(svgSource, "image/svg+xml");
  const error = parsed.querySelector("parsererror");
  if (error) return { problems: [`invalid XML: ${error.textContent.trim().slice(0, 200)}`] };
  const svg = document.importNode(parsed.documentElement, true);
  const view = svg.viewBox?.baseVal;
  if (!view?.width) return { problems: ["the root <svg> needs a viewBox"] };

  const found = [];
  if (view.width !== 820) found.push(`viewBox width is ${view.width}, expected 820`);
  if (svg.querySelector("script, foreignObject")) found.push("script / foreignObject is not allowed");
  if (/(href|src)\s*=\s*["']https?:|url\(\s*["']?https?:|@import/.test(svgSource)) {
    found.push("external resources do not load on the PR page");
  }

  // Draw at scale 1 so client rects are in viewBox units.
  svg.querySelectorAll("script").forEach((node) => node.remove());
  svg.setAttribute("width", view.width);
  svg.setAttribute("height", view.height);
  svg.style.display = "block";
  document.body.append(svg);
  const inside = (inner, outer, slack) =>
    inner.left >= outer.left - slack && inner.right <= outer.right + slack &&
    inner.top >= outer.top - slack && inner.bottom <= outer.bottom + slack;
  const canvas = svg.getBoundingClientRect();
  const boxes = [...svg.querySelectorAll("rect")]
    .filter((rect) => !rect.closest("defs"))
    .map((rect) => rect.getBoundingClientRect());
  const texts = [...svg.querySelectorAll("text")]
    .filter((node) => node.textContent.trim())
    .map((node) => ({ node, label: node.textContent.trim().slice(0, 30), box: node.getBoundingClientRect() }));

  texts.forEach(({ node, label, box }, index) => {
    for (const part of [node, ...node.querySelectorAll("tspan")]) {
      // Include transform="scale(...)" on the text or its groups.
      const matrix = part.getScreenCTM();
      const scale = Math.sqrt(Math.abs(matrix.a * matrix.d - matrix.b * matrix.c));
      const size = Math.round(parseFloat(getComputedStyle(part).fontSize) * scale * 10) / 10;
      if (size < 12) found.push(`text is ${size}px (minimum 12): "${label}"`);
    }
    // A text must be fully inside or fully outside every box.
    const crossed = boxes.some((b) =>
      Math.min(box.right, b.right) - Math.max(box.left, b.left) > 3 &&
      Math.min(box.bottom, b.bottom) - Math.max(box.top, b.top) > 3 &&
      !inside(box, b, 2));
    if (!inside(box, canvas, 0)) found.push(`text leaves the image: "${label}"`);
    else if (crossed) found.push(`text crosses a box edge: "${label}"`);
    for (const other of texts.slice(index + 1)) {
      const overlapX = Math.min(box.right, other.box.right) - Math.max(box.left, other.box.left);
      const overlapY = Math.min(box.bottom, other.box.bottom) - Math.max(box.top, other.box.top);
      // Line boxes of neighbouring lines touch, so only a deep overlap counts.
      if (overlapX > 1 && overlapY > 6) found.push(`texts overlap: "${label}" / "${other.label}"`);
    }
  });
  return { problems: found, height: view.height };
}

export function checkSvg(file, browser) {
  const source = readFileSync(file, "utf8");
  const work = mkdtempSync(join(tmpdir(), "check-svg-"));
  // Its own profile: otherwise a running Edge takes over the request.
  const open = (html, ...options) => {
    const page = join(work, "page.html");
    writeFileSync(page, `<!doctype html><meta charset="utf-8">${html}`);
    return execFileSync(browser, ["--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
      "--disable-extensions", "--disable-sync", "--disable-background-networking", "--disable-component-update",
      `--user-data-dir=${join(work, "profile")}`, "--force-device-scale-factor=2", ...options, pathToFileURL(page).href],
    { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 60_000, maxBuffer: 64 * 1024 * 1024 });
  };
  try {
    const literal = JSON.stringify(source).replaceAll("<", "\\u003c");
    const dom = open(`<body style="margin:0"><script>${inspect}
      let result;
      try { result = inspect(${literal}); } catch (error) { result = { problems: ["the check failed: " + error] }; }
      document.body.replaceChildren();
      document.body.dataset.result = encodeURIComponent(JSON.stringify(result));</script>`,
    "--window-size=900,600", "--dump-dom");
    const encoded = /data-result="([^"]*)"/.exec(dom)?.[1];
    if (!encoded) throw new Error("the browser returned no result");
    const { problems, height } = JSON.parse(decodeURIComponent(encoded));
    if (!height) return { problems, images: [] };

    // The PR page shows the file through <img>, so render it the same way.
    const image = `<img src="data:image/svg+xml;base64,${Buffer.from(source).toString("base64")}" style="display:block;width:820px">`;
    const base = file.replace(/\.svg$/i, "");
    const shoot = (png, html, width, pixels) => {
      open(`<body style="margin:0">${html}`, `--window-size=${width},${Math.ceil(pixels)}`, `--screenshot=${png}`);
      if (!existsSync(png)) throw new Error(`the browser did not write ${png}`);
      return png;
    };
    const cell = (color) => `<div style="background:${color};padding:24px">${image}</div>`;
    return { problems, images: [
      shoot(`${base}.png`, image, 820, height),
      shoot(`${base}.preview.png`, cell("#ffffff") + cell("#0d1117"), 868, (height + 48) * 2),
    ] };
  } finally {
    // The browser can hold its profile for a moment after it exits.
    try { rmSync(work, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); } catch { /* left in the temp folder */ }
  }
}

function main([argument]) {
  if (!argument || !/\.svg$/i.test(argument)) {
    console.error("Usage: node check-svg.mjs <file.svg>");
    return 2;
  }
  const browser = findBrowser();
  if (!browser) {
    console.error("no Edge or Chrome found; set IMPL_BROWSER to a Chromium executable");
    return 2;
  }
  const { problems, images } = checkSvg(resolve(argument), browser);
  for (const image of images) console.log(`rendered: ${image}`);
  for (const problem of problems) console.log(`problem: ${problem}`);
  if (!problems.length) console.log("ok");
  return problems.length ? 1 : 0;
}

if (isMain(import.meta.url)) {
  try {
    process.exitCode = main(process.argv.slice(2));
  } catch (error) {
    console.error(error.message);
    process.exitCode = 2;
  }
}
