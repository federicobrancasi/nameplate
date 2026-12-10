#!/usr/bin/env node
// nameplate: build animated name banners for a GitHub profile README.
//
//   node bin/nameplate.mjs list
//   node bin/nameplate.mjs build --name "Ada Lovelace" [--role "…"] [--before "…"] [--website "…"] [--github user]
//                                [--designs all|slug,slug] [--out nameplate] [--jobs 1] [--force]
//   node bin/nameplate.mjs build --config nameplate.json …
//   node bin/nameplate.mjs rotate [--out nameplate]       copy one random banner to <out>/banner-{dark,light}.svg
//
// Every design lives in designs/<slug>/ with a design.json ({"name", "tagline", "build": "<command>", …}).
// Its build command runs in that folder and writes <out>/<slug>/dark.svg and light.svg. This script then
// checks each banner against what GitHub accepts and writes <out>/index.json, which lists every banner.
import { spawn } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const MAX_BYTES = 3 * 1024 * 1024;
const FIELDS = ['name', 'role', 'before', 'website', 'github'];

function parseArgs(argv) {
	const [cmd = 'help', ...rest] = argv;
	const opts = {};
	for (let i = 0; i < rest.length; i++) {
		const a = rest[i];
		if (!a.startsWith('--')) continue;
		const key = a.slice(2);
		const next = rest[i + 1];
		if (next === undefined || next.startsWith('--')) opts[key] = true;
		else { opts[key] = next; i++; }
	}
	return { cmd, opts };
}

export function listDesigns() {
	const dir = path.join(ROOT, 'designs');
	return fs.readdirSync(dir)
		.filter(d => fs.existsSync(path.join(dir, d, 'design.json')))
		.map(slug => ({ slug, dir: path.join(dir, slug), ...JSON.parse(fs.readFileSync(path.join(dir, slug, 'design.json'), 'utf8')) }))
		.sort((a, b) => (a.order ?? 999) - (b.order ?? 999) || a.slug.localeCompare(b.slug));
}

function readConfig(opts) {
	let cfg = {};
	if (opts.config) cfg = JSON.parse(fs.readFileSync(path.resolve(opts.config), 'utf8'));
	for (const k of FIELDS) if (typeof opts[k] === 'string') cfg[k] = opts[k];
	const out = {};
	for (const k of FIELDS) out[k] = typeof cfg[k] === 'string' ? cfg[k].trim() : '';
	if (!out.name) throw new Error('nameplate: give a name with --name "Your Name" (or "name" in --config)');
	return out;
}

function hashDir(dir, h) {
	for (const e of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
		if (['.cache', 'node_modules', '__pycache__', 'out'].includes(e.name) || e.name.startsWith('.')) continue;
		// design.json is gallery metadata (name, tagline, order): changing it doesn't change the banner.
		if (e.name === 'design.json') continue;
		const p = path.join(dir, e.name);
		if (e.isDirectory()) hashDir(p, h);
		else { h.update(e.name); h.update(fs.readFileSync(p)); }
	}
	return h;
}

// Intrinsic size of a banner, so a README <img width="100%"> without a height shows it right.
export function bannerSize(file) {
	const buf = fs.readFileSync(file);
	if (file.endsWith('.svg')) {
		const head = buf.toString('utf8', 0, Math.min(buf.length, 20000)).match(/<svg\b[^>]*>/)?.[0] ?? '';
		const attr = n => head.match(new RegExp(`\\s${n}\\s*=\\s*"([^"]+)"`))?.[1];
		const vb = attr('viewBox')?.trim().split(/[\s,]+/).map(Number);
		const w = attr('width'), h = attr('height');
		const abs = v => v && !v.trim().endsWith('%') ? parseFloat(v) : null;
		if (abs(w) && abs(h)) return { width: abs(w), height: abs(h), fluid: false };
		if (!abs(w) && abs(h)) return { width: null, height: abs(h), fluid: true };
		if (vb?.length === 4) return { width: vb[2], height: vb[3], fluid: false };
		return null;
	}
	throw new Error(`nameplate: banners must be SVG (raster frames go inside the SVG): ${file}`);
}

