// nameplate Worker: a different banner on every visit to a GitHub profile, with link buttons that match it.
//
//   GET /<user>/dark.svg               the banner (dark theme) from github.com/<user>/<user>, folder nameplate/
//   GET /<user>/light.svg              the same for the light theme
//   GET /<user>/link/<i>/dark.svg      link button i (0-based) in the same design's style; also light.svg
//   ?only=slug,slug                    pick only among these designs
//
// It reads <user>/<user>/HEAD/<DIR>/index.json (written by the nameplate build or Action) and returns the files
// with no-cache headers, so GitHub's image proxy fetches them again on every page view.
//
// A page view asks for the banner and every link button separately. So that they all show the same design, a
// Durable Object (one per user) remembers the last pick: requests that come within GAP_MS of the previous one
// belong to the same page view and get the same design; after a pause, the next request picks a new design.
// Only users listed in USERS are served (comma-separated, or "*" for anyone).
const RAW = 'https://raw.githubusercontent.com';
const USER_RE = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$/;
const FILE_RE = /^[\w.-]+(?:\/[\w.-]+)*\.svg$/;
const NO_CACHE = {
	'cache-control': 'no-cache, no-store, must-revalidate, max-age=0',
	pragma: 'no-cache',
	expires: '0',
};

function text(status, body) {
	return new Response(body + '\n', { status, headers: { 'content-type': 'text/plain; charset=utf-8', ...NO_CACHE } });
}

function allowed(env, user) {
	const list = String(env.USERS ?? '').split(',').map(s => s.trim().toLowerCase()).filter(Boolean);
	return list.includes('*') || list.includes(user.toLowerCase());
}

// index.json from the edge cache, refreshed in the background (stale-while-revalidate) once it is older than
// `ttl` seconds, so no visitor waits for GitHub. Only the very first request ever fetches it in line.
async function indexJson(url, key, ttl, ctx) {
	const cache = typeof caches !== 'undefined' ? caches.default : null;
	const refresh = async () => {
		const res = await fetch(url, { cf: { cacheTtl: 0 } });
		if (!res.ok) return null;
		const body = await res.text();
		try { JSON.parse(body); } catch { return null; }
		if (cache) await cache.put(key, new Response(body, { headers: { 'content-type': 'application/json', 'cache-control': 'max-age=31536000', 'x-fetched': String(Date.now()) } }));
		return body;
	};
	const hit = cache ? await cache.match(key) : null;
	if (hit) {
		if (Date.now() - Number(hit.headers.get('x-fetched') ?? 0) > ttl * 1000) ctx?.waitUntil?.(refresh().catch(() => {}));
		return hit.text();
	}
	return refresh();
}

async function cached(url, ttl) {
	// Cache GitHub's files at the edge for `ttl` seconds; the response to GitHub is never cached.
	return fetch(url, { cf: { cacheTtl: ttl, cacheEverything: true } });
}

export function pick(items, random = Math.random) {
	return items[Math.floor(random() * items.length) % items.length];
}

const safe = file => typeof file === 'string' && FILE_RE.test(file) && !file.split('/').includes('..');

// Remembers the design picked for the current page view of one user's profile, and deals the designs like
// cards: every design once, in a shuffled order, before any repeats, and a design never comes back sooner than
// half a round later, across rounds too (see deal).
// The state is kept in the object's storage, so it survives the object being evicted between visits.
export class Picker {
	constructor(ctx) {
		this.storage = ctx?.storage ?? null;
		this.state = null;
	}

	async fetch(request) {
		const { designs, gap } = await request.json();
		const s = this.state ??= (await this.storage?.get('state')) ?? { design: null, last: 0, deck: [] };
		const now = Date.now();
		if (!(s.design && designs.includes(s.design) && now - s.last < gap)) {
			let deck = s.deck.filter(d => designs.includes(d) && d !== s.design);
			if (!deck.length) deck = deal(designs, s.recent ?? (s.design ? [s.design] : []));
			s.design = deck.shift();
			s.deck = deck;
			s.recent = [...(s.recent ?? []), s.design].slice(-designs.length);
		}
		s.last = now;
		await this.storage?.put('state', s);
		return Response.json({ design: s.design });
	}
}

