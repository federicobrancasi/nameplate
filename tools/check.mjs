#!/usr/bin/env node
// Screenshot built banners the way a profile README shows them, to look at them before publishing.
//
//   node tools/check.mjs [--out nameplate] [--designs slug,slug] [--frames 1,3,6] [--dest .cache/check]
//
// For each banner: an <img width="100%"> with no height (as in the README) in GitHub's 846 px column, and its
// link buttons in a centred row under it,
// dark and light, plus the ~308 px phone column (dark). Writes <dest>/<slug>/<view>-<t>s.png and a
// contact sheet <dest>/sheet-<view>.png (needs ImageMagick for the sheet).
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { chromium } from 'playwright-core';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const args = process.argv.slice(2);
const opt = (n, d) => { const i = args.indexOf(`--${n}`); return i >= 0 ? args[i + 1] : d; };
const out = path.resolve(opt('out', 'nameplate'));
const dest = path.resolve(opt('dest', path.join(ROOT, '.cache', 'check')));
const frames = opt('frames', '1,3,6').split(',').map(Number);
const index = JSON.parse(fs.readFileSync(path.join(out, 'index.json'), 'utf8'));
const only = opt('designs', '') ? new Set(opt('designs').split(',')) : null;
const banners = index.banners.filter(b => !only || only.has(b.design));

const VIEWS = [
	{ key: 'desktop-dark', theme: 'dark', col: 846 },
	{ key: 'desktop-light', theme: 'light', col: 846 },
	{ key: 'phone-dark', theme: 'dark', col: 308 },
];

const browser = await chromium.launch({ channel: 'chrome' });
const heights = {};
for (const v of VIEWS) {
	const bg = v.theme === 'dark' ? '#0d1117' : '#ffffff';
	for (const b of banners) {
		const src = pathToFileURL(path.join(out, b[v.theme])).href;
		const page = await browser.newPage({ viewport: { width: v.col + 32, height: 900 }, deviceScaleFactor: v.col < 500 ? 2 : 1.5, colorScheme: v.theme });
		const dir = path.join(dest, b.design);
		fs.mkdirSync(dir, { recursive: true });
		const html = path.join(dir, `${v.key}.html`);
		// The link buttons sit in a centred row under the banner, one space apart, as `nameplate snippet` writes them.
		const linkRow = (b.links ?? []).map(l => `<a href="#"><img src="${pathToFileURL(path.join(out, l[v.theme])).href}" style="max-width:100%;vertical-align:middle"></a>`).join(' ');
		fs.writeFileSync(html, `<!doctype html><body style="margin:0;padding:16px;background:${bg};font:16px -apple-system,sans-serif"><img id="b" src="${src}" width="100%" style="display:block;max-width:100%">${linkRow ? `<p style="text-align:center;margin:16px 0 0">${linkRow}</p>` : ''}</body>`);
		await page.goto(pathToFileURL(html).href);
		await page.waitForFunction(() => [...document.images].every(i => i.complete));
		const h = await page.$eval('#b', e => e.getBoundingClientRect().height);
		(heights[b.design] ??= {})[v.key] = Math.round(h);
		const full = await page.evaluate(() => document.body.scrollHeight);
		await page.setViewportSize({ width: v.col + 32, height: Math.ceil(full) });
		const start = Date.now();
		for (const t of frames) {
			const wait = t * 1000 - (Date.now() - start);
			if (wait > 0) await page.waitForTimeout(wait);
			await page.screenshot({ path: path.join(dir, `${v.key}-${t}s.png`) });
		}
		await page.close();
	}
}
await browser.close();

for (const b of banners) {
	const h = heights[b.design];
	const warn = [];
	if (h['desktop-dark'] < 120) warn.push(`only ${h['desktop-dark']} px tall on desktop`);
	if (h['desktop-dark'] > 1000) warn.push(`${h['desktop-dark']} px tall on desktop (keep it under ~1,000)`);
	console.log(`${b.design.padEnd(24)} desktop ${h['desktop-dark']} px, phone ${h['phone-dark']} px${warn.length ? '  WARNING: ' + warn.join('; ') : ''}`);
}

try {
	const t = frames[frames.length - 1];
	for (const v of VIEWS) {
		const files = banners.map(b => path.join(dest, b.design, `${v.key}-${t}s.png`));
		const sheet = path.join(dest, `sheet-${v.key}.png`);
		fs.rmSync(sheet, { force: true });
		// montage can exit non-zero just for a missing label font while still writing the sheet.
		try { execFileSync('magick', ['montage', ...files, '-tile', v.col < 500 ? '6x' : '3x', '-geometry', `${v.col < 500 ? 360 : 640}x+6+6`, '-background', '#444', sheet], { stdio: 'ignore' }); } catch {}
		if (!fs.existsSync(sheet)) throw new Error('no sheet');
	}
	console.log(`contact sheets: ${path.relative(process.cwd(), dest)}/sheet-*.png`);
} catch { console.log('(no contact sheet: ImageMagick "magick" not found)'); }
