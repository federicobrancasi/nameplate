#!/usr/bin/env node
// Does a banner play at full speed in Safari's engine (WebKit), compared with Chrome? macOS only.
//
//   node tools/motion-check.mjs <banner.svg | design-slug> [--out nameplate] [--theme dark|light] [--shots 15]
//
// Shows the banner at 846 px on GitHub's background, takes screenshots 1 s apart in Chrome and in WebKit,
// and compares how much the picture changes per second. A ratio near 1.0 means WebKit plays as fast as
// Chrome; well below 1.0 means slow motion in Safari. PASS needs a ratio of at least 0.8.
// Why it matters: one large animated raster (WebP/GIF, alone or inside an SVG) plays in slow motion in
// Safari. Vector CSS/SMIL animation, or many small per-frame images switched by one step-end animation, don't.
// Needs ImageMagick (magick) and Xcode's swiftc (the WebKit helper is compiled on first use).
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const args = process.argv.slice(2);
const opt = (n, d) => { const i = args.indexOf(`--${n}`); return i >= 0 ? args[i + 1] : d; };
const theme = opt('theme', 'dark');
const shots = Number(opt('shots', '15'));
const target = args[0];
if (!target || target.startsWith('--')) { console.error('usage: node tools/motion-check.mjs <banner.svg | design-slug> [--out nameplate] [--theme dark|light]'); process.exit(2); }
const image = fs.existsSync(target) && fs.statSync(target).isFile()
	? path.resolve(target)
	: path.resolve(opt('out', 'nameplate'), target, `${theme}.svg`);
if (!fs.existsSync(image)) { console.error(`no banner at ${image}`); process.exit(2); }

const snap = path.join(ROOT, '.cache', 'webkit-snap');
if (!fs.existsSync(snap)) {
	fs.mkdirSync(path.dirname(snap), { recursive: true });
	execFileSync('swiftc', ['-O', path.join(ROOT, 'tools', 'webkit', 'webkit-snap.swift'), '-o', snap], { stdio: 'inherit' });
}

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'motion-'));
const bg = theme === 'dark' ? '#0d1117' : '#ffffff';
const html = path.join(tmp, 'banner.html');
fs.writeFileSync(html, `<!doctype html><html><body style="margin:0;background:${bg}"><img id="h" src="file://${image}" width="846"></body></html>`);

const browser = await chromium.launch({ channel: 'chrome' });
const page = await browser.newPage({ viewport: { width: 846, height: 600 }, deviceScaleFactor: 2, colorScheme: theme });
await page.goto('file://' + html);
await page.waitForFunction(() => document.getElementById('h').complete);
const height = Math.min(900, Math.ceil(await page.$eval('#h', e => e.getBoundingClientRect().height)));
await page.setViewportSize({ width: 846, height });
await page.waitForTimeout(800);
for (let i = 0; i < shots; i++) {
	await page.screenshot({ path: path.join(tmp, `c-${i}.png`) });
	await page.waitForTimeout(1000);
}
await browser.close();

execFileSync(snap, [html, '846', String(height), path.join(tmp, 'w'), '1.0', String(shots), theme], { stdio: 'ignore' });

function change(prefix) {
	// Skip the first 2 gaps (page start-up), average the rest.
	const vals = [];
	for (let i = 3; i < shots; i++) {
		const a = path.join(tmp, `${prefix}-${i - 1}.png`), b = path.join(tmp, `${prefix}-${i}.png`);
		let out = '';
		// -alpha off: WebKit's screenshots have an alpha channel and Chrome's don't. Counted in, its zero change
		// would dilute WebKit's score.
		try { execFileSync('magick', ['compare', '-alpha', 'off', '-metric', 'RMSE', a, b, 'null:'], { stdio: ['ignore', 'ignore', 'pipe'] }); }
		catch (e) { out = String(e.stderr); }
		const m = out.match(/\(([\d.e-]+)\)/);
		vals.push(m ? Number(m[1]) : 0);
	}
	return vals.reduce((s, v) => s + v, 0) / vals.length * 1000;
}
const c = change('c'), w = change('w');
const ratio = c > 0 ? w / c : 1;
console.log(`${path.relative(process.cwd(), image)} (${theme}): change per second, Chrome ${c.toFixed(1)}, WebKit ${w.toFixed(1)}, ratio ${ratio.toFixed(2)} -> ${ratio >= 0.8 ? 'PASS' : 'SLOW IN SAFARI'}`);
fs.rmSync(tmp, { recursive: true, force: true });
process.exitCode = ratio >= 0.8 ? 0 : 3;