export function checkBanner(file) {
	const problems = [];
	const bytes = fs.statSync(file).size;
	if (bytes > MAX_BYTES) problems.push(`${(bytes / 1048576).toFixed(2)} MB is over the 3 MB limit`);
	const text = fs.readFileSync(file, 'utf8');
	if (/<script\b/i.test(text)) problems.push('contains <script> (GitHub images never run scripts)');
	if (/<foreignObject\b/i.test(text)) problems.push('contains <foreignObject> (not drawn in an <img>)');
	const external = text.match(/(?:href|src)\s*=\s*"(https?:[^"]+)"|url\(\s*['"]?(https?:[^)'"]+)/gi)?.filter(m => !/www\.w3\.org/.test(m));
	if (external?.length) problems.push(`loads external files (${external.slice(0, 2).join(', ')}): images in an <img> can't`);
	const size = bannerSize(file);
	if (!size) problems.push('has no intrinsic size: give the <svg> a viewBox, or width and height');
	return { bytes, size, problems };
}

function run(cmd, cwd, env, label) {
	return new Promise((resolve) => {
		const child = spawn(cmd, { cwd, env, shell: true, stdio: ['ignore', 'pipe', 'pipe'] });
		const prefix = line => line && process.stdout.write(`[${label}] ${line}\n`);
		let buf = '';
		const onData = d => { buf += d; const lines = buf.split('\n'); buf = lines.pop(); lines.forEach(prefix); };
		child.stdout.on('data', onData);
		child.stderr.on('data', onData);
		child.on('close', code => { prefix(buf); resolve(code); });
	});
}

async function build(opts) {
	const cfg = readConfig(opts);
	const out = path.resolve(opts.out ?? 'nameplate');
	const all = listDesigns();
	const want = !opts.designs || opts.designs === true || opts.designs === 'all'
		? all
		: String(opts.designs).split(',').map(s => s.trim()).filter(Boolean).map(s => {
			const d = all.find(x => x.slug === s);
			if (!d) throw new Error(`nameplate: no design "${s}". Run "node bin/nameplate.mjs list".`);
			return d;
		});
	fs.mkdirSync(out, { recursive: true });
	const cfgHash = crypto.createHash('sha256').update(JSON.stringify(cfg)).digest('hex').slice(0, 12);
	const cacheRoot = path.join(ROOT, '.cache', cfgHash);
	fs.mkdirSync(cacheRoot, { recursive: true });
	const cfgFile = path.join(cacheRoot, 'config.json');
	fs.writeFileSync(cfgFile, JSON.stringify(cfg, null, 2));

	// A banner is up to date when its design folder, the shared lib/ and the config are unchanged.
	const libHash = hashDir(path.join(ROOT, 'lib'), crypto.createHash('sha256')).digest('hex');
	const results = {};
	const queue = [...want];
	const jobs = Math.max(1, Number(opts.jobs) || 1);
	async function worker() {
		for (let d = queue.shift(); d; d = queue.shift()) {
			const dest = path.join(out, d.slug);
			const lacking = (d.requires ?? []).filter(k => !cfg[k]);
			if (lacking.length) {
				console.log(`[${d.slug}] skipped: needs ${lacking.map(k => `--${k}`).join(', ')}`);
				results[d.slug] = { ok: true, skipped: true };
				continue;
			}
			const stamp = hashDir(d.dir, crypto.createHash('sha256')).update(d.build).update(libHash).update(cfgHash)
				// Designs that draw live data (e.g. a contribution calendar) rebuild once a day.
				.update(d.refresh === 'daily' ? new Date().toISOString().slice(0, 10) : '')
				.digest('hex').slice(0, 16);
			const stampFile = path.join(dest, '.stamp');
			const done = ['dark.svg', 'light.svg'].every(f => fs.existsSync(path.join(dest, f)));
			if (!opts.force && done && fs.existsSync(stampFile) && fs.readFileSync(stampFile, 'utf8') === stamp) {
				console.log(`[${d.slug}] up to date`);
				results[d.slug] = { ok: true, cached: true };
				continue;
			}
			fs.rmSync(dest, { recursive: true, force: true });
			fs.mkdirSync(dest, { recursive: true });
			const cache = path.join(cacheRoot, d.slug);
			fs.mkdirSync(cache, { recursive: true });
			const env = {
				...process.env,
				NAMEPLATE_CONFIG: cfgFile, NAMEPLATE_OUT: dest, NAMEPLATE_CACHE: cache, NAMEPLATE_ROOT: ROOT,
				PYTHONPATH: [path.join(ROOT, 'lib'), process.env.PYTHONPATH].filter(Boolean).join(path.delimiter),
				PYTHONDONTWRITEBYTECODE: '1',
			};
			const t0 = Date.now();
			console.log(`[${d.slug}] building "${d.name}" for ${cfg.name}`);
			const code = await run(d.build, d.dir, env, d.slug);
			const secs = ((Date.now() - t0) / 1000).toFixed(0);
			if (code !== 0) { results[d.slug] = { ok: false, error: `build exited with ${code}` }; console.log(`[${d.slug}] FAILED after ${secs}s`); continue; }
			const r = { ok: true, secs: Number(secs), files: {} };
			for (const theme of ['dark', 'light']) {
				const f = path.join(dest, `${theme}.svg`);
				if (!fs.existsSync(f)) { r.ok = false; r.error = `no ${theme}.svg written`; break; }
				const c = checkBanner(f);
				r.files[theme] = c;
				if (c.problems.length) { r.ok = false; r.error = `${theme}.svg: ${c.problems.join('; ')}`; }
			}
			if (r.ok) fs.writeFileSync(stampFile, stamp);
			results[d.slug] = r;
			console.log(`[${d.slug}] ${r.ok ? 'OK' : 'PROBLEM: ' + r.error} (${secs}s${r.files?.dark ? `, ${(r.files.dark.bytes / 1024).toFixed(0)} KB dark, ${(r.files.light?.bytes / 1024 || 0).toFixed(0)} KB light` : ''})`);
		}
	}
	await Promise.all(Array.from({ length: Math.min(jobs, want.length) }, worker));

	writeIndex(out, cfg);
	const failed = Object.entries(results).filter(([, r]) => !r.ok);
	console.log(`\n${want.length - failed.length}/${want.length} banners OK in ${path.relative(process.cwd(), out) || '.'}`);
	for (const [slug, r] of failed) console.log(`  ${slug}: ${r.error}`);
	process.exitCode = failed.length ? 1 : 0;
}

