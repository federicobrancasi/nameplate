#!/usr/bin/env node
// nameplate: build animated name banners for a GitHub profile README.
//
//   node bin/nameplate.mjs list
//   node bin/nameplate.mjs build --name "Ada Lovelace" [--role "…"] [--before "…"] [--website "…"] [--github user]
//                                [--link "LinkedIn=https://…" …] [--links "Label | URL" lines]
//                                [--designs all|slug,slug] [--out nameplate] [--jobs 1] [--force] [--prune]
//   node bin/nameplate.mjs build --config nameplate.json …
//   node bin/nameplate.mjs rotate [--out nameplate]       copy one random banner (and its links) to <out>/banner/
//   node bin/nameplate.mjs snippet [--out nameplate] [--base nameplate] [--worker https://host --user you | --design slug | --rotate]
//                                                         print the README markup for the banner and its links
//                                                         (--base: the folder's path as the README sees it)
//
// Every design lives in designs/<slug>/ with a design.json ({"name", "tagline", "build": "<command>", …}).
// Its build command runs in that folder and writes <out>/<slug>/dark.svg and light.svg, plus one button per
// link: <out>/<slug>/links/<i>-dark.svg and -light.svg. This script then checks each image against what
// GitHub accepts and writes <out>/index.json, which lists every banner with its links.
import { spawn } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { linkKind } from '../lib/nameplate.mjs';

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
		const value = next === undefined || next.startsWith('--') ? true : (i++, next);
		if (key === 'link') (opts.link ??= []).push(value);
		else opts[key] = value;
	}
	return { cmd, opts };
}

// 'Label=URL' (from --link) or 'Label | URL' (one per line, from --links or the Action's links input).
export function parseLinks(lines) {
	return lines.map(l => String(l).trim()).filter(Boolean).map(l => {
		const m = l.match(/^(.*?)\s*(?:\||=)\s*((?:https?:\/\/|mailto:)\S+)$/);
		if (!m || !m[1].trim()) throw new Error(`nameplate: a link must be "Label | https://…" (or Label=URL), not "${l}"`);
		return { label: m[1].trim(), url: m[2] };
	});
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
	if (typeof opts.links === 'string') cfg.links = parseLinks(opts.links.split('\n'));
	if (opts.link) cfg.links = parseLinks(opts.link);
	const out = {};
	for (const k of FIELDS) out[k] = typeof cfg[k] === 'string' ? cfg[k].trim() : '';
	if (!out.name) throw new Error('nameplate: give a name with --name "Your Name" (or "name" in --config)');
	out.links = (cfg.links ?? []).map(l => ({ label: String(l.label).trim(), url: String(l.url).trim() }));
	if (out.links.length > 8) throw new Error('nameplate: at most 8 links');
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

// Link buttons: one small SVG per link and theme, with a fixed px size that fits GitHub's phone column.
export function checkLinks(dest, count) {
	const problems = [];
	for (let i = 0; i < count; i++) {
		for (const theme of ['dark', 'light']) {
			const f = path.join(dest, 'links', `${i}-${theme}.svg`);
			if (!fs.existsSync(f)) { problems.push(`no links/${i}-${theme}.svg written`); continue; }
			const c = checkBanner(f);
			problems.push(...c.problems.map(p => `links/${i}-${theme}.svg: ${p}`));
			if (c.size && (c.size.fluid || c.size.width > 300 || c.size.height > 64)) problems.push(`links/${i}-${theme}.svg is ${c.size.width ?? '100%'} x ${c.size.height}: give it a fixed size of at most 300 x 64 px`);
		}
	}
	return problems;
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
			const lp = checkLinks(dest, cfg.links.length);
			if (r.ok && lp.length) { r.ok = false; r.error = lp.join('; '); }
			if (r.ok) fs.writeFileSync(stampFile, stamp);
			results[d.slug] = r;
			console.log(`[${d.slug}] ${r.ok ? 'OK' : 'PROBLEM: ' + r.error} (${secs}s${r.files?.dark ? `, ${(r.files.dark.bytes / 1024).toFixed(0)} KB dark, ${(r.files.light?.bytes / 1024 || 0).toFixed(0)} KB light` : ''})`);
		}
	}
	await Promise.all(Array.from({ length: Math.min(jobs, want.length) }, worker));

	// --prune (the Action uses it): the build names every design to show, so remove what earlier runs left of others.
	// Only design folders are touched: known designs, or ones a build stamped (a design since deleted).
	if (opts.prune) {
		const keep = new Set(want.filter(d => !results[d.slug]?.skipped).map(d => d.slug));
		const known = new Set(all.map(d => d.slug));
		for (const e of fs.readdirSync(out, { withFileTypes: true })) {
			if (!e.isDirectory() || keep.has(e.name)) continue;
			if (!known.has(e.name) && !fs.existsSync(path.join(out, e.name, '.stamp'))) continue;
			fs.rmSync(path.join(out, e.name), { recursive: true, force: true });
			console.log(`[${e.name}] removed: not in --designs`);
		}
	}

	writeIndex(out, cfg);
	const failed = Object.entries(results).filter(([, r]) => !r.ok);
	console.log(`\n${want.length - failed.length}/${want.length} banners OK in ${path.relative(process.cwd(), out) || '.'}`);
	for (const [slug, r] of failed) console.log(`  ${slug}: ${r.error}`);
	process.exitCode = failed.length ? 1 : 0;
}