// Shuffles a new round so that no design is shown again within `spacing` views of its last showing (recent:
// the designs shown last, oldest first). With 6 designs a banner never repeats within 3 reloads, so the end of
// one round and the start of the next don't look like a repeat. A slot always has a design that fits.
export function deal(designs, recent = [], random = Math.random) {
	const spacing = Math.max(2, Math.ceil(designs.length / 2));
	const ago = d => { const i = recent.lastIndexOf(d); return i < 0 ? Infinity : recent.length - i; };
	const left = shuffle(designs, random), deck = [];
	while (left.length) {
		const i = left.findIndex(d => deck.length + ago(d) >= spacing);
		deck.push(...left.splice(Math.max(i, 0), 1));
	}
	return deck;
}

export function shuffle(items, random = Math.random) {
	const a = [...items];
	for (let i = a.length - 1; i > 0; i--) {
		const j = Math.floor(random() * (i + 1));
		[a[i], a[j]] = [a[j], a[i]];
	}
	return a;
}

async function choose(env, user, designs) {
	if (!env.PICKER) return pick(designs);
	const stub = env.PICKER.get(env.PICKER.idFromName(user.toLowerCase()));
	const res = await stub.fetch('https://picker/', {
		method: 'POST',
		body: JSON.stringify({ designs, gap: Number(env.GAP_MS ?? 2000) }),
	});
	return (await res.json()).design;
}

export default {
	async fetch(request, env, ctx) {
		const url = new URL(request.url);
		if (request.method !== 'GET' && request.method !== 'HEAD') return text(405, 'GET only');
		if (url.pathname === '/' || url.pathname === '') {
			return Response.redirect(env.HOME || 'https://github.com/federicobrancasi/nameplate', 302);
		}
		const m = url.pathname.match(/^\/([^/]+)\/(?:link\/(\d)\/)?(dark|light)(?:\.svg)?$/);
		if (!m) return text(404, 'Use /<github-user>/dark.svg, /<github-user>/light.svg or /<github-user>/link/<n>/dark.svg');
		const [, user, linkIndex, theme] = m;
		if (!USER_RE.test(user)) return text(400, 'Not a GitHub username');
		if (!allowed(env, user)) return text(403, `${user} is not served here. Deploy your own Worker: https://github.com/federicobrancasi/nameplate#a-new-banner-on-every-visit`);

		const dir = (env.DIR || 'nameplate').replace(/^\/+|\/+$/g, '');
		const base = `${RAW}/${user}/${user}/HEAD/${dir}`;
		const key = new Request(new URL(`/__index/${user.toLowerCase()}/${dir}`, request.url));
		const indexText = await indexJson(`${base}/index.json`, key, Number(env.INDEX_TTL ?? 300), ctx);
		if (indexText === null) return text(404, `No ${dir}/index.json in github.com/${user}/${user}`);
		const index = JSON.parse(indexText);

		const i = linkIndex === undefined ? null : Number(linkIndex);
		const fileOf = b => (i === null ? b?.[theme] : b?.links?.[i]?.[theme]);
		let banners = Array.isArray(index.banners) ? index.banners.filter(b => typeof b?.design === 'string' && safe(fileOf(b))) : [];
		const only = url.searchParams.get('only');
		if (only) {
			const want = new Set(only.split(',').map(s => s.trim()));
			banners = banners.filter(b => want.has(b.design));
		}
		if (!banners.length) return text(404, i === null ? 'No banners to choose from' : `No link ${i} to show`);

		const design = await choose(env, user, banners.map(b => b.design));
		const banner = banners.find(b => b.design === design) ?? banners[0];
		const file = fileOf(banner);
		// The edge cache is keyed on the build's version, so a new build is served as soon as GitHub has it.
		const v = typeof index.version === 'string' ? `?v=${encodeURIComponent(index.version)}` : '';
		const img = await cached(`${base}/${file}${v}`, Number(env.BANNER_TTL ?? (v ? 86400 : 300)));
		if (!img.ok) return text(502, `Could not load ${file}`);
		// Buffer it so the response has a Content-Length (image proxies such as GitHub's Camo prefer one).
		const body = await img.arrayBuffer();
		return new Response(request.method === 'HEAD' ? null : body, {
			headers: {
				'content-type': 'image/svg+xml',
				'content-length': String(body.byteLength),
				// The banner is an image: nothing in it may run or load from elsewhere, even if opened directly.
				'content-security-policy': "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:",
				'x-content-type-options': 'nosniff',
				'x-nameplate-design': banner.design,
				'access-control-allow-origin': '*',
				...NO_CACHE,
			},
		});
	},
};
