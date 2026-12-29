# The OpenBeast brand kit

One look for every page a rig serves: the openbeast.ai tokens, the `OB` mark
and wordmark, the `>_` glyph in the browser tab, Geist. The guide is
[`docs/BRAND.md`](../../docs/BRAND.md).

| File | What it is |
|---|---|
| `tokens.css` | The colour, radius and font tokens. Dark is the website's screen theme; light is derived from its print palette. A page follows the system unless `<html data-theme="light">` or `<html data-theme="dark">` says otherwise |
| `brand.css` | The shared components: `.brand`, `.brand-mark`, `.brand-sub`, `.eyebrow`, `.section-head`, `.panel`, `.btn`, `.btn.primary`, `.pill`, the focus ring |
| `favicon.svg` | The glyph, byte-identical to the website's `public/favicon.svg` |
| `fonts/` | Geist and Geist Mono (one variable woff2 each) and their licence, `GEIST-OFL.txt` (SIL OFL 1.1) |
| `__init__.py` | `brand.style()`, `brand.embed()`, `brand.FAVICON`, `brand.FONTS`, `brand.THEME_COLOR` for the services and the sync script. Stdlib only |

## Each page embeds it

Pages here are single files, and each service is its own origin with its own
Content-Security-Policy. Nothing is linked across services. A page carries
`tokens.css` and `brand.css` verbatim between marker comments:

```css
/* brand:tokens:start */
…
/* brand:tokens:end */
/* brand:brand:start */
…
/* brand:brand:end */
```

Change the kit, then write it into every page with one command:

```bash
scripts/brand-sync.py           # rewrite the marked blocks, and the dashboard's copies of the icon and fonts
scripts/brand-sync.py --check   # change nothing; exit 1 if a page has drifted
python3 -m pytest tests/test_brand.py -q
```

A page generated in Python (the beast-chat transcript export, the beast-ark
index) calls `brand.style()` when it renders, so it has nothing to sync.

## A new page

1. In its stylesheet, before its own rules: two `@font-face` rules that name
   the fonts at the page's own origin, then the two empty marker pairs above.
2. Add the file to `PAGES` in `scripts/brand-sync.py` and run it.
3. Put the mark in the header:
   `<a class="brand" href="…"><span class="brand-mark" aria-hidden="true">OB</span><span class="brand-name">OPENBEAST</span><span class="brand-sub">the service's name</span></a>`.
4. Declare the icon (`<link rel="icon" href="…" type="image/svg+xml">`) and
   the theme-color pair, the light theme's `--void` and the dark one's
   (`brand.THEME_COLOR_LIGHT`, `brand.THEME_COLOR`):
   `<meta name="theme-color" content="#f4f7f3" media="(prefers-color-scheme: light)">`
   `<meta name="theme-color" content="#050806" media="(prefers-color-scheme: dark)">`.
   A dark-only page ([beast-watch](../../docs/BEAST_WATCH.md), `<html data-theme="dark">`) declares the
   single `<meta name="theme-color" content="#050806">`. A page with its own
   theme switch may set both contents to the chosen theme's value (as
   beast-diffusion does). Serve `favicon.svg` and
   the two fonts from this directory (`brand.FAVICON`, `brand.FONTS`). A CSP
   with `default-src 'none'` needs `font-src 'self'`.
5. Write the page's own rules on the tokens. Do not define a second palette.
6. Name the page's document and icon in `DOCUMENTS` in `tests/test_brand.py`.
