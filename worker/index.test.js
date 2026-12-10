// node --test worker/
// Runs the Worker's fetch handler against a fake raw.githubusercontent.com.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import worker, { pick } from './src/index.js';

const INDEX = {
	generator: 'nameplate',
	name: 'Ada Lovelace',
	banners: [
		{ design: 'epicycles', dark: 'epicycles/dark.svg', light: 'epicycles/light.svg' },
		{ design: 'lattice', dark: 'lattice/dark.svg', light: 'lattice/light.svg' },
	],
};
const FILES = {
	'https://raw.githubusercontent.com/ada/ada/HEAD/nameplate/index.json': JSON.stringify(INDEX),
	'https://raw.githubusercontent.com/ada/ada/HEAD/nameplate/epicycles/dark.svg': '<svg id="epicycles-dark"/>',
	'https://raw.githubusercontent.com/ada/ada/HEAD/nameplate/epicycles/light.svg': '<svg id="epicycles-light"/>',
	'https://raw.githubusercontent.com/ada/ada/HEAD/nameplate/lattice/dark.svg': '<svg id="lattice-dark"/>',
	'https://raw.githubusercontent.com/ada/ada/HEAD/nameplate/lattice/light.svg': '<svg id="lattice-light"/>',
};
globalThis.fetch = async url => FILES[url] !== undefined ? new Response(FILES[url]) : new Response('404', { status: 404 });
const env = { USERS: 'ada', DIR: 'nameplate' };
const get = path => worker.fetch(new Request(`https://nameplate.test${path}`), env);

test('serves a banner of the requested theme with no-cache headers', async () => {
	const res = await get('/ada/dark.svg');
	assert.equal(res.status, 200);
	assert.equal(res.headers.get('content-type'), 'image/svg+xml');
	assert.match(res.headers.get('cache-control'), /no-store/);
	const body = await res.text();
	assert.equal(res.headers.get('content-length'), String(new TextEncoder().encode(body).byteLength));
	assert.match(body, /-dark"/);
	assert.match(body, new RegExp(res.headers.get('x-nameplate-design')));
});

test('picks among all banners over many requests', async () => {
	const seen = new Set();
	for (let i = 0; i < 40; i++) seen.add((await get('/ada/light')).headers.get('x-nameplate-design'));
	assert.deepEqual([...seen].sort(), ['epicycles', 'lattice']);
});

test('?only= limits the choice', async () => {
	for (let i = 0; i < 10; i++) assert.equal((await get('/ada/dark.svg?only=lattice')).headers.get('x-nameplate-design'), 'lattice');
	assert.equal((await get('/ada/dark.svg?only=nope')).status, 404);
});

test('refuses users that are not listed, bad names and bad paths', async () => {
	assert.equal((await get('/someone/dark.svg')).status, 403);
	assert.equal((await get('/a..b/dark.svg')).status, 400);
	assert.equal((await get('/ada/blue.svg')).status, 404);
	assert.equal((await get('/ada')).status, 404);
});

test('ignores index entries that point outside the folder', async () => {
	FILES['https://raw.githubusercontent.com/evil/evil/HEAD/nameplate/index.json'] = JSON.stringify({ banners: [{ design: 'x', dark: '../../other/repo.svg', light: 'https://x.test/a.svg' }] });
	const res = await worker.fetch(new Request('https://nameplate.test/evil/dark.svg'), { USERS: '*' });
	assert.equal(res.status, 404);
});

test('pick covers the whole list', () => {
	assert.equal(pick(['a', 'b', 'c'], () => 0), 'a');
	assert.equal(pick(['a', 'b', 'c'], () => 0.999999), 'c');
});
