#!/usr/bin/env node
// Preview README.md the way GitHub shows it, before publishing.
//
//   node tools/preview-readme.mjs            writes .cache/readme-preview/index.html
//   python3 -m http.server 8766              (from the repo root) then open http://127.0.0.1:8766/.cache/readme-preview/
//
// Renders README.md with GitHub's own markdown API (so its sanitizer applies), styled with GitHub's
// markdown CSS. Needs the gh CLI, logged in. ?theme=dark|light forces a theme.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const out = path.join(ROOT, '.cache', 'readme-preview');
fs.mkdirSync(out, { recursive: true });
const env = { ...process.env };
delete env.GITHUB_TOKEN;
const body = execFileSync('gh', ['api', 'markdown', '-f', 'mode=gfm', '-f', 'context=federicobrancasi/nameplate', '-F', `text=@${path.join(ROOT, 'README.md')}`], { env, encoding: 'utf8' });

const cssUrl = theme => `https://cdn.jsdelivr.net/npm/github-markdown-css@5/github-markdown-${theme}.min.css`;
const page = `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<base href="/"><title>nameplate: README preview</title>
<link id="light" rel="stylesheet" media="(prefers-color-scheme: light)" href="${cssUrl('light')}">
<link id="dark" rel="stylesheet" media="(prefers-color-scheme: dark)" href="${cssUrl('dark')}">
<style>
	body { margin: 0; padding: 24px 16px; background: #fff; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
	@media (prefers-color-scheme: dark) { body { background: #0d1117; } }
	body.light { background: #fff; } body.dark { background: #0d1117; }
	.box { max-width: 896px; box-sizing: border-box; margin: 0 auto; border: 1px solid #d1d9e0; border-radius: 6px; padding: 32px; }
	body.dark .box { border-color: #3d444d; }
	@media (prefers-color-scheme: dark) { body:not(.light) .box { border-color: #3d444d; } }
	.bar { max-width: 896px; margin: 0 auto 12px; font-size: 13px; color: #59636e; }
	.bar a { color: #4493f8; margin-left: 10px; }
</style></head>
<body><div class="bar">Local preview of github.com/federicobrancasi/nameplate, rendered by GitHub's markdown API.
<a href=".cache/readme-preview/?theme=dark">Dark</a><a href=".cache/readme-preview/?theme=light">Light</a><a href=".cache/readme-preview/">System</a></div>
<div class="box"><article class="markdown-body">${body}</article></div>
<script>
	const theme = new URLSearchParams(location.search).get('theme');
	if (theme) {
		document.body.classList.add(theme);
		document.getElementById('light').media = theme === 'light' ? 'all' : 'not all';
		document.getElementById('dark').media = theme === 'dark' ? 'all' : 'not all';
		for (const pic of document.querySelectorAll('picture')) {
			let chosen = null;
			for (const s of pic.querySelectorAll('source')) { if ((s.getAttribute('media') || '').includes(theme)) chosen = s.getAttribute('srcset'); s.remove(); }
			if (chosen) pic.querySelector('img').src = chosen;
		}
	}
	// github.com gives headings ids like this; the API output has none.
	for (const h of document.querySelectorAll('.markdown-body h1, .markdown-body h2, .markdown-body h3')) {
		h.id = h.textContent.trim().toLowerCase().replace(/[^\\p{L}\\p{N} -]/gu, '').replace(/ /g, '-');
	}
	for (const a of document.querySelectorAll('.markdown-body a[href^="#"]')) a.href = location.pathname + location.search + a.getAttribute('href');
</script></body></html>`;
fs.writeFileSync(path.join(out, 'index.html'), page);
console.log(`${path.relative(process.cwd(), path.join(out, 'index.html'))}: ${(body.match(/<picture>/g) ?? []).length} pictures`);