// index.json lists every banner in <out> that passes the checks (also ones built by earlier runs), with its links.
function writeIndex(out, cfg) {
	const designs = Object.fromEntries(listDesigns().map(d => [d.slug, d]));
	const banners = [];
	for (const slug of fs.readdirSync(out).sort()) {
		const d = designs[slug];
		const dark = path.join(out, slug, 'dark.svg'), light = path.join(out, slug, 'light.svg');
		if (!d || !fs.existsSync(dark) || !fs.existsSync(light)) continue;
		const cd = checkBanner(dark), cl = checkBanner(light);
		if (cd.problems.length || cl.problems.length || checkLinks(path.join(out, slug), cfg.links.length).length) continue;
		const links = cfg.links.map((_, i) => ({ dark: `${slug}/links/${i}-dark.svg`, light: `${slug}/links/${i}-light.svg` }));
		banners.push({ design: slug, title: d.name, dark: `${slug}/dark.svg`, light: `${slug}/light.svg`, ...cd.size, bytes: { dark: cd.bytes, light: cl.bytes }, links });
	}
	const links = cfg.links.map(l => ({ ...l, kind: linkKind(l.url) }));
	// A hash of every listed file: servers that cache the files (the Worker) key their cache on it.
	const h = crypto.createHash('sha256');
	for (const b of banners) for (const f of [b.dark, b.light, ...b.links.flatMap(l => [l.dark, l.light])]) h.update(f).update(fs.readFileSync(path.join(out, f)));
	const version = h.digest('hex').slice(0, 12);
	fs.writeFileSync(path.join(out, 'index.json'), JSON.stringify({ generator: 'nameplate', version, name: cfg.name, role: cfg.role, before: cfg.before, links, banners }, null, 2) + '\n');
	return banners;
}

function readIndex(out) {
	const index = JSON.parse(fs.readFileSync(path.join(out, 'index.json'), 'utf8'));
	if (!index.banners?.length) throw new Error('nameplate: no banners in index.json; run build first');
	return index;
}

