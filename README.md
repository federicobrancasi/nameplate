<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/banner-dark.svg">
    <img src="docs/banner-light.svg" width="100%" alt="nameplate, written in script by a chain of turning circles. Animated name banners for your GitHub profile.">
  </picture>
</p>

<p align="center"><b><a href="https://branca.si/nameplate/">See all the designs →</a></b></p>

Animated name banners for your GitHub profile README. Pick the designs you like, and a GitHub Action builds them with your name and role. Every banner is one self-contained SVG: it has dark and light versions, works on desktop and phone, and plays at full speed in Safari too.

## Put one on your profile

Your profile README lives in the repository named after you (`github.com/<you>/<you>`).

**1. Add the workflow** as `.github/workflows/nameplate.yml`, then run it once from the Actions tab:

```yaml
name: nameplate
on:
  workflow_dispatch:
  schedule:
    - cron: "17 * * * *"   # a new banner every hour
permissions:
  contents: write
jobs:
  banners:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: federicobrancasi/nameplate@v1
        with:
          name: Ada Lovelace
          role: Mathematician, writing the *first program*.
          designs: epicycles, lattice, murmuration   # or: all
          rotate: true
```

It writes every banner to `nameplate/<design>/dark.svg` and `light.svg`. With `rotate: true` it also copies one at random to `nameplate/banner-dark.svg` and `banner-light.svg`.

**2. Show it in your README:**

```html
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="nameplate/banner-dark.svg">
  <img src="nameplate/banner-light.svg" width="100%" alt="Ada Lovelace">
</picture>
```

To always show one design, point at `nameplate/epicycles/dark.svg` and `light.svg` instead.

Links can't live inside an image, so put yours on a line under the banner.

### Inputs

| Input | | |
|---|---|---|
| `name` | required | Your name. |
| `role` | optional | One line about what you do. Wrap words in `*asterisks*` to emphasise them. |
| `before` | optional | A second, quieter line, e.g. `Before that, research at CERN.` |
| `website` | optional | Your website, without `https://`. Shown by the designs that print one. |
| `github` | defaults to the repo owner | Used by the designs that draw your contributions. |
| `designs` | `all` | Comma-separated design names from the [gallery](https://branca.si/nameplate/). |
| `out` | `nameplate` | Folder to write the banners to. |
| `rotate` | `false` | Copy one random banner to `banner-dark.svg` and `banner-light.svg`. |
| `commit` | `true` | Commit and push the banners. |

The first run builds every design you picked, which can take a while. Some designs simulate thousands of birds or a whole fluid. After that, runs only rebuild what changed.

## A new banner on every visit

GitHub caches README images, so a banner that changes on every page view needs a small server that picks one at random each time. [`worker/`](worker/) is that server, as a Cloudflare Worker that fits the free plan:

1. Set `USERS` in `worker/wrangler.toml` to your GitHub username.
2. Run `cd worker && npx wrangler deploy`.
3. In your README, use `https://nameplate.<your-subdomain>.workers.dev/<you>/dark.svg` and `…/light.svg`.

It reads `nameplate/index.json` from your profile repository, so keep the workflow above running; `rotate` isn't needed. Add `?only=epicycles,lattice` to the URL to pick among some designs only.

## Build locally

```sh
pip install -r requirements.txt
npm install
node bin/nameplate.mjs list
node bin/nameplate.mjs build --name "Ada Lovelace" --role "Mathematician" --designs epicycles --out out
node tools/check.mjs --out out          # screenshots as a README shows them
```

You need Python 3.9 or newer, Node 20 or newer, and Google Chrome (some designs render in Chrome).

## How a design works

Each design is a folder in [`designs/`](designs/) with:
- a `design.json` (its name, tagline and build command);
- the code that builds it.

The runner calls the build command with:
- `NAMEPLATE_CONFIG`: a JSON file holding `name`, `role`, `before`, `website` and `github`;
- `NAMEPLATE_OUT`: where to write `dark.svg` and `light.svg`.

Shared helpers are in [`lib/`](lib/): reading the config, text as SVG paths, and Hershey single-stroke fonts. [`designs/epicycles`](designs/epicycles) is a small, complete example.

Every banner must:
- be self-contained SVG;
- stay under 3 MB per theme;
- have a size of its own (`viewBox`, or a width and height);
- honour `prefers-reduced-motion`.

`node tools/motion-check.mjs <design> --out out` (macOS) checks that it plays at full speed in Safari.

## Credits

The designs and code are by [Federico Brancasi](https://branca.si), under the [MIT licence](LICENSE).

The fonts in [`fonts/`](fonts/) keep their own licences: the SIL Open Font License, and for the Hershey fonts the acknowledgment in [`fonts/hershey/LICENCE.txt`](fonts/hershey/LICENCE.txt).
