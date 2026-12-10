#!/usr/bin/env node
// Renders the banner's layers in headless Chrome (engine.html + engine.js, WebGL2).
//
//   node render.mjs <cache>              reads <cache>/job.json (written by build.py), writes <cache>/render/<theme>/
//   node render.mjs <cache> --still <t>  also writes the finished picture at time t (for checking)
//
// Per theme: the aurora alone at bgFps (bg-NNNN), the drops' shadow and caustic at fps (sNNNN), and per layout
// variant (desktop, and phone when it differs) the halo around the text (<key>-halo) and the glass at fps
// (<key>-tNNNN), each cropped to where it is.
// Each layer is straight-alpha RGBA, gzipped, with its box in meta.json.
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = process.env.NAMEPLATE_ROOT || path.resolve(here, '../..');
const { launchChrome } = await import(pathToFileURL(path.join(root, 'lib', 'nameplate.mjs')).href);

const [cache, flag, still] = process.argv.slice(2);
const job = JSON.parse(fs.readFileSync(path.join(cache, 'job.json'), 'utf8'));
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

async function open(theme, scale, layout) {
	const page = await browser.newPage();
	page.on('console', m => { if (m.type() === 'error') console.error('page:', m.text()); });
	page.on('pageerror', e => { console.error('page error:', e.message); process.exitCode = 1; });
	await page.goto(`${base}/engine.html`);
	await page.waitForFunction(() => window.LL?.ready);
	const info = await page.evaluate(o => window.LL.init(o), { theme, scale, layout, period: job.period });
	return { page, info };
}

function save(file, r) {
	if (!r) return null;
	fs.writeFileSync(file, zlib.gzipSync(Buffer.from(r.data, 'base64'), { level: 1 }));
	return { x: r.x, y: r.y, w: r.w, h: r.h };
}

async function theme(th) {
	const dir = path.join(cache, 'render', th);
	fs.rmSync(dir, { recursive: true, force: true });
	fs.mkdirSync(dir, { recursive: true });
	const meta = { variants: {} };
	const t0 = performance.now();
	// the aurora: one frame per 1/bgFps
	let { page, info } = await open(th, job.bgScale, job.variants[0].layout);
	console.log(`${th}: WebGL renderer ${info.renderer}`);
	const nb = Math.round(job.period * job.bgFps);
	for (let i = 0; i < nb; i++) {
		const r = await page.evaluate(t => window.LL.pixels(t, 2), i / job.bgFps);
		meta.bg = save(path.join(dir, `bg-${String(i).padStart(4, '0')}.gz`), r);
	}
	meta.bg.scale = job.bgScale;
	meta.nb = nb;
	await page.close();
	const n = Math.round(job.period * job.fps);
	// every 1/fps, refracting (and casting light from) the light frame that is on screen at that moment
	async function layer(scale, layout, mode, prefix) {
		const { page } = await open(th, scale, layout);
		const boxes = [];
		for (let i = 0; i < n; i++) {
			const t = i / job.fps;
			const tl = Math.floor(t * job.bgFps + 1e-6) / job.bgFps;
			const r = await page.evaluate(([t, tl, mode]) => window.LL.pixels(t, mode, tl, true), [t, tl, mode]);
			boxes.push(save(path.join(dir, `${prefix}${String(i).padStart(4, '0')}.gz`), r));
		}
		if (flag === '--still' && mode === 1) save(path.join(dir, `${prefix}full.gz`), await page.evaluate(t => window.LL.pixels(t, 0), Number(still)));
		await page.close();
		return boxes;
	}
	// the drops' shadow and caustic (soft, so at a low density): the same for every layout
	meta.shadows = await layer(job.shadow.scale, job.shadow.layout, 4, 's');
	meta.shadowScale = job.shadow.scale;
	for (const v of job.variants) {
		// the halo around this layout's text (still), and its glass
		({ page } = await open(th, v.haloScale, v.layout));
		const halo = save(path.join(dir, `${v.key}-halo.gz`), await page.evaluate(() => window.LL.pixels(0, 3, 0, true)));
		await page.close();
		const tiles = await layer(v.scale, v.layout, 1, `${v.key}-t`);
		meta.variants[v.key] = { scale: v.scale, haloScale: v.haloScale, halo, tiles };
	}
	fs.writeFileSync(path.join(dir, 'meta.json'), JSON.stringify(meta));
	console.log(`${th}: ${nb} light frames, ${n} shadow frames, ${job.variants.length} x ${n} glass frames in ${((performance.now() - t0) / 1000).toFixed(0)}s`);
}

try {
	await Promise.all(job.themes.map(theme));
} finally {
	await browser.close();
	server.close();
}
