#!/usr/bin/env node
// Renders the hero canvas (index.html + hero.js) in headless Chrome and writes its PNG frames.
//
//   node render.mjs <hero.json> <out dir> [dark,light]
//
// <hero.json> holds { data, layout, scale, size } from build.py. Frames go to <out dir>/<theme>/NNNN.png (8 s at 20 fps), and
// what build.py sets as vector text over them (the sweep cursor of each frame, the labels) to <out dir>/<theme>/marks.json.
// The canvas is 2D (no WebGL), so a machine without a GPU renders the same frames, only slower.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = process.env.NAMEPLATE_ROOT || path.resolve(here, '../..');
const { launchChrome } = await import(pathToFileURL(path.join(root, 'lib', 'nameplate.mjs')).href);

const [input, outDir, themesArg = 'dark,light'] = process.argv.slice(2);
const hero = JSON.parse(fs.readFileSync(input, 'utf8'));
const ORIGIN = 'http://hero.local';
const MIME = { '.js': 'text/javascript', '.html': 'text/html', '.ttf': 'font/ttf' };

const browser = await launchChrome();
async function render(theme) {
	const page = await browser.newPage({ viewport: { width: 900, height: 600 } });
	page.on('pageerror', e => { console.error(`[${theme}] page error: ${e.message}`); process.exitCode = 1; });
	await page.route(`${ORIGIN}/**`, route => {
		const p = decodeURIComponent(new URL(route.request().url()).pathname);
		const file = p.startsWith('/fonts/') ? path.join(root, p) : path.join(here, path.basename(p));
		if (!fs.existsSync(file)) return route.fulfill({ status: 404, body: 'not found' });
		route.fulfill({ status: 200, body: fs.readFileSync(file), headers: { 'content-type': MIME[path.extname(file)] ?? 'application/octet-stream' } });
	});
	await page.goto(`${ORIGIN}/index.html`);
	await page.waitForFunction(() => window.ready === true, null, { timeout: 60000 });
	const info = await page.evaluate(o => window.S.setup(o), { theme, data: hero.data, layout: hero.layout, scale: hero.scale, size: hero.size });
	const grab = async t => Buffer.from((await page.evaluate(t => window.S.frame(t), t)).split(',')[1], 'base64');
	const dir = path.join(outDir, theme);
	fs.rmSync(dir, { recursive: true, force: true });
	fs.mkdirSync(dir, { recursive: true });
	const t0 = performance.now();
	const n = Math.round(info.fps * info.loop);
	for (let i = 0; i < n; i++) fs.writeFileSync(path.join(dir, `${String(i).padStart(4, '0')}.png`), await grab(i / info.fps));
	const marks = await page.evaluate(([n, fps]) => ({
		cursor: Array.from({ length: n }, (_, i) => window.S.cursor(i / fps)), labels: window.S.labels(),
	}), [n, info.fps]);
	fs.writeFileSync(path.join(dir, 'marks.json'), JSON.stringify(marks));
	console.log(`${theme}: rendered in ${((performance.now() - t0) / 1000).toFixed(0)}s (busiest-day label: ${info.busiest?.side ?? 'none'})`);
	await page.close();
}
try {
	await Promise.all(themesArg.split(',').map(render));
} finally {
	await browser.close();
}
