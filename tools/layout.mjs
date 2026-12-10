#!/usr/bin/env node
// Measure how each banner and its link buttons sit on a profile page: dead space and total height.
//
//   node tools/layout.mjs [--out nameplate] [--designs slug,slug] [--dest .cache/layout]
//
// Renders the README markup that `nameplate snippet --design <slug>` writes, with GitHub's markdown CSS, in
// the 846 px desktop column (dark and light) and a 358 px phone column (dark). Screenshots are taken at
// 3 s, 6 s and 9 s, and the "ink" (pixels that differ from the page background) is merged over them.
// For each view it reports, in CSS px:
//   top      empty space above the banner's ink
//   bottom   empty space inside the banner, under its ink
//   gap      from the banner's last ink to the buttons' first ink (what a visitor sees as the gap)
//   total    from the banner's first ink to the buttons' last ink
// and writes <dest>/<slug>-<view>.png (the 9 s screenshot) and <dest>/layout.json. Needs Python 3 with Pillow.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { chromium } from 'playwright-core';
import { snippet } from '../bin/nameplate.mjs';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const args = process.argv.slice(2);
const opt = (n, d) => { const i = args.indexOf(`--${n}`); return i >= 0 ? args[i + 1] : d; };
const out = path.resolve(opt('out', 'nameplate'));
const dest = path.resolve(opt('dest', path.join(ROOT, '.cache', 'layout')));
const index = JSON.parse(fs.readFileSync(path.join(out, 'index.json'), 'utf8'));
const only = opt('designs', '') ? new Set(opt('designs').split(',')) : null;
const banners = index.banners.filter(b => !only || only.has(b.design));
fs.mkdirSync(dest, { recursive: true });

const VIEWS = [
	{ key: 'desktop-dark', theme: 'dark', col: 846 },
	{ key: 'desktop-light', theme: 'light', col: 846 },
	{ key: 'phone-dark', theme: 'dark', col: 358 },
];
const TIMES = [3, 6, 9];
const css = theme => `https://cdn.jsdelivr.net/npm/github-markdown-css@5/github-markdown-${theme}.min.css`;

const browser = await chromium.launch({ channel: 'chrome' });
const shots = [];
for (const v of VIEWS) {
	for (const b of banners) {
		const markup = snippet(index, { base: pathToFileURL(out).href, design: b.design })
			.replace(/<source media="\(prefers-color-scheme: dark\)" srcset="([^"]+)"><img src="[^"]+"/g, (m, dark) => v.theme === 'dark' ? `<img src="${dark}"` : m.replace(/<source[^>]*>/, ''));
		const html = path.join(dest, `${b.design}-${v.key}.html`);
		fs.writeFileSync(html, `<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="${css(v.theme)}">
<style>body{margin:0;background:${v.theme === 'dark' ? '#0d1117' : '#ffffff'}}.markdown-body{box-sizing:content-box;width:${v.col}px;padding:24px 16px 8px}</style></head>
<body><article class="markdown-body">${markup}</article></body></html>`);
		const page = await browser.newPage({ viewport: { width: v.col + 32, height: 1400 }, deviceScaleFactor: 1, colorScheme: v.theme });
		await page.goto(pathToFileURL(html).href, { waitUntil: 'load' });
		await page.waitForFunction(() => [...document.images].every(i => i.complete && i.naturalWidth > 0), null, { timeout: 30000 });
		const rects = await page.evaluate(() => {
			const ps = [...document.querySelectorAll('.markdown-body > p')];
			const r = e => { const b = e.getBoundingClientRect(); return { top: b.top, bottom: b.bottom, left: b.left, right: b.right }; };
			return { banner: r(ps[0].querySelector('img')), links: ps[1] ? r(ps[1]) : null, page: document.documentElement.scrollHeight };
		});
		await page.setViewportSize({ width: v.col + 32, height: Math.ceil(rects.page) });
		const start = Date.now();
		const files = [];
		for (const t of TIMES) {
			const wait = t * 1000 - (Date.now() - start);
			if (wait > 0) await page.waitForTimeout(wait);
			const f = path.join(dest, `${b.design}-${v.key}-${t}s.png`);
			await page.screenshot({ path: f });
			files.push(f);
		}
		await page.close();
		shots.push({ design: b.design, view: v.key, theme: v.theme, rects, files });
	}
}
await browser.close();

// Pixel analysis in Python (Pillow): ink rows inside the banner and inside the link row, merged over the frames.
const py = `
import json, sys
from PIL import Image, ImageChops
jobs = json.load(sys.stdin)
res = []
for j in jobs:
    bg = (13, 17, 23) if j["theme"] == "dark" else (255, 255, 255)
    def ink_rows(box):
        rows = None
        for f in j["files"]:
            im = Image.open(f).convert("RGB")
            x0, y0, x1, y1 = [int(round(v)) for v in box]
            x1, y1 = min(x1, im.width), min(y1, im.height)
            if x1 <= x0 or y1 <= y0:
                return None
            crop = im.crop((x0, y0, x1, y1))
            diff = ImageChops.difference(crop, Image.new("RGB", crop.size, bg)).convert("L").point(lambda v: 255 if v > 14 else 0)
            bb = diff.getbbox()
            if bb:
                top, bot = y0 + bb[1], y0 + bb[3]
                rows = (top, bot) if rows is None else (min(rows[0], top), max(rows[1], bot))
        return rows
    b, l = j["rects"]["banner"], j["rects"]["links"]
    bi = ink_rows((b["left"], b["top"], b["right"], b["bottom"]))
    li = ink_rows((0, l["top"], 10000, l["bottom"])) if l else None
    r = {"design": j["design"], "view": j["view"], "banner_h": round(b["bottom"] - b["top"])}
    if bi:
        r["top"] = round(bi[0] - b["top"])
        r["bottom"] = round(b["bottom"] - bi[1])
    if bi and li:
        r["gap"] = round(li[0] - bi[1])
        r["total"] = round(li[1] - bi[0])
        r["links_h"] = round(li[1] - li[0])
    res.append(r)
print(json.dumps(res))
`;
const results = JSON.parse(execFileSync('python3', ['-c', py], { input: JSON.stringify(shots), encoding: 'utf8', maxBuffer: 1 << 24 }));
for (const s of shots) for (const f of s.files.slice(0, -1)) fs.rmSync(f, { force: true });
fs.writeFileSync(path.join(dest, 'layout.json'), JSON.stringify(results, null, 2));

const byDesign = new Map();
for (const r of results) (byDesign.get(r.design) ?? byDesign.set(r.design, {}).get(r.design))[r.view] = r;
const pad = (v, n) => String(v ?? '–').padStart(n);
console.log(`${'design'.padEnd(23)}| desktop dark: banner  top bottom  gap total | light: bottom  gap | phone: banner bottom  gap total`);
for (const [d, v] of byDesign) {
	const a = v['desktop-dark'] ?? {}, l = v['desktop-light'] ?? {}, p = v['phone-dark'] ?? {};
	console.log(`${d.padEnd(23)}|              ${pad(a.banner_h, 6)} ${pad(a.top, 4)} ${pad(a.bottom, 6)} ${pad(a.gap, 4)} ${pad(a.total, 5)} |        ${pad(l.bottom, 6)} ${pad(l.gap, 4)} |        ${pad(p.banner_h, 6)} ${pad(p.bottom, 6)} ${pad(p.gap, 4)} ${pad(p.total, 5)}`);
}
