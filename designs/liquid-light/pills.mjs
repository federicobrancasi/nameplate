#!/usr/bin/env node
// Renders the link buttons' glass in headless Chrome (engine.html + engine.js, the `pill` scene in scene.js).
//
//   node pills.mjs <cache>    reads <cache>/pills.json (written by links.py), writes <cache>/pills/<theme>-<i>.gz
//
// Each is the finished, opaque picture at t = 0 (the original's pills were stills), as RGBA rows, gzipped.
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = process.env.NAMEPLATE_ROOT || path.resolve(here, '../..');
const { launchChrome } = await import(pathToFileURL(path.join(root, 'lib', 'nameplate.mjs')).href);

const cache = process.argv[2];
const job = JSON.parse(fs.readFileSync(path.join(cache, 'pills.json'), 'utf8'));
const dir = path.join(cache, 'pills');
fs.rmSync(dir, { recursive: true, force: true });
fs.mkdirSync(dir, { recursive: true });
const types = { '.html': 'text/html', '.js': 'text/javascript' };
const server = http.createServer((req, res) => {
	const file = path.join(here, path.basename(decodeURIComponent(new URL(req.url, 'http://x').pathname)));
	if (!fs.existsSync(file)) { res.writeHead(req.url === '/favicon.ico' ? 204 : 404); return res.end(); }
	res.writeHead(200, { 'content-type': types[path.extname(file)] ?? 'application/octet-stream' });
	fs.createReadStream(file).pipe(res);
});
await new Promise(r => server.listen(0, '127.0.0.1', r));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await launchChrome();

async function one(theme, pill, i) {
	const page = await browser.newPage();
	page.on('pageerror', e => { console.error('page error:', e.message); process.exitCode = 1; });
	await page.goto(`${base}/engine.html`);
	await page.waitForFunction(() => window.LL?.ready);
	await page.evaluate(o => window.LL.init(o), { theme, scale: job.scale, pill });
	const r = await page.evaluate(() => window.LL.pixels(0, 0));
	fs.writeFileSync(path.join(dir, `${theme}-${i}.gz`), zlib.gzipSync(Buffer.from(r.data, 'base64'), { level: 1 }));
	await page.close();
}

try {
	// the themes side by side, each theme's pills one after the other (few WebGL contexts at a time)
	await Promise.all(job.themes.map(async theme => {
		for (const [i, p] of job.pills.entries()) await one(theme, p, i);
	}));
} finally {
	await browser.close();
	server.close();
}
