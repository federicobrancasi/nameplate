// npm test  (node --test worker/index.test.js)
// Runs the Worker's fetch handler against a fake raw.githubusercontent.com and an in-memory Durable Object.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import worker, { Picker, shuffle } from './src/index.js';

const DESIGNS = ['epicycles', 'lattice', 'riso'];
const INDEX = {
	generator: 'nameplate',
	name: 'Ada Lovelace',
	version: 'v1',
	links: [{ label: 'GitHub', url: 'https://github.com/ada', kind: 'github' }, { label: 'Email', url: 'mailto:ada@example.org', kind: 'email' }],
	banners: DESIGNS.map(d => ({
		design: d, dark: `${d}/dark.svg`, light: `${d}/light.svg`,
		links: [0, 1].map(i => ({ dark: `${d}/links/${i}-dark.svg`, light: `${d}/links/${i}-light.svg` })),
	})),
};
const FILES = { 'https://raw.githubusercontent.com/ada/ada/HEAD/nameplate/index.json': JSON.stringify(INDEX) };
for (const d of DESIGNS) for (const t of ['dark', 'light']) {
	FILES[`https://raw.githubusercontent.com/ada/ada/HEAD/nameplate/${d}/${t}.svg`] = `<svg id="${d}-${t}"/>`;
	for (const i of [0, 1]) FILES[`https://raw.githubusercontent.com/ada/ada/HEAD/nameplate/${d}/links/${i}-${t}.svg`] = `<svg id="${d}-link${i}-${t}"/>`;
}
globalThis.fetch = async url => { url = url.replace(/\?v=[\w-]+$/, ''); return FILES[url] !== undefined ? new Response(FILES[url]) : new Response('404', { status: 404 }); };

// A stand-in for the Durable Object namespace: one Picker per name, like Cloudflare's, each with its own
// storage. evict() drops the objects (as Cloudflare does when they're idle) but keeps their storage.
function namespace() {
	const objects = new Map(), stores = new Map();
	const storage = id => {
		if (!stores.has(id)) stores.set(id, new Map());
		const m = stores.get(id);
		return { get: async k => structuredClone(m.get(k)), put: async (k, v) => { m.set(k, structuredClone(v)); } };
	};
	return {
		idFromName: name => name,
		get: id => {
			if (!objects.has(id)) objects.set(id, new Picker({ storage: storage(id) }));
			const obj = objects.get(id);
			return { fetch: (url, init) => obj.fetch(new Request(url, init)) };
		},
		evict: () => objects.clear(),
	};
}
const env = (extra = {}) => ({ USERS: 'ada', DIR: 'nameplate', PICKER: namespace(), GAP_MS: '2000', ...extra });
const get = (path, e) => worker.fetch(new Request(`https://nameplate.test${path}`), e);
const realNow = Date.now;
const at = ms => { Date.now = () => ms; };
// Lets background work (index refreshes, fetching a new build's files) finish: the fakes never wait on a timer.
const settle = () => new Promise(r => setTimeout(r, 0));

test('serves a banner of the requested theme with no-cache headers', async () => {
	const res = await get('/ada/dark.svg', env());
	assert.equal(res.status, 200);
	assert.equal(res.headers.get('content-type'), 'image/svg+xml');
	assert.match(res.headers.get('cache-control'), /no-store/);
	const body = await res.text();
	assert.equal(res.headers.get('content-length'), String(new TextEncoder().encode(body).byteLength));
	assert.equal(body, `<svg id="${res.headers.get('x-nameplate-design')}-dark"/>`);
});