// index.json lists every banner in <out> that passes the checks (also ones built by earlier runs).
function writeIndex(out, cfg) {
	const designs = Object.fromEntries(listDesigns().map(d => [d.slug, d]));
	const banners = [];
	for (const slug of fs.readdirSync(out).sort()) {
		const d = designs[slug];
		const dark = path.join(out, slug, 'dark.svg'), light = path.join(out, slug, 'light.svg');
		if (!d || !fs.existsSync(dark) || !fs.existsSync(light)) continue;
		const cd = checkBanner(dark), cl = checkBanner(light);
		if (cd.problems.length || cl.problems.length) continue;
		banners.push({ design: slug, title: d.name, dark: `${slug}/dark.svg`, light: `${slug}/light.svg`, ...cd.size, bytes: { dark: cd.bytes, light: cl.bytes } });
	}
	fs.writeFileSync(path.join(out, 'index.json'), JSON.stringify({ generator: 'nameplate', name: cfg.name, banners }, null, 2) + '\n');
	return banners;
}

function rotate(opts) {
	const out = path.resolve(opts.out ?? 'nameplate');
	const index = JSON.parse(fs.readFileSync(path.join(out, 'index.json'), 'utf8'));
	if (!index.banners.length) throw new Error('nameplate: no banners in index.json; run build first');
	let current = null;
	try { current = JSON.parse(fs.readFileSync(path.join(out, 'banner.json'), 'utf8')).design; } catch {}
	const pool = index.banners.length > 1 ? index.banners.filter(b => b.design !== current) : index.banners;
	const pick = pool[crypto.randomInt(pool.length)];
	fs.copyFileSync(path.join(out, pick.dark), path.join(out, 'banner-dark.svg'));
	fs.copyFileSync(path.join(out, pick.light), path.join(out, 'banner-light.svg'));
	fs.writeFileSync(path.join(out, 'banner.json'), JSON.stringify({ design: pick.design, title: pick.title }, null, 2) + '\n');
	console.log(`banner: ${pick.title} (${pick.design})`);
}

function list() {
	for (const d of listDesigns()) console.log(`${d.slug.padEnd(24)} ${d.name}${d.tagline ? `: ${d.tagline}` : ''}`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
	const { cmd, opts } = parseArgs(process.argv.slice(2));
	try {
		if (cmd === 'build') await build(opts);
		else if (cmd === 'rotate') rotate(opts);
		else if (cmd === 'list') list();
		else {
			console.log(fs.readFileSync(fileURLToPath(import.meta.url), 'utf8').split('\n').slice(1, 9).map(l => l.replace(/^\/\/ ?/, '')).join('\n'));
		}
	} catch (e) {
		console.error(e.message);
		process.exitCode = 2;
	}
}