// Copy one random banner (not the current one) and its link buttons to <out>/banner/.
function rotate(opts) {
	const out = path.resolve(opts.out ?? 'nameplate');
	const index = readIndex(out);
	const dest = path.join(out, 'banner');
	let current = null;
	try { current = JSON.parse(fs.readFileSync(path.join(dest, 'banner.json'), 'utf8')).design; } catch {}
	const pool = index.banners.length > 1 ? index.banners.filter(b => b.design !== current) : index.banners;
	const pick = pool[crypto.randomInt(pool.length)];
	fs.rmSync(dest, { recursive: true, force: true });
	fs.mkdirSync(path.join(dest, 'links'), { recursive: true });
	fs.copyFileSync(path.join(out, pick.dark), path.join(dest, 'dark.svg'));
	fs.copyFileSync(path.join(out, pick.light), path.join(dest, 'light.svg'));
	(pick.links ?? []).forEach((l, i) => {
		fs.copyFileSync(path.join(out, l.dark), path.join(dest, 'links', `${i}-dark.svg`));
		fs.copyFileSync(path.join(out, l.light), path.join(dest, 'links', `${i}-light.svg`));
	});
	fs.writeFileSync(path.join(dest, 'banner.json'), JSON.stringify({ design: pick.design, title: pick.title }, null, 2) + '\n');
	console.log(`banner: ${pick.title} (${pick.design})`);
}

// The README markup: the banner, then one button per link, each its own <a>. Three ways to point at them:
//   --worker https://host --user you   a random design on every visit (from a nameplate Worker)
//   --design slug                      always the same design
//   (default)                          the banner picked by `rotate`, in <out>/banner/
export function snippet(index, { base = 'nameplate', worker, user, design } = {}) {
	const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
	const plain = s => String(s ?? '').replace(/\*/g, '');
	let banner, link;
	if (worker) {
		if (!user) throw new Error('nameplate: --worker needs --user <your GitHub username>');
		const w = worker.replace(/\/+$/, '');
		banner = t => `${w}/${user}/${t}.svg`;
		link = (i, t) => `${w}/${user}/link/${i}/${t}.svg`;
	} else if (design) {
		if (!index.banners.some(b => b.design === design)) throw new Error(`nameplate: no banner for "${design}" in index.json`);
		banner = t => `${base}/${design}/${t}.svg`;
		link = (i, t) => `${base}/${design}/links/${i}-${t}.svg`;
	} else {
		banner = t => `${base}/banner/${t}.svg`;
		link = (i, t) => `${base}/banner/links/${i}-${t}.svg`;
	}
	const alt = [index.name, plain(index.role), plain(index.before)].filter(Boolean).join('. ').replace(/\.\./g, '.');
	const pic = (dark, light, a) => `<picture><source media="(prefers-color-scheme: dark)" srcset="${esc(dark)}"><img src="${esc(light)}" alt="${esc(a)}"${a === alt ? ' width="100%"' : ''}></picture>`;
	const lines = ['<p align="center">', `  ${pic(banner('dark'), banner('light'), alt)}`, '</p>'];
	if (index.links?.length) {
		lines.push('', '<p align="center">');
		index.links.forEach((l, i) => lines.push(`  <a href="${esc(l.url)}">${pic(link(i, 'dark'), link(i, 'light'), l.label)}</a>`));
		lines.push('</p>');
	}
	return lines.join('\n') + '\n';
}

function list() {
	for (const d of listDesigns()) console.log(`${d.slug.padEnd(24)} ${d.name}${d.tagline ? `: ${d.tagline}` : ''}`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
	const { cmd, opts } = parseArgs(process.argv.slice(2));
	try {
		if (cmd === 'build') await build(opts);
		else if (cmd === 'rotate') rotate(opts);
		else if (cmd === 'snippet') {
			const out = path.resolve(opts.out ?? 'nameplate');
			process.stdout.write(snippet(readIndex(out), { base: opts.base ?? (typeof opts.out === 'string' ? opts.out : 'nameplate'), worker: opts.worker, user: opts.user, design: opts.design }));
		}
		else if (cmd === 'list') list();
		else {
			console.log(fs.readFileSync(fileURLToPath(import.meta.url), 'utf8').split('\n').slice(1, 11).map(l => l.replace(/^\/\/ ?/, '')).join('\n'));
		}
	} catch (e) {
		console.error(e.message);
		process.exitCode = 2;
	}
}