test('the banner and its link buttons of one page view show the same design', async () => {
	const e = env();
	for (let view = 0; view < 6; view++) {
		const t0 = 1_000_000 + view * 10_000;
		at(t0);
		const banner = await get('/ada/light.svg', e);
		const design = banner.headers.get('x-nameplate-design');
		at(t0 + 300);
		const link0 = await get('/ada/link/0/light.svg', e);
		at(t0 + 600);
		const link1 = await get('/ada/link/1/light.svg', e);
		assert.equal(link0.headers.get('x-nameplate-design'), design);
		assert.equal(link1.headers.get('x-nameplate-design'), design);
		assert.equal(await link1.text(), `<svg id="${design}-link1-light"/>`);
	}
	Date.now = realNow;
});

test('a new page view (after a pause) gets a different design', async () => {
	const e = env();
	let previous = null;
	for (let view = 0; view < 10; view++) {
		at(2_000_000 + view * 5_000);
		const design = (await get('/ada/dark.svg', e)).headers.get('x-nameplate-design');
		assert.notEqual(design, previous);
		previous = design;
	}
	Date.now = realNow;
});

test('every design is shown once before any repeats, never the same twice in a row', async () => {
	const e = env();
	const views = [];
	for (let view = 0; view < DESIGNS.length * 8; view++) {
		at(5_000_000 + view * 5_000);
		views.push((await get('/ada/dark.svg', e)).headers.get('x-nameplate-design'));
		if (view % 7 === 3) e.PICKER.evict();
	}
	Date.now = realNow;
	for (let i = 1; i < views.length; i++) assert.notEqual(views[i], views[i - 1], `view ${i} repeats`);
	for (let i = 0; i + DESIGNS.length <= views.length; i += DESIGNS.length) {
		assert.deepEqual(new Set(views.slice(i, i + DESIGNS.length)).size, DESIGNS.length, `round ${i / DESIGNS.length}: ${views.slice(i, i + DESIGNS.length)}`);
	}
});

test('with six designs a banner never comes back within three views, across rounds too', async () => {
	const designs = ['a', 'b', 'c', 'd', 'e', 'f'], views = [];
	for (let run = 0; run < 20; run++) {
		const picker = new Picker();
		for (let view = 0; view < designs.length * 10; view++) views.push(picker.choose(designs, 'banner', 2000));
		for (let i = 0; i + 3 <= views.length; i++) assert.equal(new Set(views.slice(i, i + 3)).size, 3, `run ${run}: ${views.join('')}`);
		for (let i = 0; i < views.length; i += designs.length) assert.equal(new Set(views.slice(i, i + designs.length)).size, designs.length);
		views.length = 0;
	}
});

test('a quick reload still gets a new design, and its buttons match it', async () => {
	const e = env();
	at(6_000_000);
	const first = (await get('/ada/dark.svg', e)).headers.get('x-nameplate-design');
	at(6_000_100);
	await get('/ada/link/0/dark.svg', e);
	at(6_001_100);
	assert.equal((await get('/ada/link/1/dark.svg', e)).headers.get('x-nameplate-design'), first);
	at(6_001_500);
	const link = (await get('/ada/link/1/dark.svg', e)).headers.get('x-nameplate-design');
	at(6_001_550);
	const second = (await get('/ada/dark.svg', e)).headers.get('x-nameplate-design');
	Date.now = realNow;
	assert.notEqual(second, first);
	assert.equal(link, second);
});

test('after a quiet spell (object evicted) it serves from its own storage, without asking GitHub', async () => {
	const e = env();
	await get('/ada/dark.svg?only=lattice', e);
	await settle();
	e.PICKER.evict();
	const seen = [], real = globalThis.fetch;
	globalThis.fetch = async (url, init) => { seen.push(url); return real(url, init); };
	const res = await get('/ada/dark.svg?only=lattice', e);
	globalThis.fetch = real;
	assert.equal(await res.text(), '<svg id="lattice-dark"/>');
	assert.deepEqual(seen, []);
});

