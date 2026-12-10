// nameplate Worker: a different banner on every visit to a GitHub profile.
//
//   GET /<user>/dark.svg   a random banner (dark theme) from github.com/<user>/<user>, folder nameplate/
//   GET /<user>/light.svg  the same for the light theme
//   ?only=slug,slug        pick only among these designs
//
// It reads <user>/<user>/HEAD/<DIR>/index.json (written by the nameplate build or Action), picks one banner
// at random, and returns it with no-cache headers, so GitHub's image proxy fetches a new one on each
// page view. Only users listed in USERS are served (comma-separated, or "*" for anyone).
const RAW = 'https://raw.githubusercontent.com';
const USER_RE = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$/;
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

async function cached(url, ttl) {
	// Cache GitHub's files at the edge for `ttl` seconds; the response to GitHub is never cached.
	return fetch(url, { cf: { cacheTtl: ttl, cacheEverything: true } });
}

export function pick(banners, random = Math.random) {
	return banners[Math.floor(random() * banners.length) % banners.length];
}

export default {
	async fetch(request, env) {
		const url = new URL(request.url);
		if (request.method !== 'GET' && request.method !== 'HEAD') return text(405, 'GET only');
		if (url.pathname === '/' || url.pathname === '') {
			return Response.redirect(env.HOME || 'https://github.com/federicobrancasi/nameplate', 302);
		}
		const m = url.pathname.match(/^\/([^/]+)\/(dark|light)(?:\.svg)?$/);
		if (!m) return text(404, 'Use /<github-user>/dark.svg or /<github-user>/light.svg');
		const [, user, theme] = m;
		if (!USER_RE.test(user)) return text(400, 'Not a GitHub username');
		if (!allowed(env, user)) return text(403, `${user} is not served here. Deploy your own Worker: https://github.com/federicobrancasi/nameplate#a-new-banner-on-every-visit`);

		const dir = (env.DIR || 'nameplate').replace(/^\/+|\/+$/g, '');
		const base = `${RAW}/${user}/${user}/HEAD/${dir}`;
		const res = await cached(`${base}/index.json`, Number(env.INDEX_TTL ?? 300));
		if (!res.ok) return text(404, `No ${dir}/index.json in github.com/${user}/${user}`);
		let index;
		try { index = await res.json(); } catch { return text(502, 'index.json is not valid JSON'); }
		let banners = Array.isArray(index.banners) ? index.banners.filter(b => typeof b?.[theme] === 'string' && /^[\w.-]+\/[\w.-]+\.svg$/.test(b[theme])) : [];
		const only = url.searchParams.get('only');
		if (only) {
			const want = new Set(only.split(',').map(s => s.trim()));
			banners = banners.filter(b => want.has(b.design));
		}
		if (!banners.length) return text(404, 'No banners to choose from');

		const banner = pick(banners);
		const img = await cached(`${base}/${banner[theme]}`, Number(env.BANNER_TTL ?? 3600));
		if (!img.ok) return text(502, `Could not load ${banner[theme]}`);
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
