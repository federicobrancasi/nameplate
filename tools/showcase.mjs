#!/usr/bin/env node
// Refresh the showcase in README.md: every design, built for one name, shown in the repository itself.
//
//   node tools/showcase.mjs                    build every design for the showcase name, then update README.md
//   node tools/showcase.mjs --from <dir>       use banners already built into <dir> (by nameplate build)
//
// Copies the banners to showcase/<design>/{dark,light}.svg and rewrites the part of README.md between
// <!-- showcase:start --> and <!-- showcase:end -->.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { listDesigns } from '../bin/nameplate.mjs';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const SHOWCASE = {
	name: 'Federico Brancasi',
	role: 'Research engineer at Microsoft, working on *AI in VS Code*.',
	before: 'Before that, ML research at CERN and ETH Zürich.',
	website: 'branca.si',
	github: 'federicobrancasi',
	links: [
		['Repositories', 'https://github.com/federicobrancasi?tab=repositories'],
		['LinkedIn', 'https://www.linkedin.com/in/federicobrancasi/'],
		['X', 'https://x.com/brancasi'],
		['Email', 'mailto:federicobrancasi@gmail.com'],
		['branca.si', 'https://branca.si'],
	],
};

const args = process.argv.slice(2);
const fromIdx = args.indexOf('--from');
let from = fromIdx >= 0 ? path.resolve(args[fromIdx + 1]) : null;
if (!from) {
	from = path.join(ROOT, '.cache', 'showcase');
	const flags = Object.entries(SHOWCASE).flatMap(([k, v]) => k === 'links' ? v.flatMap(([l, u]) => ['--link', `${l}=${u}`]) : [`--${k}`, v]);
	execFileSync(process.execPath, [path.join(ROOT, 'bin', 'nameplate.mjs'), 'build', '--out', from, '--jobs', '3', ...flags], { stdio: 'inherit' });
}

const index = JSON.parse(fs.readFileSync(path.join(from, 'index.json'), 'utf8'));
if (index.name !== SHOWCASE.name) throw new Error(`${from} was built for ${index.name}, not ${SHOWCASE.name}`);
const built = new Map(index.banners.map(b => [b.design, b]));
const designs = listDesigns().filter(d => built.has(d.slug));
const missing = listDesigns().filter(d => !built.has(d.slug)).map(d => d.slug);
if (missing.length) throw new Error(`not built: ${missing.join(', ')}`);

const dest = path.join(ROOT, 'showcase');
fs.rmSync(dest, { recursive: true, force: true });
for (const d of designs) {
	fs.mkdirSync(path.join(dest, d.slug), { recursive: true });
	for (const t of ['dark', 'light']) fs.copyFileSync(path.join(from, built.get(d.slug)[t]), path.join(dest, d.slug, `${t}.svg`));
	(built.get(d.slug).links ?? []).forEach((l, i) => {
		fs.mkdirSync(path.join(dest, d.slug, 'links'), { recursive: true });
		for (const t of ['dark', 'light']) fs.copyFileSync(path.join(from, l[t]), path.join(dest, d.slug, 'links', `${i}-${t}.svg`));
	});
}

const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const anchor = name => name.toLowerCase().replace(/[^\p{L}\p{N} -]/gu, '').trim().replace(/ /g, '-');
const blocks = designs.map((d, i) => [
	`### ${d.name}`,
	'',
	`${d.tagline} Use it as \`${d.slug}\`.${(d.requires ?? []).length ? ` Needs \`${d.requires.join('`, `')}\`.` : ''}`,
	'',
	'<picture>',
	`  <source media="(prefers-color-scheme: dark)" srcset="showcase/${d.slug}/dark.svg">`,
	`  <img src="showcase/${d.slug}/light.svg" width="100%" alt="${esc(`${d.name}: ${d.tagline}`)}">`,
	'</picture>',
	'',
	...((built.get(d.slug).links ?? []).length ? [
		'<p align="center">',
		...index.links.map((l, i) => `  <a href="${esc(l.url)}"><picture><source media="(prefers-color-scheme: dark)" srcset="showcase/${d.slug}/links/${i}-dark.svg"><img src="showcase/${d.slug}/links/${i}-light.svg" alt="${esc(l.label)}"></picture></a>`),
		'</p>',
		'',
	] : []),
].join('\n'));
const toc = designs.map(d => `[${d.name}](#${anchor(d.name)})`).join(' · ');
const section = [
	'<!-- showcase:start -->',
	`<!-- Written by tools/showcase.mjs: edit the designs, then run it again. -->`,
	'',
	toc,
	'',
	...blocks,
	'<!-- showcase:end -->',
].join('\n');

const readmePath = path.join(ROOT, 'README.md');
const readme = fs.readFileSync(readmePath, 'utf8');
const re = /<!-- showcase:start -->[\s\S]*<!-- showcase:end -->/;
if (!re.test(readme)) throw new Error('README.md has no <!-- showcase:start --> … <!-- showcase:end --> markers');
fs.writeFileSync(readmePath, readme.replace(re, section));
const du = dir => fs.readdirSync(dir, { withFileTypes: true }).reduce((a, e) => a + (e.isDirectory() ? du(path.join(dir, e.name)) : fs.statSync(path.join(dir, e.name)).size), 0);
const bytes = du(dest);
console.log(`showcase: ${designs.length} designs for ${SHOWCASE.name}, ${(bytes / 1048576).toFixed(1)} MB in showcase/`);