test('fetches a new build\'s files in the background, before anyone asks for them', async () => {
	const e = env(), url = 'https://raw.githubusercontent.com/ada/ada/HEAD/nameplate/index.json';
	at(7_000_000);
	await get('/ada/dark.svg', e);
	await settle();
	const seen = [], real = globalThis.fetch;
	globalThis.fetch = async (u, init) => { seen.push(u); return real(u, init); };
	FILES[url] = JSON.stringify({ ...INDEX, version: 'v2' });
	at(7_000_000 + 301_000);
	await get('/ada/dark.svg', e);
	await settle();
	globalThis.fetch = real;
	FILES[url] = JSON.stringify(INDEX);
	Date.now = realNow;
	const want = DESIGNS.flatMap(d => ['dark', 'light'].flatMap(t => [`${d}/${t}.svg`, `${d}/links/0-${t}.svg`, `${d}/links/1-${t}.svg`]));
	for (const f of want) assert.ok(seen.includes(`https://raw.githubusercontent.com/ada/ada/HEAD/nameplate/${f}?v=v2`), f);
});

test('shuffle keeps every item', () => {
	assert.deepEqual(shuffle(['a', 'b', 'c', 'd']).sort(), ['a', 'b', 'c', 'd']);
});

test('links that arrive before the banner still match it', async () => {
	const e = env();
	at(3_000_000);
	const link = (await get('/ada/link/1/dark.svg', e)).headers.get('x-nameplate-design');
	at(3_000_150);
	const banner = (await get('/ada/dark.svg', e)).headers.get('x-nameplate-design');
	assert.equal(link, banner);
	Date.now = realNow;
});

test('without a Durable Object it still serves a random design', async () => {
	const seen = new Set();
	for (let i = 0; i < 40; i++) seen.add((await get('/ada/light', env({ PICKER: undefined }))).headers.get('x-nameplate-design'));
	assert.deepEqual([...seen].sort(), DESIGNS);
});

test('?only= limits the choice', async () => {
	for (let i = 0; i < 5; i++) {
		at(4_000_000 + i * 5_000);
		assert.equal((await get('/ada/dark.svg?only=lattice', env())).headers.get('x-nameplate-design'), 'lattice');
	}
	Date.now = realNow;
	assert.equal((await get('/ada/dark.svg?only=nope', env())).status, 404);
});

test('refuses users that are not listed, bad names, bad paths and missing links', async () => {
	assert.equal((await get('/someone/dark.svg', env())).status, 403);
	assert.equal((await get('/a..b/dark.svg', env())).status, 400);
	assert.equal((await get('/ada/blue.svg', env())).status, 404);
	assert.equal((await get('/ada', env())).status, 404);
	assert.equal((await get('/ada/link/7/dark.svg', env())).status, 404);
});

test('ignores index entries that point outside the folder', async () => {
	FILES['https://raw.githubusercontent.com/evil/evil/HEAD/nameplate/index.json'] = JSON.stringify({
		banners: [{ design: 'x', dark: '../../other/repo.svg', light: 'https://x.test/a.svg', links: [{ dark: 'a/../../b.svg' }] }],
	});
	const e = env({ USERS: '*' });
	assert.equal((await worker.fetch(new Request('https://nameplate.test/evil/dark.svg'), e)).status, 404);
	assert.equal((await worker.fetch(new Request('https://nameplate.test/evil/link/0/dark.svg'), e)).status, 404);
});

test('fetches the files with the build version, so a new build skips stale edge caches', async () => {
	const seen = [];
	const real = globalThis.fetch;
	globalThis.fetch = async (url, init) => { seen.push(url); return real(url, init); };
	FILES['https://raw.githubusercontent.com/ada/ada/HEAD/nameplate/index.json'] = JSON.stringify({ ...INDEX, version: 'abc123' });
	await get('/ada/dark.svg', env());
	globalThis.fetch = real;
	FILES['https://raw.githubusercontent.com/ada/ada/HEAD/nameplate/index.json'] = JSON.stringify(INDEX);
	assert.ok(seen.some(u => /\/dark\.svg\?v=abc123$/.test(u)), seen.join(', '));
});
