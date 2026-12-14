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
// A page view asks for the banner and every link button separately. So that they all show the same design, one
// Durable Object per user (Picker) answers them all and keeps track of the current page view; every new page
// view gets the next design, however quickly it follows the last one.
//
// Speed: GitHub's image proxy (Camo) fetches from the eastern US, so the Picker is placed there (LOCATION) and
// keeps index.json and the files itself: a request is one short hop from the Worker, with nothing fetched from
// GitHub on the way. Only users listed in USERS are served (comma-separated, or "*" for anyone).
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

export function shuffle(items, random = Math.random) {
	const a = [...items];
	for (let i = a.length - 1; i > 0; i--) {
		const j = Math.floor(random() * (i + 1));
		[a[i], a[j]] = [a[j], a[i]];
	}
	return a;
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

const safe = file => typeof file === 'string' && FILE_RE.test(file) && !file.split('/').includes('..');
// Writes that don't hold up the response: losing one costs at most a repeated design or a fetch from GitHub.
const LATER = { allowUnconfirmed: true };

// Serves one user's banners. It deals the designs like cards (every design once, in a shuffled order, before any
// repeats, and none again within half a round; see deal), and remembers the current page view so its banner and
// buttons match. It keeps index.json and the files in memory and in its storage, so a visit after a quiet spell
// (when Cloudflare has evicted the object) is still served without asking GitHub; index.json is refreshed in the
// background once it is older than indexTtl seconds.
export class Picker {
	constructor(ctx) {
		this.ctx = ctx ?? null;
		this.storage = ctx?.storage ?? null;
		this.view = { design: null, start: 0, seen: [] };
		this.deck = [];
		this.recent = [];
		this.index = null; // { url, body, data, at }
		this.files = new Map(); // "<version>/<file>" -> ArrayBuffer
	}

	async load() {
		const [state, index] = await Promise.all([this.storage?.get('state'), this.storage?.get('index')]);
		if (state) {
			this.view = { design: state.design, start: state.start, seen: [] };
			this.deck = state.deck ?? [];
			this.recent = state.recent ?? [];
		}
		if (index) this.index = { ...index, data: JSON.parse(index.body) };
	}

	async fetch(request) {
		const q = await request.json();
		await (this.loading ??= this.load());
		const base = `${RAW}/${q.user}/${q.user}/HEAD/${q.dir}`;
		const index = await this.indexAt(`${base}/index.json`, q.indexTtl ?? 300);
		if (!index) return text(404, `No ${q.dir}/index.json in github.com/${q.user}/${q.user}`);

		const i = q.i;
		const fileOf = b => (i === null ? b?.[q.theme] : b?.links?.[i]?.[q.theme]);
		let banners = Array.isArray(index.banners) ? index.banners.filter(b => typeof b?.design === 'string' && safe(fileOf(b))) : [];
		if (q.only) {
			const want = new Set(q.only.split(',').map(s => s.trim()));
			banners = banners.filter(b => want.has(b.design));
		}
		if (!banners.length) return text(404, i === null ? 'No banners to choose from' : `No link ${i} to show`);

		const design = this.choose(banners.map(b => b.design), i === null ? 'banner' : `link${i}`, q.gap ?? 5000);
		const banner = banners.find(b => b.design === design) ?? banners[0];
		const version = typeof index.version === 'string' ? index.version : null;
		const body = await this.file(base, fileOf(banner), version, q.fileTtl ?? (version ? 86400 : 300));
		if (!body) return text(502, `Could not load ${fileOf(banner)}`);
		return new Response(body, { headers: { 'content-type': 'image/svg+xml', 'x-nameplate-design': banner.design } });
	}

	// The design for this request. A page view asks for each of its images once: a request for an image the
	// current view has already shown, or one that comes more than `gap` ms after the view began, is a new view,
	// so even the quickest reload gets a new design. The images of one view can come in any order.
	choose(designs, image, gap) {
		const v = this.view, now = Date.now();
		if (!(v.design && designs.includes(v.design) && now - v.start < gap && !v.seen.includes(image))) {
			let deck = this.deck.filter(d => designs.includes(d) && d !== v.design);
			if (!deck.length) deck = deal(designs, this.recent);
			this.view = { design: deck.shift(), start: now, seen: [] };
			this.deck = deck;
			this.recent = [...this.recent, this.view.design].slice(-designs.length);
			this.storage?.put('state', { design: this.view.design, start: now, deck, recent: this.recent }, LATER);
		}
		this.view.seen.push(image);
		return this.view.design;
	}

	async indexAt(url, ttl) {
		if (this.index?.url !== url) return (await this.refresh(url))?.data ?? null;
		if (Date.now() - this.index.at > ttl * 1000) {
			const later = this.refresh(url);
			this.ctx?.waitUntil?.(later);
		}
		return this.index.data;
	}

	// Fetches index.json again (one fetch at a time). A new build drops the files of the old one.
	refresh(url) {
		return this.refreshing ??= (async () => {
			try {
				const res = await fetch(url, { cf: { cacheTtl: 0 } });
				const body = res.ok ? await res.text() : null;
				const data = body === null ? null : JSON.parse(body);
				if (!data || typeof data !== 'object') throw new Error('no index');
				const old = this.index;
				this.index = { url, body, data, at: Date.now() };
				if (old?.body !== body) this.storage?.put('index', { url, body, at: this.index.at }, LATER);
				if (old && old.data?.version !== data.version) this.forget(data.version);
				if (old?.data?.version !== data.version) {
					const warming = this.warm(url.slice(0, -'/index.json'.length), data);
					this.ctx?.waitUntil?.(warming);
				}
				return this.index;
			} catch {
				if (this.index?.url === url) this.index.at = Date.now(); // keep the old one, and try again later
				return this.index?.url === url ? this.index : null;
			} finally {
				this.refreshing = null;
			}
		})();
	}

	async file(base, file, version, ttl) {
		const key = version && `${version}/${file}`;
		let body = key && (this.files.get(key) ?? await this.storage?.get(`file:${key}`));
		if (body) return this.files.set(key, body), body;
		const res = await fetch(`${base}/${file}${version ? `?v=${encodeURIComponent(version)}` : ''}`, { cf: { cacheTtl: ttl, cacheEverything: true } });
		if (!res.ok) return null;
		body = await res.arrayBuffer();
		if (key) {
			this.files.set(key, body);
			this.storage?.put(`file:${key}`, body, LATER);
		}
		return body;
	}

	// Fetches every file of a new build in the background, a few at a time, so no visitor waits for GitHub.
	async warm(base, index) {
		if (typeof index.version !== 'string' || !Array.isArray(index.banners)) return;
		const files = index.banners.flatMap(b => ['dark', 'light'].flatMap(t => [b?.[t], ...(b?.links ?? []).map(l => l?.[t])])).filter(safe);
		for (let i = 0; i < files.length; i += 4) {
			await Promise.all(files.slice(i, i + 4).map(f => this.file(base, f, index.version, 86400).catch(() => null)));
		}
	}

	async forget(version) {
		for (const key of this.files.keys()) if (!key.startsWith(`${version}/`)) this.files.delete(key);
		const stored = await this.storage?.list?.({ prefix: 'file:' });
		const old = [...(stored?.keys() ?? [])].filter(k => !k.startsWith(`file:${version}/`));
		if (old.length) await this.storage.delete(old);
	}
}

// The user's Picker, placed where GitHub's image proxy fetches from (eastern North America) unless LOCATION says
// otherwise. A location hint only applies when an object is first made, so the name includes it.
function picker(env, user) {
	const where = env.LOCATION || 'enam';
	return env.PICKER.get(env.PICKER.idFromName(`${user.toLowerCase()}@${where}`), { locationHint: where });
}

export default {
	async fetch(request, env) {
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

		const q = {
			user,
			dir: (env.DIR || 'nameplate').replace(/^\/+|\/+$/g, ''),
			theme,
			i: linkIndex === undefined ? null : Number(linkIndex),
			only: url.searchParams.get('only'),
			gap: env.GAP_MS ? Number(env.GAP_MS) : undefined,
			indexTtl: env.INDEX_TTL ? Number(env.INDEX_TTL) : undefined,
			fileTtl: env.BANNER_TTL ? Number(env.BANNER_TTL) : undefined,
		};
		const t0 = Date.now();
		const init = { method: 'POST', body: JSON.stringify(q) };
		// Without a Durable Object (a test, or a deploy without one) every request picks on its own.
		const res = env.PICKER ? await picker(env, user).fetch('https://picker/', init) : await new Picker().fetch(new Request('https://picker/', init));
		if (!res.ok) return text(res.status, (await res.text()).trim());
		// Buffer it so the response has a Content-Length (image proxies such as GitHub's Camo prefer one).
		const body = await res.arrayBuffer();
		return new Response(request.method === 'HEAD' ? null : body, {
			headers: {
				'content-type': 'image/svg+xml',
				'content-length': String(body.byteLength),
				// The banner is an image: nothing in it may run or load from elsewhere, even if opened directly.
				'content-security-policy': "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:",
				'x-content-type-options': 'nosniff',
				'x-nameplate-design': res.headers.get('x-nameplate-design'),
				'server-timing': `picker;dur=${Date.now() - t0}`,
				'access-control-allow-origin': '*',
				...NO_CACHE,
			},
		});
	},
};
