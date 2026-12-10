// Helpers shared by the Node design builds. Same contract as lib/nameplate.py:
// NAMEPLATE_CONFIG, NAMEPLATE_OUT, NAMEPLATE_CACHE and NAMEPLATE_ROOT are set by bin/nameplate.mjs.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const ROOT = process.env.NAMEPLATE_ROOT || path.dirname(path.dirname(fileURLToPath(import.meta.url)));
export const FONTS = path.join(ROOT, 'fonts');

export function config() {
	const file = process.env.NAMEPLATE_CONFIG;
	const data = file ? JSON.parse(fs.readFileSync(file, 'utf8')) : {
		name: 'Federico Brancasi',
		role: 'Research engineer at Microsoft, working on *AI in VS Code*.',
		before: 'Before that, ML research at CERN and ETH Zürich.',
		website: 'branca.si',
		github: 'federicobrancasi',
	};
	const out = {};
	for (const k of ['name', 'role', 'before', 'website', 'github']) out[k] = typeof data[k] === 'string' ? data[k].trim() : '';
	if (!out.name) throw new Error('nameplate: the config has no name');
	return out;
}

export function outDir() {
	const d = process.env.NAMEPLATE_OUT || path.join(process.cwd(), 'out');
	fs.mkdirSync(d, { recursive: true });
	return d;
}

export function cacheDir() {
	const d = process.env.NAMEPLATE_CACHE || path.join(process.cwd(), '.cache');
	fs.mkdirSync(d, { recursive: true });
	return d;
}

export function write(theme, data, ext = 'svg') {
	const p = path.join(outDir(), `${theme}.${ext}`);
	fs.writeFileSync(p, data);
	return p;
}

export function font(...parts) {
	const p = path.join(FONTS, ...parts);
	if (!fs.existsSync(p)) throw new Error(`nameplate: missing font ${p}`);
	return p;
}

export const words = name => name.trim().split(/\s+/);

export function splitTwo(name) {
	const w = words(name);
	if (w.length < 2) return [name];
	let best = null;
	for (let i = 1; i < w.length; i++) {
		const a = w.slice(0, i).join(' '), b = w.slice(i).join(' ');
		const score = Math.abs(a.length - b.length);
		if (!best || score < best[0]) best = [score, a, b];
	}
	return [best[1], best[2]];
}

export const firstName = name => words(name)[0];

const FOLD = { 'ß': 'ss', 'Æ': 'AE', 'æ': 'ae', 'Ø': 'O', 'ø': 'o', 'Ł': 'L', 'ł': 'l', 'Đ': 'D', 'đ': 'd', 'Œ': 'OE', 'œ': 'oe', 'Þ': 'Th', 'þ': 'th', '–': '-', '—': '-', '’': "'" };
export const fold = text => [...text.normalize('NFKD').replace(/\p{M}/gu, '')].map(c => FOLD[c] ?? c).join('');

// Launch Chrome for rendering. Uses the GPU when there is one; on CI runners without a GPU, WebGL
// falls back to SwiftShader (slower, same pixels). Set NAMEPLATE_SOFTWARE_GL=1 to force that locally.
export async function launchChrome() {
	const { chromium } = await import('playwright-core');
	const args = ['--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'];
	if (process.env.NAMEPLATE_SOFTWARE_GL === '1') args.push('--use-angle=swiftshader');
	return chromium.launch({ channel: 'chrome', args });
}

export const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);

// '*emphasis*' markup in the role/before lines: 'on *AI*.' -> [['on ', false], ['AI', true], ['.', false]].
export const spans = text => text.split('*').map((t, i) => [t, i % 2 === 1]).filter(([t]) => t);
export const plain = text => text.replace(/\*/g, '');
