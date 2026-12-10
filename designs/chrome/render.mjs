#!/usr/bin/env node
// Renders the hero's frames in headless Chrome with WebGL (hero.html + hero.js).
//
//   node render.mjs <cache>     reads <cache>/scene.json; writes <cache>/layout.json and, per theme,
//                               <cache>/frames-<theme>/: base.png (the hero without the light that moves),
//                               f0000.png … (the loop), fg-desk.png and fg-phone.png (the pill and caption)
//
// Without a GPU (CI runners), WebGL falls back to SwiftShader: slower, same pixels.
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = process.env.NAMEPLATE_ROOT || path.resolve(here, '../..');
const { launchChrome } = await import(pathToFileURL(path.join(root, 'lib', 'nameplate.mjs')).href);

const [cache] = process.argv.slice(2);
const scene = JSON.parse(fs.readFileSync(path.join(cache, 'scene.json'), 'utf8'));
const types = { '.html': 'text/html', '.js': 'text/javascript', '.ttf': 'font/ttf' };
const server = http.createServer((req, res) => {
	const url = decodeURIComponent(new URL(req.url, 'http://x').pathname);
	const file = url.startsWith('/fonts/')
		? path.join(root, 'fonts', path.basename(path.dirname(url)), path.basename(url))
		: path.join(here, path.basename(url));
	if (url === '/favicon.ico') { res.writeHead(204); return res.end(); }
	if (!fs.existsSync(file)) { res.writeHead(404); return res.end(); }
	res.writeHead(200, { 'content-type': types[path.extname(file)] ?? 'application/octet-stream' });
	fs.createReadStream(file).pipe(res);
});
await new Promise(r => server.listen(0, '127.0.0.1', r));
const save = (file, dataUrl) => fs.writeFileSync(file, Buffer.from(dataUrl.slice(dataUrl.indexOf(',') + 1), 'base64'));

const browser = await launchChrome();
try {
	const page = await browser.newPage({ viewport: { width: 1700, height: 1000 }, deviceScaleFactor: 1 });
	page.on('pageerror', e => { console.error('page error:', e.message); process.exitCode = 1; });
	page.on('console', m => { if (m.type() === 'error') console.error('[page]', m.text()); });
	await page.goto(`http://127.0.0.1:${server.address().port}/hero.html`);
	await page.waitForFunction(() => window.ready === true, null, { timeout: 60000 });
	let t = performance.now();
	const lay = await page.evaluate(s => window.scene.setup(s), scene);
	console.log(`setup ${((performance.now() - t) / 1000).toFixed(1)}s: ${lay.W}x${lay.H}, name ${lay.size.toFixed(0)} px`);
	const n = scene.frames;
	lay.frames = n;
	lay.fps = scene.fps;
	lay.turn = [];
	for (let i = 0; i < n; i++) {
		const k = await page.evaluate(p => window.scene.turn(p), i / n);
		if (k > 0 && k < 1) lay.turn.push(i);
	}
	fs.writeFileSync(path.join(cache, 'layout.json'), JSON.stringify(lay, null, 1));
	for (const theme of scene.themes) {
		t = performance.now();
		const dir = path.join(cache, `frames-${theme}`);
		fs.rmSync(dir, { recursive: true, force: true });
		fs.mkdirSync(dir, { recursive: true });
		await page.evaluate(th => window.scene.theme(th), theme);
		for (const v of ['desk', 'phone']) save(path.join(dir, `fg-${v}.png`), await page.evaluate(x => window.scene.fgPng(x), v));
		await page.evaluate(() => window.scene.frame(0.5, 0));
		save(path.join(dir, 'base.png'), await page.evaluate(() => window.scene.png()));
		for (let i = 0; i < n; i++) {
			await page.evaluate(p => window.scene.frame(p), i / n);
			save(path.join(dir, `f${String(i).padStart(4, '0')}.png`), await page.evaluate(() => window.scene.png()));
		}
		console.log(`${theme}: ${n} frames in ${((performance.now() - t) / 1000).toFixed(0)}s`);
	}
} finally {
	await browser.close();
	server.close();
}
