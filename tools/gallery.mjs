#!/usr/bin/env node
// Build the gallery website (GitHub Pages) from built banners.
//
//   node tools/gallery.mjs --set "Federico Brancasi=.cache/gallery/federico" [--set "Ada Lovelace=.cache/gallery/ada"] [--dest site/dist]
//
// Each --set is a name and a folder made by `nameplate build`. The first set is shown by default; the page
// can switch between them. Copies the banners to <dest>/banners/<n>/<slug>/{dark,light}.svg and writes
// <dest>/index.html from site/index.html.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { listDesigns } from '../bin/nameplate.mjs';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const args = process.argv.slice(2);
const sets = [];
let dest = path.join(ROOT, 'site', 'dist');
for (let i = 0; i < args.length; i++) {
	if (args[i] === '--set') { const [name, dir] = args[++i].split('='); sets.push({ name, dir: path.resolve(dir) }); }
	else if (args[i] === '--dest') dest = path.resolve(args[++i]);
}
if (!sets.length) { console.error('usage: node tools/gallery.mjs --set "Name=dir" [--set …] [--dest site/dist]'); process.exit(2); }

const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const REPO = 'federicobrancasi/nameplate';

fs.rmSync(dest, { recursive: true, force: true });
fs.mkdirSync(path.join(dest, 'banners'), { recursive: true });

const designs = listDesigns();
const sizes = {}; // slug -> [{w, h}] per set (aspect ratio for layout before the image loads)
sets.forEach((s, n) => {
	const index = JSON.parse(fs.readFileSync(path.join(s.dir, 'index.json'), 'utf8'));
	for (const b of index.banners) {
		const to = path.join(dest, 'banners', String(n), b.design);
		fs.mkdirSync(to, { recursive: true });
		for (const t of ['dark', 'light']) fs.copyFileSync(path.join(s.dir, b[t]), path.join(to, `${t}.svg`));
		(sizes[b.design] ??= [])[n] = { w: b.width, h: b.height, fluid: b.fluid };
	}
});

const shown = designs.filter(d => sizes[d.slug]?.[0]);
const cards = shown.map((d, i) => {
	const snippet = `designs: ${d.slug}`;
	const needs = (d.requires ?? []).length ? `<span class="needs">needs <code>${d.requires.map(esc).join('</code>, <code>')}</code></span>` : '';
	return `<article class="design" id="${esc(d.slug)}" data-slug="${esc(d.slug)}" data-sizes='${esc(JSON.stringify(sizes[d.slug]))}'>
	<header>
		<span class="n">${String(i + 1).padStart(2, '0')}</span>
		<h2><a href="#${esc(d.slug)}">${esc(d.name)}</a></h2>
		<p class="tagline">${esc(d.tagline ?? '')}</p>
	</header>
	<div class="frame"><div class="readme"><div class="slot"></div></div></div>
	<footer>
		<p class="about">${esc(d.about ?? '')}</p>
		<div class="actions">
			${needs}
			<button class="use" data-copy="${esc(snippet)}" title="Copy for the Action's designs: input">Use this design <code>${esc(d.slug)}</code></button>
			<a class="src" href="https://github.com/${REPO}/tree/main/designs/${esc(d.slug)}">Source</a>
		</div>
	</footer>
</article>`;
}).join('\n');

const tpl = fs.readFileSync(path.join(ROOT, 'site', 'index.html'), 'utf8');
const html = tpl
	.replaceAll('{{COUNT}}', String(shown.length))
	.replace('{{CARDS}}', cards)
	.replace('{{SETS}}', JSON.stringify(sets.map(s => s.name)).replace(/</g, '\\u003c'))
	.replaceAll('{{FIRST}}', shown[0]?.slug ?? '')
	.replaceAll('{{REPO}}', REPO);
fs.writeFileSync(path.join(dest, 'index.html'), html);
for (const f of fs.readdirSync(path.join(ROOT, 'site'))) {
	if (f === 'index.html' || f === 'dist') continue;
	fs.cpSync(path.join(ROOT, 'site', f), path.join(dest, f), { recursive: true });
}
fs.writeFileSync(path.join(dest, '.nojekyll'), '');
console.log(`gallery: ${shown.length} designs, ${sets.length} name set(s) -> ${path.relative(process.cwd(), dest)}/index.html`);
