#!/usr/bin/env node
// Renders the hero's frames in headless Chrome (sky.html + sky.mjs) from the simulated flock.
//
//   node render.mjs <cache> <theme> [scale]   reads <cache>/loop.bin, loop.json, name.json;
//                                             writes <cache>/frames-<theme>/f0000.png ... and sky.png (the sky alone)
//
// The frames are drawn on CPU 2D canvases (no WebGL, no GPU), so a machine without a GPU renders them as fast.
// The loop is rotated so it opens START frames in, on a long ribbon sweeping across the middle of the sky.
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = process.env.NAMEPLATE_ROOT || path.resolve(here, '../..');
const { launchChrome } = await import(pathToFileURL(path.join(root, 'lib', 'nameplate.mjs')).href);

const [cache, theme, scale = '1.25'] = process.argv.slice(2);
const START = 30;
const SOFTEN = 0.6;  // px of blur on the birds (render px): distant birds are never razor-sharp
const types = { '.html': 'text/html', '.mjs': 'text/javascript', '.bin': 'application/octet-stream' };
const server = http.createServer((req, res) => {
	const url = decodeURIComponent(new URL(req.url, 'http://x').pathname);
	const file = url.startsWith('/cache/') ? path.join(cache, path.basename(url)) : path.join(here, path.basename(url));
	if (!fs.existsSync(file)) { res.writeHead(404); return res.end(); }
	res.writeHead(200, { 'content-type': types[path.extname(file)] ?? 'application/octet-stream' });
	fs.createReadStream(file).pipe(res);
});
await new Promise(r => server.listen(0, '127.0.0.1', r));
const browser = await launchChrome();
try {
	const name = JSON.parse(fs.readFileSync(path.join(cache, 'name.json'), 'utf8'));
	const loop = JSON.parse(fs.readFileSync(path.join(cache, 'loop.json'), 'utf8'));
	const page = await browser.newPage();
	page.on('pageerror', e => { console.error('page error:', e.message); process.exitCode = 1; });
	await page.goto(`http://127.0.0.1:${server.address().port}/sky.html`);
	await page.waitForFunction(() => window.ready);
	await page.evaluate(o => window.SKY.init(o), { theme, scale: Number(scale), name, loop });
	const dir = path.join(cache, `frames-${theme}`);
	fs.rmSync(dir, { recursive: true, force: true });
	fs.mkdirSync(dir, { recursive: true });
	fs.writeFileSync(path.join(dir, 'sky.png'), Buffer.from(await page.evaluate(() => window.SKY.sky()), 'base64'));
	const t = performance.now();
	for (let f = 0; f < loop.frames; f++) {
		const png = Buffer.from(await page.evaluate(([f, s]) => window.SKY.frame(f, s), [(f + START) % loop.frames, SOFTEN]), 'base64');
		fs.writeFileSync(path.join(dir, `f${String(f).padStart(4, '0')}.png`), png);
	}
	fs.writeFileSync(path.join(dir, 'scale.json'), JSON.stringify({ scale: Number(scale), fps: loop.fps }));
	console.log(`${theme}: ${loop.frames} frames in ${((performance.now() - t) / 1000).toFixed(0)}s`);
} finally {
	await browser.close();
	server.close();
}
