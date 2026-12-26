# beast-docs — current platform developer docs, mirrored offline

**The problem.** The local model has a fixed training cutoff and no live
learning. SwiftUI, UIKit, Jetpack Compose and the Android Gradle Plugin
rename, deprecate and add APIs every few months. A model asked to write a
SwiftUI navigation flow today will reach for `NavigationView`, which Apple's
own page now marks deprecated in favour of `NavigationStack`. beast-lang
already solved this for *languages*, using the installed compiler as ground
truth. Nothing solved it for *platform frameworks*. This rig has no Swift
toolchain and no Android SDK, so the only authority available is the
publisher's documentation.

**What it is.** `scripts/docs.sh` and `agents/docs/`. They keep a local
mirror of the official pages: developer.apple.com DocC JSON,
developer.android.com's own markdown, and any static-HTML developer site.
Since 2026-11-29 that includes the programs OpenBeast itself is built from
(OpenCode, llama.cpp, vLLM, ComfyUI, FastAPI, Open WebUI, the Model Context
Protocol, Docker, the DGX Spark guide, the Hugging Face Hub, SearXNG): their
flags and config keys move as fast as SwiftUI does, and the local model
developing OpenBeast offline has no other way to check one (§2.5).
Every page carries its URL and the date it was fetched. The mirror can be
searched with no network. A single page can be fetched live when the network
is up, and the live path knows about island mode. A mirror can be built on a
connected box and carried to an air-gapped one as a hash-verified tarball.

```bash
./scripts/docs.sh sources                                   # what can be mirrored (--json for a program)
./scripts/docs.sh sync swiftui --max-pages 300 --accept-terms
./scripts/docs.sh sync android-compose --max-pages 300
./scripts/docs.sh sync opencode                             # the stack's own tools: 72 pages, about 90 s
./scripts/docs.sh search NavigationStack
./scripts/docs.sh search "mcp servers" --source opencode
./scripts/docs.sh read swiftui:/documentation/swiftui/navigationstack
./scripts/docs.sh live NavigationStack --source swiftui     # the official page, now
./scripts/docs.sh status                                    # pages, age, STALE flags (--doctor: doctor.sh's rows)
./scripts/docs.sh pack mirror.tar.gz && ./scripts/docs.sh unpack mirror.tar.gz   # on the offline box
```

For Tailscale outages, use the [offline LAN guide and mirrored Tailscale reference](TAILSCALE_OFFLINE.md).

A model reaches it in two ways: the **`platform_docs` tool** on the
MCP/WebUI surface, and **`scripts/docs.sh` through bash**. The
**`platform-docs` skill** teaches when to use each (§5).

---

## 1. How it relates to beast-lang

beast-lang ([`BEAST_LANG_PLAN.md`](BEAST_LANG_PLAN.md)) acquires language
corpora, introspects the installed toolchains and serves verified claims.
beast-docs borrows its design wherever the problem matches and departs from
it where the problem differs. Each departure is stated.

| | beast-lang | beast-docs |
|---|---|---|
| ground truth | the **installed toolchain** (L1) | the **publisher's page**. No toolchain here can confirm a SwiftUI claim (no Swift, no Android SDK on the rig) |
| trust tier | VERIFIED / GENERATED; CURATED is never served | everything is a DOCUMENT, in beast-lang's terms CURATED. It is **served only on request, labelled with its provenance, and never injected unasked** |
| corpus location | outside git (`$OPENBEAST_LANG_DIR`); "ship the acquirer, not the corpus" (§6 licensing) | same rule: `$OPENBEAST_DOCS_DIR`, default `~/.openbeast/docs`. Apple's text is "All rights reserved" (§2.3) |
| provenance | manifest per artifact: URL, sha256, licence, fetch date | manifest per source: URL → file, `fetched_at`, `checked_at`, ETag, Last-Modified, sha256, licence. Each page file also carries a header with the same facts |
| acquisition | explicit, operator-run, idempotent, resumable, OFFLINE-aware; URLs resolved through indexes, never hard-coded artifacts | same: `docs.sh sync` is operator-run, incremental and resumable, and refuses under OFFLINE / island. Discovery goes through the site's own index (DocC topic graph, `llms.txt`, sitemap) |
| serving facade | no-raise, lazy, bounded (`agents/lang/__init__.py`) | the same shape (`agents/docs/__init__.py`) |
| pull surface | `language_reference` on MCP/WebUI, admin-only, **not** in the runner | `platform_docs`, with the same placement and the same reasons |
| "not a web fetcher at agent time" (§8) | strict | **relaxed on purpose, and fenced.** Max asked for live traversal. Live mode fetches only hosts named in `sources.toml`, obeys robots.txt, uses the `fetch` tool's SSRF machinery, and with no route it does not dial at all |

The two tools answer different questions and never compete. For **what
will compile here** (zig, C/C++, Rust, Go, Python), use `language_reference`.
For **what the platform vendor says the API is** (SwiftUI, Compose, AGP), use
`platform_docs`. When they disagree, the compiler wins. The skill says so.

---

## 2. Research (2026-11-15, primary sources)

### 2.1 Apple

- **Pages are a JS app; the content is DocC JSON.**
  `https://developer.apple.com/tutorials/data/documentation/swiftui.json`
  returned 200 `application/json` with `ETag` and `Last-Modified` and
  `Cache-Control: max-age=300` (fetched 2026-11-15 19:25 UTC). The JSON is
  the DocC RenderNode format, `schemaVersion 0.3.0`. Top-level keys:
  `abstract, hierarchy, identifier, kind, legalNotices, metadata,
  primaryContentSections, schemaVersion, sections, topicSections, variants,
  references`. Per-symbol pages work the same way:
  `/tutorials/data/documentation/swiftui/navigationstack.json` and
  `/…/view/navigationdestination(for:destination:).json` both returned 200.
  `metadata.platforms[]` carries `introducedAt`, `deprecatedAt` and
  `message`. For example `NavigationView` now reads `deprecatedAt 27.3`,
  "use NavigationStack or NavigationSplitView instead".
- **An index endpoint exists.** `https://developer.apple.com/tutorials/data/index/swiftui`
  returned 200: 1.4 MB of JSON, `schemaVersion 0.1.2`, keys
  `includedArchiveIdentifiers, interfaceLanguages`. It is not used yet,
  because the topic graph is enough for bounded crawls. It is the obvious
  discovery source for a full mirror (§8).
- **robots.txt** (`https://developer.apple.com/robots.txt`, 2026-11-15):
  `User-agent: *` disallows `/cgi-bin/ /click/ /documentation/dataformats/
  /reference/ /search/ /survey/ /temp/ /unsubscribe/` and some forum paths.
  **`/tutorials/data/` and `/documentation/` are allowed.** There is no
  Crawl-delay. *Note:* one of our fetches that day got the HTML 404 page
  instead of the file, which robots semantics treat as "no rules". That is
  why sync checks robots against **both** the JSON URL it requests and the
  human page that URL stands for: a 404'd robots.txt must not open
  `/documentation/dataformats/`.

### 2.2 Android

- **The site serves its own markdown.** Every DevSite page is also published
  at `<page>.md.txt` (`text/markdown`). For example
  `https://developer.android.com/develop/ui/compose/lists.md.txt` returned
  200 on 2026-11-15. Sections publish an **`llms.txt`** index of those files.
  `https://developer.android.com/develop/ui/llms.txt` lists 622 pages, 383
  of them under `/develop/ui/compose`. That is cleaner than scraping HTML, so
  the Android sources use the `markdown` adapter. The `.md.txt` files send no
  ETag or Last-Modified, so incremental sync compares content hashes instead
  (§3.3). The HTML pages send Last-Modified only.
- **robots.txt** (2026-11-15): `User-Agent: *` disallows `/*?*authuser=`,
  `/assets/css/ /assets/images/ /assets/js/ /guide/samples/ /images/
  /partners/ /sdk/OLD_RELEASENOTES /sdk/RELEASENOTES /sdk/older_releases
  /shareables/`, with `Allow: /images/social/`. A separate
  `User-agent: Google-DevRel` group allows everything. There is no
  Crawl-delay. The `Sitemap: https://developer.android.com/sitemap.xml` is an
  index of 10 children holding 186,094 URLs; 77,161 of them carry no `?hl=`,
  and 339 sit under `/develop/ui/compose`. A child sitemap is 1–37 MB
  depending on compression, so sitemap discovery exists for full mirrors
  only.
- **No official downloadable docs bundle.** The SDK repository manifest
  (`https://dl.google.com/android/repository/repository2-3.xml`, 652
  packages) has no `docs` package any more.
- **Licence** (`https://developer.android.com/license`): "Unless otherwise
  noted, the documentation on this site, including any code shown in it, is
  made available to you under the Apache 2.0 license … All other content on
  this site … is licensed under the Creative Commons Attribution 2.5
  license." Text extracted from OpenJDK (`java.*`, `javax.*`) is GPLv2 with
  the Classpath Exception. The page footer reads: "Content and code samples
  on this page are subject to the licenses described in the Content
  License."

### 2.3 Licensing, and the gate it produced

Every Apple DocC JSON carries `legalNotices.copyright: "Copyright © 2026
Apple Inc. All rights reserved."` and points to
`https://www.apple.com/legal/internet-services/terms/site.html`. We could not
fetch that page from here (DNS failure), so the following comes from an
archived copy dated 2020-06-16. That copy says no content "may be copied,
reproduced, republished, … or distributed in any way (including
'mirroring')" except as expressly provided, and forbids "'deep-link',
'page-scrape', 'robot', 'spider' or other automatic device" access. We have
**not** verified whether the current wording carries a personal-use
carve-out.

Hence:

- Apple sources are `requires_ack = true`. The first sync **refuses** until
  the operator passes `--accept-terms`, and the acceptance is recorded in the
  mirror's manifest. That decision belongs to the operator. beast-docs makes
  it explicit and does not make it silently. The gate guards **every path
  that writes a page into the mirror**: `live --save` refuses the same way
  (before any request) and takes the same `--accept-terms`. Reading a page
  live without saving it needs no acceptance, and the model-facing
  `platform_docs` tool never saves.
- Nothing mirrored is committed. The test fixtures are **synthetic**: our
  own text in the DocC / DevSite shapes.
- `pack` exists so you can carry **your own** mirror to **your own** offline
  machine. Do not hand an Apple mirror to anyone else. The source's licence
  line is printed by `status`, `read` and `live`. `pack` prints a WARNING
  naming every included `requires_ack` source with its licence line, and
  records `restricted: true` for it in `BUNDLE.json` (`source_meta`), so
  `unpack` on the other box says so too.
- Android's Apache-2.0 / CC-BY-2.5 terms allow redistribution with
  attribution, and the licence line carries that attribution.

### 2.4 Existing documentation MCP servers (none works offline for Apple/Android)

| server | how it fetches | offline |
|---|---|---|
| **Context7** (`github.com/upstash/context7`, ~64.9k★, MIT shim, pushed 2026-11-14) | hosted endpoint `mcp.context7.com`. The README says the "API backend, parsing engine, and crawling engine — are private" | **no** |
| **sosumi.ai** (`github.com/NSHipster/sosumi.ai`, 492★, MIT, 2026-11-13) | Apple DocC JSON (`tutorials/data/documentation/<path>.json`, `tutorials/data/index/<framework>`) → markdown. Hosted on Cloudflare; self-hostable. "No permanent archives are maintained" | **no** |
| **kimsungwhee/apple-docs-mcp** (1,388★, MIT, 2026-03-17) | DocC JSON, `technologies.json`, 30-min memory cache | **no** |
| **MightyDillah/apple-doc-mcp** (628★, MIT, 2026-05-13) | DocC JSON via `tutorials/data`, memory cache | **no** |
| **Google Developer Knowledge MCP** (`developers.google.com/knowledge/mcp`) | remote service; needs an API key or OAuth and a Cloud project; covers Android | **no** |
| **DevDocs** (`github.com/freeCodeCamp/devdocs`, MPL-2.0) | offline docsets. Has Kotlin; **no Swift, Apple, Android or Jetpack docsets** | yes, but not for this |
| **Zeal / Dash** | offline docsets. Zeal has "Android (Kotlin)" 16/17 and Swift only up to 4.2; Dash (paid) lists iOS/macOS/Swift | yes, but stale or paid |

The established technique is the DocC JSON → markdown conversion that
sosumi and the apple-docs MCPs use, and beast-docs uses it too. What none of
these servers provides is the property OpenBeast needs: a durable, local,
provenance-stamped mirror that answers with no network and can be carried
to an air-gapped box. Wrapping any of them would also put a cloud dependency
on the offline path, so beast-docs is built in-repo, stdlib only.

### 2.5 The 2026-11-29 scan: rot in the first sources, and the stack's own tools

Two weeks after the first sources were written, every non-Apple source was
probed live (`sync --max-pages 3` into a scratch store, one page read back),
and the repository was surveyed for what else a model here writes against.

**What had rotted, and what was done.**

| source | what the probe found | fix |
|---|---|---|
| `android-compose` | works: `llms.txt` now lists 628 pages, 388 in scope | none |
| `android-compose-ref` | **mirrored nothing.** Its root, `…/androidx/compose/packages`, has no `.md.txt` (404), and a links crawl has nowhere else to start | discovery through `/reference/llms.txt` (9.3 MB, 47,989 pages, 2,375 in scope); a root that exists |
| `android-kotlin`, `android-build` | synced, but **every page was titled "(untitled)"**: the `.md.txt` files carry no H1, and a links crawl has no index to take a title from. Some links were `http://`, so a page could be mirrored twice | discovery through `/kotlin/llms.txt` (38 pages) and `/build/llms.txt` (87); one key per page (§3.3) |
| `kotlin` | **one page, then nothing.** kotlinlang.org builds its navigation in the browser, and its HTML renders code samples without `<pre>` | the site's own markdown: `/llms.txt` lists 505 pages at `/docs/_llms/<page>.txt` |
| `gradle` | works (robots.txt has 2,660 rules; `/current/userguide/` is allowed). Licence read from the manual: CC BY-NC-SA 4.0 | licence line corrected |
| `blender-python` | **HTTP 403 on every path**, although robots.txt allows `*` (`Content-Signal: search=yes, ai-train=no, use=reference`). The publisher's server refuses this client | none: beast-docs does not work around a refusal. The entry stays, marked not mirrorable; a sync of it now exits 1 |
| `klipper` | works, but followed the language switcher into six translations (`/zh/` was the third page fetched); titles ended in `¶` | `deny_prefixes` for the translations; `a.headerlink` stripped |
| `octoprint` | works; titles ended in `¶` | `a.headerlink` stripped |
| `tailscale` | works: 716 pages in the sitemap | none |
| Apple (5 sources) | **not probed**: they need the operator's `--accept-terms` | none |

Two of those were bugs in the code, not in the data, and a third was found
on the way:

- **`llms.txt` entries with no description lost every second page.** The
  entry pattern used `\s`, which matches a newline, so `- [A](a.md)` took
  the next line as its description. Android writes descriptions; Kotlin,
  Hugging Face and MCP do not (Kotlin: 253 of 505 entries seen).
- **A sync that mirrored nothing exited 0.** The 404 and the 403 above
  both ended as "0 pages mirrored" and success. It is exit code 1 now.
- **Hints were kept for the whole index.** With the Android reference
  index that is 48,000 titles in a manifest that every reader parses; only
  in-scope pages keep one now.

**Candidates, and the verdict on each.** A source earns its place when the
repository drives the program or asks a model to write against it, the
publisher's robots.txt and terms allow a polite mirror, and one of the three
adapters can read what the site serves.

| candidate | verdict | why |
|---|---|---|
| OpenCode (`opencode.ai/docs`) | **added** `opencode` | the front end; went to v2 since the models' training. Serves `<page>.md`; MIT |
| llama.cpp | **added** `llama-cpp` | the rig's engine. No docs site: the repository's markdown (the server README is the flag and endpoint reference), read from GitHub's raw host with ETags; MIT |
| vLLM (`docs.vllm.ai`) | **added** `vllm` | an engine on the Sparks. HTML with a sitemap; the 2,458-page generated API reference is left out; Apache 2.0 |
| ComfyUI (`docs.comfy.org`) | **added** `comfyui` | beast-diffusion's engine; `agents/video/workflow.py` wires its built-in nodes. Serves `<page>.md`; GPLv3 |
| FastAPI | **added** `fastapi` | the tool, artifact and video servers are written in it. HTML with a sitemap, English sections only; MIT |
| Open WebUI (`docs.openwebui.com`) | **added** `open-webui` | a front end. HTML with a sitemap. The docs repository states no licence: private reference only |
| Model Context Protocol | **added** `mcp` | the tool server speaks it. Serves `<page>.md`; superseded revisions and the draft are left out; Apache 2.0 / MIT |
| Docker (`docs.docker.com`) | **added** `docker` (a subset) | Open WebUI, SearXNG and the engines run in containers. Compose, the Compose-file, Dockerfile and CLI references, the Engine manual: 740 of 2,353 pages; Apache 2.0 |
| NVIDIA DGX Spark user guide | **added** `dgx-spark`, **behind `--accept-terms`** | `SPARK_HYDRA.md` is written against it. The site terms allow one personal copy and forbid robots, while robots.txt signals `ai-input=yes`: the operator decides (§2.3) |
| Hugging Face Hub (`/docs/hub`) | **added** `hf-hub` | what `weights-download.sh` and `beast-recipe.sh` talk to. Serves `<page>.md`; Apache 2.0 |
| SearXNG (`docs.searxng.org`) | **added** `searxng` | the service behind `web_search`; its `settings.yml` reference. HTML; AGPLv3 |
| `huggingface_hub` Python library docs | rejected | not used here (the downloader calls the Hub's HTTP API); its index pins a version in every URL, so each release would leave a stale copy behind |
| Cloudflare Tunnel | rejected | not used: the only Cloudflare in the repository is a CDN host in a CSP and the website's cache |
| Next.js | rejected | the website lives in another repository |
| Zig language reference and std docs | rejected | beast-lang's ground truth is the installed toolchain's own `lib/std` (§1); a second, unverified copy would compete with it |
| Python docs | rejected | the same: `language_reference` answers from the installed interpreter |

The Apple entries were left exactly as they were.

---

## 3. Design

### 3.1 Sources are data — `agents/docs/sources.toml`

Each `[[source]]` entry sets:

- `name`, `title`
- `adapter`: `apple-docc-json`, `html` or `markdown`
- `hosts`: the only hosts the source may ever touch, redirects included
- `roots`, `allow_prefixes`, `deny_prefixes`
- `discovery`: `links`, `llms-txt` or `sitemap`, plus an `index_url`
- `content_selectors` and `strip_selectors` (HTML only)
- `max_pages`, `max_depth`, `delay`, `refresh_days`
- `license`, `robots_note`, `requires_ack`

The file ships with 26 sources. `docs.sh sources` prints them, and
`docs.sh sources --json` gives the same list as data (name, title, adapter,
roots, hosts, discovery, index URL, `requires_ack`, page budget, refresh
window, licence). "Pages" is what the site's own index listed in scope on
2026-11-29, or the page budget where there is no index; "terms" marks the
sources whose first sync needs `--accept-terms` (§2.3).

| source | what | adapter · discovery | starts at | pages | refresh | terms |
|---|---|---|---|---|---|---|
| `swiftui` | Apple SwiftUI | apple-docc-json · links | `developer.apple.com/documentation/swiftui` | budget 3,000 | 30 d | **yes** |
| `uikit` | Apple UIKit | apple-docc-json · links | `developer.apple.com/documentation/uikit` | budget 3,000 | 30 d | **yes** |
| `swift` | Swift standard library | apple-docc-json · links | `developer.apple.com/documentation/swift` | budget 3,000 | 30 d | **yes** |
| `xcode` | Apple Xcode | apple-docc-json · links | `developer.apple.com/documentation/xcode` | budget 2,000 | 30 d | **yes** |
| `app-review` | App Store Review Guidelines | html · links | `developer.apple.com/app-store/review/guidelines/` | 1 | 14 d | **yes** |
| `android-compose` | Jetpack Compose guides | markdown · llms-txt | `developer.android.com/develop/ui/compose/documentation` | 388 | 30 d | no |
| `android-compose-ref` | Compose API reference (Kotlin) | markdown · llms-txt | `developer.android.com/reference/kotlin/androidx/compose/runtime/package-summary` | 2,375 | 30 d | no |
| `android-kotlin` | Android's Kotlin guides | markdown · llms-txt | `developer.android.com/kotlin` | 38 | 30 d | no |
| `android-build` | Gradle / Android Gradle Plugin guides | markdown · llms-txt | `developer.android.com/build` | 87 | 30 d | no |
| `kotlin` | Kotlin language docs | markdown · llms-txt | `kotlinlang.org/docs/_llms/basic-syntax` | 505 | 30 d | no |
| `gradle` | Gradle user manual | html · links | `docs.gradle.org/current/userguide/userguide.html` | budget 600 | 30 d | no |
| `blender-python` | Blender Python API | html · links | `docs.blender.org/api/current/index.html` | **not mirrorable today** (HTTP 403, §2.5) | 60 d | no |
| `klipper` | Klipper firmware docs | html · links | `www.klipper3d.org/Overview.html` | budget 200 | 60 d | no |
| `octoprint` | OctoPrint docs | html · links | `docs.octoprint.org/en/main/` | budget 400 | 60 d | no |
| `tailscale` | Tailscale documentation | markdown · sitemap | `tailscale.com/docs` | 716 | 30 d | no |
| `opencode` | OpenCode documentation | markdown · sitemap | `opencode.ai/docs` | 72 | 14 d | no |
| `llama-cpp` | llama.cpp: server, build, tools | markdown · links | `raw.githubusercontent.com/ggml-org/llama.cpp/master/tools/server/README` (and 8 more roots) | budget 150 | 14 d | no |
| `vllm` | vLLM documentation | html · sitemap | `docs.vllm.ai/en/latest/` | 345 | 14 d | no |
| `comfyui` | ComfyUI documentation | markdown · sitemap | `docs.comfy.org/development/comfyui-server/comms_routes` | 2,077 | 30 d | no |
| `fastapi` | FastAPI documentation | html · sitemap | `fastapi.tiangolo.com/tutorial/` | 138 | 30 d | no |
| `open-webui` | Open WebUI documentation | html · sitemap | `docs.openwebui.com/getting-started/` | 369 | 14 d | no |
| `mcp` | Model Context Protocol: specification and docs | markdown · llms-txt | `modelcontextprotocol.io/specification/2026-07-28/index` | 117 | 30 d | no |
| `docker` | Docker: Compose, CLI, Dockerfile, Engine | markdown · sitemap | `docs.docker.com/compose` | 740 | 30 d | no |
| `dgx-spark` | NVIDIA DGX Spark user guide | html · links | `docs.nvidia.com/dgx/dgx-spark/index.html` | budget 150 (about 35 chapters) | 30 d | **yes** |
| `hf-hub` | Hugging Face Hub documentation | markdown · llms-txt | `huggingface.co/docs/hub/index` | 283 | 30 d | no |
| `searxng` | SearXNG documentation | html · links | `docs.searxng.org/` | budget 500 | 60 d | no |

- `tailscale` (added 2026-11-17) backs the offline Tailscale reference
  ([TAILSCALE_OFFLINE.md](TAILSCALE_OFFLINE.md), the `tailscale` skill).
- The last eleven (added 2026-11-29) are the stack OpenBeast runs on. A
  full sync of all eleven is about 4,500 requests: 75 minutes at one
  request a second, and an estimated 40–80 MB on disk (extrapolated from
  the 3-page probes, not measured; a full mirror was not built).
- `llama-cpp` mirrors the repository's `master` branch, which is ahead of
  the build a rig has pinned. Check a flag against `llama-server --help`
  before relying on it.
- `kotlin` is keyed by the `/docs/_llms/<page>` address the markdown is
  served from; the page a person opens is `kotlinlang.org/docs/<page>.html`.
- `mcp` leaves out the superseded revisions and the draft by name. A new
  revision is discovered without an edit, but the revision it supersedes
  is not denied by itself, so both would be mirrored and searched side by
  side. **On each MCP spec release, move `roots` to the new revision and
  add one deny line** for the old one (its `/specification/` and `/docs/`
  trees). `tests/test_beast_docs.py` checks that the root is newer than
  every denied revision.
- `swift` admits its root page exactly (`/documentation/swift$`: a prefix
  ending in `$` matches that path only) and everything under
  `/documentation/swift/`. A bare `/documentation/swift` prefix also
  admitted every framework whose slug starts with `swift` (`swiftui`,
  `swiftdata`, any future one).

Every non-Apple source was probed live on 2026-11-29, and the result is in
its `robots_note`. `gradle`, `klipper`, `octoprint` and `searxng` have no
index to count pages from: give them `--max-pages 3` and read one page
before a big crawl.

Adding a developer site is an entry in this file, not a code change. The
parser is `tomllib` when present. On Python < 3.11 (a Mac's
`/usr/bin/python3` is 3.9) it is a small parser for exactly this subset,
which refuses anything else. A test checks that both parsers give identical
results on the shipped file.

### 3.2 Adapters (pure functions, golden-tested)

- **`docc.py`** turns DocC JSON into markdown with these parts: title, role
  and module line, abstract, **Availability** (per-platform `introducedAt+`,
  `(beta)`), **DEPRECATED** (grouped by message, plus the deprecation
  summary; a message is kept whole, so one ending in a selector such as
  `(for:destination:)` keeps its closing paren), Declaration (rebuilt from tokens), Parameters, the discussion
  (headings, paragraphs, code listings with language, asides as `> **Note:**`,
  lists, term lists, tables, tab navigators, image alt text), Mentioned in,
  and Topics / Relationships / See Also, each with the target's abstract and
  URL. `links()` returns the topic graph, hierarchy first.
- **`htmlmd.py`** does three jobs:
  - The HTML adapter is a forgiving stdlib `html.parser` tree with a tiny
    selector language. It keeps the main content only and drops chrome:
    scripts, nav, buttons, `aria-hidden`, `hidden`, and `strip_selectors`.
    A custom element that wraps blocks (DevSite's `<devsite-code>` around
    `<pre>`) is treated as a block, so code is not flattened. The page is
    parsed once for both the markdown and the link pass, "has a block
    below it" is computed bottom-up in one pass, the tree walk is
    iterative, and nesting past 120 levels is flattened, so a malformed page
    nesting thousands of elements renders in linear time instead of hitting
    Python's recursion limit. Omitted end tags close the way HTML says they
    do (`<li>one<li>two` is two items; likewise `dt`/`dd`, `td`/`th`/`tr`,
    and `p` before a block). The page title is the content root's own
    `<h1>`, then the document's first `<h1>`, then `og:title`, then
    `<title>`: an `<h1>` in a site header does not title every page.
  - **List items, both converters.** Every line of an item after the
    bullet is indented by the bullet's width, each line of a multi-line
    code block included, so a fence stays inside its item and code keeps
    its relative indentation (Python from `blender-python` is
    indentation-sensitive). Blank lines inside a code fence are kept.
  - The markdown adapter takes the site's own `.md.txt`. It reduces links to
    their text (it handles nested parentheses and link text that wraps
    across lines), drops `<br />` and the index pointer, and uses the page's
    own H1, falling back to the `llms.txt` title and then to a title made
    from the URL's last segment (`/build/first-app` → "First app"), so a
    page is never "(untitled)". The index pointer is Android's one line or
    the three-line note Mintlify sites (ComfyUI, MCP) put *before* the H1.
    `markdown_suffix` is whatever the site appends: `.md.txt` (Android),
    `.md` (Tailscale, OpenCode, Docker, ComfyUI, MCP, Hugging Face, GitHub's
    raw host), `.txt` (Kotlin).
  - Parsers for `llms.txt` and sitemaps. An `llms.txt` entry is one line,
    with or without a `: description`.
  - A meta description that is leaked markup (it starts with `<`) is not
    printed under the title.

### 3.3 Sync — incremental, resumable, polite

`docs.sh sync <source> [--max-pages N] [--root URL] [--accept-terms] [--force]`
does a BFS over the source's scope.

- **Fresh pages are skipped.** A page checked within `refresh_days` is not
  requested again, but its stored links still feed the frontier. Repeated
  small syncs therefore walk deeper instead of re-checking the same first N
  pages.
- **Stale pages get a conditional GET** with `If-None-Match` and
  `If-Modified-Since`. A **304, or a 200 whose rendered markdown hashes the
  same, rewrites nothing**: only `checked_at` moves, and `fetched_at` keeps
  meaning "when these bytes arrived".
- **Resumable.** The frontier is saved every 10 pages and on exit (^C, a
  dead network, the page budget), and the next sync resumes it. `--root`
  jumps the queue without discarding the saved frontier. Nothing unfinished
  is dropped on the way out:
  - the page **in flight** when ^C lands goes back to the head of the queue;
  - a **transient** failure (transport error, HTTP 5xx or 429) is counted
    under `retry` and kept for the next sync; a permanent one (404, a page
    that will not render) is counted under `errors` and dropped;
  - an **unreachable robots.txt** (5xx, 429, transport) or **5 transient
    failures in a row** is an outage, not a verdict: the sync **stops**
    with exit code 6 and the whole queue intact, instead of draining it as
    "refused" and calling the mirror complete;
  - `complete` means the queue is empty, transient failures included.
- **A sync that mirrors nothing is not a success.** When the mirror holds no
  page at the end and at least one request failed (a root that moved, a
  host that answers 403), `docs.sh sync` says so and exits 1. One failing
  page in a mirror that has pages is still just an error line.
- **One page, one key** (`sync.page_url`). Besides the normalizer below:
  `http://` becomes `https://` when every root of the source is https, and
  for the markdown adapter the suffix and a trailing slash are dropped,
  because the request is `page.rstrip("/") + suffix` either way. `/docs/x`,
  `/docs/x/`, `/docs/x.md` and `http://…/docs/x` are one page, fetched
  once. `read` accepts any of those spellings.
- **Links to files are not pages** (`sync.page_links`). A link whose path
  ends in an image, archive, PDF or source-file extension is not queued: a
  manual links its own PDF, a README links `chat.mjs`.
- **An index may be large.** The `llms.txt` or sitemap is read with a 64 MB
  cap (a page: 16 MB), and only in-scope pages keep a title hint in the
  manifest.
- **A deque, not a list.** The queue is a `collections.deque` with a
  `queued` set beside `seen`, so a URL linked from a hundred pages is queued
  once and a fresh re-walk of a large mirror is linear.
- **Polite.**
  - One request at a time, `delay` seconds apart per host (default 1.0 s).
    A robots `Crawl-delay` wins when larger.
  - Our own User-Agent: `openbeast-docs/1.0 (…)`.
  - robots.txt follows RFC 9309: longest match wins and Allow wins ties,
    Google's `*` and `$` wildcards are supported, and a group naming our
    token beats `*`. A 4xx robots.txt (except 429) means no rules; **a 5xx,
    a 429 or an unreachable robots.txt means the whole host is refused** —
    and the sync stops with its queue kept (above).
- **Scoped.**
  - A URL outside the source's `hosts` is never contacted, and that covers
    redirects. A redirect that stays on the hosts is held to the first
    request's rules: the source's allow / deny prefixes and robots.txt, for
    the hop and for the page it stands for. A DocC hop (a JSON URL under
    `/tutorials/data/`, which no allow prefix names) is mapped back to its
    `/documentation/` page before scope is judged (`sync.redirect_page`). A discovery index (an `llms.txt` or a sitemap) is no page: its hops are held to the hosts and robots.txt only, so a `/sitemap.xml` that redirects to `/en/latest/sitemap.xml` still seeds the crawl. A `hosts` entry is a host **and port**: a bare
    `developer.apple.com` admits only the scheme's default port (443/80), so
    a link to `https://developer.apple.com:22/…` is out of scope. Name the
    port to allow another one (`docs.corp:8443`). URLs with userinfo
    (`https://developer.apple.com@evil/`) are refused.
  - **One spelling is checked and requested.** Every URL is normalized
    (`agents/docs/urls.py`) before the scope, deny-prefix and robots
    decisions: unreserved percent-escapes are decoded (`%2e` → `.`) and dot
    segments removed (RFC 3986 §5.2.4), and the fetcher sends that
    normalized URL. `/docs/../secret` and `/docs/%2e%2e/secret` are judged
    as `/secret`, which is what a server would serve for them. A URL with an
    encoded slash or backslash has no unambiguous spelling and is refused.
  - Requests go through `agents/tools.py`'s `_Pinned*Handler`s and
    `_fetch_url_blocked`: resolve, vet every address, dial the vetted IP,
    re-vet each redirect hop. These are imported, not copied.
  - There is a whole-request deadline (60 s) and a 16 MB body cap. The
    deadline is checked between body chunks as well, so it holds in the
    `OPENBEAST_DOCS_ALLOW_PRIVATE` mode too, where no socket is registered
    for the watchdog to shut down.
  - `OPENBEAST_DOCS_ALLOW_PRIVATE=1` drops only the address vet. It exists
    for an intranet docs server, and for the tests.
- **Offline-aware.** Under `OFFLINE=true`, parsed the way `conf.sh` and
  `lang-library.sh` parse it (an empty `OPENBEAST_OFFLINE=` counts as unset
  and falls through to `openbeast.conf`, as `${OPENBEAST_OFFLINE:-…}` does),
  or in island mode
  ([`BEAST_ISLAND.md`](BEAST_ISLAND.md)), sync refuses at once with exit
  code 3 and points to pack/unpack.

**Links with a space, a control character or non-ASCII text.** A sitemap
or page can list one raw (ComfyUI's `/built-in-nodes/Epsilon Scaling.md`).
`normalize_url` percent-encodes those, keeping an escape that is already
there, so the spelling that is checked against the source's hosts and
robots.txt is the one requested. Before that fix (2026-12-04, found syncing
`comfyui` on spark-1) such a link raised `http.client.InvalidURL`, which the
fetcher did not catch, and the sync ended at 382 of about 2,170 pages. The
fetcher now also turns any `http.client.HTTPException` into a failure of that
one page. A sync that died this way loses nothing: run it again and it goes
on from the queue.

### 3.4 The store

```
~/.openbeast/docs/                 OPENBEAST_DOCS_DIR
  index.sqlite                     search index over every source (derived; `docs.sh reindex`)
  <source>/manifest.json           URL -> {doc_id, file, fetched_at, checked_at, etag,
                                   last_modified, sha256, title, links, kind, deprecated},
                                   frontier, robots notes, last_sync, terms_accepted_at
  <source>/pages/<slug>-<h8>.md    front-matter header (title, url, fetched_from, fetched_at,
                                   etag, last_modified, licence, sha256) + markdown
```

A page enters the manifest only after its bytes are on disk and hashed,
which is beast-lang's manifest rule.

### 3.5 Search

**SQLite FTS5** is present in the stdlib `sqlite3` on both this Mac (3.39.3)
and the rig. It is probed at runtime rather than assumed, and
`OPENBEAST_DOCS_NO_FTS=1` forces the fallback. Ranking works in three steps:

- An **exact title match** comes first: asking for `NavigationStack` means
  that page, not the guide that says the word forty times. Title and query
  are compacted the same way (every non-word character dropped,
  lower-cased), so method symbols match too:
  `navigationDestination(for:destination:)` finds its own page.
- Then **bm25**, weighted title 12 > camelCase-split title 6 > headings 3 >
  body 1. All terms are tried first, then any term.
- A camelCase query matches both the joined token and its parts.

Without FTS5, a plain table is scored in Python. A parametrized test checks
that both backends put the same document first.

**The index is derived, and it behaves like it:**

- Beside the `docs` table sits an ordinary `ids` table (doc id → rowid,
  source, compact title, B-tree indexed). FTS5 cannot index an `UNINDEXED`
  column or an expression, so "replace this page" and "the page titled
  exactly X" used to scan every row; now both are lookups, and `reindex` /
  `unpack` are linear (they were quadratic: minutes at 11k pages).
- **A search writes nothing.** It opens `index.sqlite` read-only, so a
  mirror on a read-only mount, or owned by another user, searches fine.
- **Switching search mode rebuilds, never empties.** An index built by the
  other mode (FTS5 vs the scan: `OPENBEAST_DOCS_NO_FTS`, or a python whose
  sqlite lacks FTS5) or by an older schema is refilled from the pages on
  disk the first time it is opened, by a search or a sync. When the store
  is not writable, the search says so and names `docs.sh reindex`; reading
  by doc id keeps working.
- **Readers parse a manifest once.** A big source's manifest is tens of MB
  (every page keeps its outgoing links for sync). Search, read and live's
  fallback share a small process-wide cache of parsed manifests keyed on
  the file's inode, mtime and size, so a search with eight hits parses it
  once rather than eight times, and a save (which replaces the file) is
  seen at once. A doc id names its source, so `read swiftui:/…` consults
  only that manifest, through a doc-id map instead of a page scan. `status`
  (and the `platform_docs` tool's status) reads through the same cache.
- **A wrong `--source` is named.** A source that is not configured, or is
  configured but not mirrored here, is listed in the reply ("Not searched —
  swfitui: no such source …"), instead of a generic "no match".

Every hit prints title, doc id, URL, `fetched <date>, <n>d ago`, a
`[DEPRECATED]` flag when the page carries one, and **STALE** past the
source's refresh window.

### 3.6 Live mode and the offline fallback

`docs.sh live <url | Symbol> [--source S] [--save [--accept-terms]]` fetches one page now,
through the source's adapter.

- **Resolving the argument.** `--source` takes one name or a
  comma-separated list, as `search` does. A URL must fall inside a
  configured source (inside one of the named ones, when `--source` is
  given). For a bare symbol, an exact title in the mirror is tried first
  (method symbols such as `init(_:)` included); failing that, the URL is
  guessed for each DocC source in scope:
  `View.navigationTitle(_:)` → `…/view/navigationtitle(_:)`. The guesses
  are tried in order and only a **404** moves on to the next, so `UIView`
  with no `--source` lands on `…/uikit/uiview` after `…/swiftui/uiview`
  misses; an outage stops at the first. When every guess 404s, the answer
  lists the URLs it tried.
- **Offline, or when the fetch fails**, it **does not dial**. It serves the
  mirror copy, and the first line says so:
  `LIVE FETCH UNAVAILABLE (offline: ISLAND MODE (no internet route since …)).
  Serving the MIRROR copy instead — check its date below.`
- If the page is not in the mirror either, live mode says that and returns
  the best mirror search hits for the reference.
- **robots.txt once an hour, not once a call.** Live calls in one process
  (the long-lived MCP server) share robots answers per origin for an hour
  (RFC 9309 allows 24 h), so a live lookup is one request to the publisher,
  not two. An *unreachable* robots.txt is never cached: the next call asks
  again. Each `docs.sh live` is its own process and always asks.
- `--save` writes the live result into the mirror. On a `requires_ack`
  source it needs the terms accepted already, or `--accept-terms` on this
  call, exactly as `sync` does (§2.3).
- **One writer per source.** `sync`, `live --save` and `unpack` take the
  source's lock (an `flock` on `<store>/<source>/.lock`, never packed) and
  fail fast instead of waiting: a second `sync` exits 4 with "in
  progress", and a `live --save` during a sync prints the live page with
  "NOT saved (… in progress …)". Without it the last manifest save won and
  the other writer's pages dropped out of the manifest.
- **Exit code 7.** `docs.sh live` exits 7 when what it printed is the
  MIRROR copy or a miss (the first line starts `LIVE FETCH UNAVAILABLE`),
  so a script can tell it from a live page (0).

### 3.7 Carrying a mirror to an offline box

- **`pack <out.tar.gz> [--source S]`** writes a tar.gz of the chosen sources
  plus `BUNDLE.json`, which lists every file's sha256, and writes
  `<out>.sha256` beside the tarball.
- **`unpack <tarball> [--sha256 H]`** works in this order:
  1. Requires an expected hash, from the sidecar or `--sha256`. Reads the
     tarball **once**, into a private staging copy, hashing as it goes, and
     checks that copy. Everything after works on the copy, so a tarball
     rewritten or swapped after the check (a shared or removable volume, a
     copy still in progress) is never the one installed.
  2. Refuses absolute paths, `..`, links and devices, more than 500,000
     members, and a total declared size past the cap
     (`OPENBEAST_DOCS_UNPACK_MAX_BYTES`, default 8 GiB) or past the free
     space under the store minus 256 MiB — all **before a byte is
     written**, so a decompression bomb with a matching hash cannot fill
     the disk.
  3. Extracts to a staging directory.
  4. Requires the member set to equal `BUNDLE.json` exactly, and re-hashes
     every file against it.
  5. Only then swaps each source in, and reindexes. If an earlier unpack
     died between moving a source aside (`<name>.old-unpack`) and swapping
     the new one in, that copy is put back first when `<name>` is missing:
     it is the only copy, so it is restored, never deleted. Readers skip a
     directory that is not a valid source name, so a leftover breaks no
     search or status in the meantime.

The rule is the one `scripts/bundle.sh` follows: nothing is trusted because
it arrived. A tampered page inside a re-hashed tarball is caught by the
per-file hashes. The tarball hash is integrity, not authenticity. If you
need authenticity, sign `<out>.sha256` the way `bundle.sh sign` does.

---

## 4. Freshness contract

- Every answer (`search`, `read`, `live`, the tool) carries the **source URL
  and `fetched_at`**. When a later sync re-confirmed the page, it also
  carries "confirmed unchanged `<date>`".
- `status` and every hit flag **STALE** once `checked_at` is older than the
  source's `refresh_days`, which is 14–60 days by source.
- `scripts/doctor.sh` has a **beast-docs mirror** section: one row per
  mirrored source, a WARN for each STALE one with the `docs.sh sync <source>`
  to run while online (or `pack` / `unpack` from an online box). It reads
  `docs.sh status --doctor` (`kind|message|fix` lines, local files only); a
  machine with no store, or no source mirrored, gets no section.
- `sync` is incremental through ETag and Last-Modified where the publisher
  sends them (Apple), and through the content hash where it does not
  (Android `.md.txt`).
- The skill tells the model to say "the mirror is from `<date>`" when it is
  STALE or more than ~90 days old.

---

## 5. How the model reaches it — and why both ways

**(a) The `platform-docs` skill, plus `scripts/docs.sh` through bash.** This
is the right shape for **client-mode OpenCode**. There, bash runs on the
laptop, the slim checkout ships `agents/`, `scripts/` and `skills/`, and the
mirror is the laptop's own. `docs.sh` picks a usable python itself:
`OPENBEAST_PYTHON`, then the client venv, then python3.13 down to 3.10, then
python3. The code runs on 3.9 too. The skill is `prompt_index: false`
because the always-on menu in `system-prompt-tools.md` is paid for on every
local-model WebUI turn. It is reachable with `skill("platform-docs")`, and
`skill()` lists it.

**(b) The `platform_docs` MCP tool — yes, worth it too, for three reasons:**

1. **Open WebUI has no CLI discovery.** A WebUI chat model cannot be relied
   on to find `scripts/docs.sh` on the rig. A typed tool with a docstring
   that says "call it before writing SwiftUI" is the only reliable way in.
2. **The answer is identical either way.** The tool is a thin wrapper over
   the same no-raise facade the CLI uses: provenance, freshness and clipping
   are implemented once.
3. **It costs nothing where cost matters.** It is on the MCP/WebUI surface
   only, admin profile only, and **not in the runner's 10-tool registry**.
   That registry's selection accuracy at 27B is what the repo protects, and
   `agents/tools.py` is era-hashed. A test pins its absence by reading
   `agents/tools.py` and `agents/runner.py`. The surface goes from 18 tools
   to 19, and the count tests and docs moved with it.

The honest caveat comes from beast-lang §2.1: local models seldom call
optional tools, and skills fire close to 0% on them. Pull is what we can
build without touching the era-locked prompt. A **push** path would be the
measurable next step: inject the doc card for the API a Swift/Kotlin task
names, the way the zig pack is injected (§8). It needs an eval with Swift
or Kotlin headroom before it can be shown to help.

---

## 6. Tests

`tests/test_beast_docs.py` and `tests/test_platform_docs_tool.py` are
hermetic. A stub HTTP server on 127.0.0.1 serves synthetic fixtures
from `tests/fixtures/beast_docs/`. They pin:

- **Adapters**: golden markdown for a DocC symbol, a deprecated DocC symbol,
  a DevSite-shaped HTML page and a `.md.txt` page, plus URL mapping,
  `llms.txt` parsing and sitemap parsing. DocC JSON of the wrong shape
  (`[]`, `null`, a string heading level, lists of strings where dicts
  belong) renders or refuses cleanly; 5,000-deep HTML nesting renders in
  well under the time limit; an unrenderable page during sync is one
  error, not an aborted crawl. A multi-line code block inside an HTML
  `<li>` and inside a DocC list item keeps its indentation and blank lines;
  omitted `</li>`, `</td>`, `</tr>`, `</dd>` and `</p>` close implicitly.
- **Incremental sync**:
  - an unchanged ETag is a **304 with no rewrite**: the page files'
    mtimes are unchanged and `fetched_at` is preserved;
  - a body with no validators and unchanged content is not rewritten;
  - a changed body updates the page and the index;
  - fresh pages are not re-requested;
  - an interrupted sync **resumes**.
- **Politeness and scope**:
  - robots refusal by page URL, with the page never requested;
  - a robots 5xx refuses the whole host and stops the sync with its queue
    kept; a robots 404 means allowed;
  - the robots parser handles wildcards, longest match and agent groups;
  - a redirect off the source's hosts is refused, and a same-host redirect
    out of the source's scope or into a robots-disallowed page is refused
    without being requested;
  - the 60 s deadline stops a dripping body in the private-address mode;
  - a second writer of a source fails fast, and the lock file is not packed;
  - a private address is refused without the opt-in;
  - the `--accept-terms` gate holds, for `sync` and for `live --save`.
- **Search**: exact title first, camelCase handling, the source filter,
  deprecation flags, and FTS5 agreeing with the scan (and each run checked
  to really use its backend). A mode flip, in either direction and by a
  sync, rebuilds the index; an old-schema index is rebuilt on first search;
  a read-only store searches without writing; method symbols match their
  exact title; replacing a page and the exact-title step cost the same
  SQLite work at 3,000 rows as at 300; a search parses each manifest at
  most once, a repeat parses none, and a save is seen by the next reader.
- **Status**: STALE flags.
- **Live, offline and island**: live goes through the adapter, including a
  guessed symbol URL and `--save`; three live calls fetch robots.txt once,
  and a robots outage is not remembered. A comma-separated `--source`, an
  unknown one, a URL outside the named source, a UIKit symbol guessed past
  SwiftUI, every guess 404ing, and an outage that does not walk the
  guesses. Under `OFFLINE=true`, and under a
  monkeypatched island state, sync refuses and live serves the mirror
  **with zero requests made**. A live miss with no mirror copy says so.
- **Bundles**: the pack → unpack round trip on an "offline" store, and
  refusals for a wrong hash, a tampered member inside a re-hashed tarball,
  and a `../` member. A refusal installs nothing. A tarball swapped for
  another self-consistent bundle right after the hash check is not what
  gets installed; a bundle expanding past the cap, or with too many
  members, is refused with nothing written.
- **CLI**: `docs.sh` end to end, including exit codes 0/1/2/3. Exit code 6
  is a sync stopped by an outage; its queue is saved. `search --json` with
  no usable index exits 2; `live` serving the mirror copy exits 7; `pack`
  warns about restricted sources and records them in `BUNDLE.json`.
- **Outages**: a robots.txt 5xx on a first sync and after a partial sync
  keeps the queue byte for byte and `sync_complete` false; a page 5xx is
  retried by the next sync while a 404 is dropped; ^C keeps the page in
  flight; repeated transport failures stop the sync with the queue intact;
  a fresh re-walk of a 3,000-page, 100-links-per-page mirror is linear.
- **Sites shaped like the 2026-11-29 sources**: an `llms.txt` whose entries
  have no description keeps every entry; one page has one key across
  `http`/`https`, a trailing slash and the markdown suffix; links to
  images, PDFs and source files are not queued; a sitemap-discovered
  markdown site with mixed link spellings is mirrored with one request per
  page and read back by any spelling; a page with no heading is titled from
  its URL; the Mintlify index note before an H1 is dropped; a sync that
  mirrors nothing exits 1; `sources --json`.
- **Config**: the shipped `sources.toml` is valid, every source states a
  licence and a dated robots note, exactly the six restricted sources are
  behind `--accept-terms`, the scope fences hold (translations, the vLLM
  API reference, the MCP draft), and this guide and the `platform-docs`
  skill name every source and state the right count; the TOML subset parser matches `tomllib` and refuses everything
  else. The parity test needs `tomllib` (3.11+), so a second test pins the
  subset parser against a hand-written expected result and runs on every
  interpreter, 3.9 included (`tests/run_tests.sh` uses the system
  `python3`).
- **Tool**: `platform_docs` (search, read, status, live, input clip,
  admin-only), and its absence from `agents/tools.py` and `agents/runner.py`.

The tests are registered as a named step in CI's `pytest-named` job and
ignored in the full run, as `tests/test_ci_workflow.py` requires, and as a
named block in `tests/run_tests.sh`. GitHub Actions is turned off for now
(cost), so run them locally before a merge:

```bash
python3 -m pytest tests/test_beast_docs.py tests/test_platform_docs_tool.py -q
BEAST_DOCS_UPDATE_GOLDEN=1 python3 -m pytest tests/test_beast_docs.py -q   # accept a deliberate rendering change
```

---

## 7. Proven live (2026-11-15, this Mac, a scratch store)

| run | result |
|---|---|
| `sync swiftui --max-pages 30 --accept-terms --root …/swiftui/navigation` | 30 new, 0 errors, 31 HTTP requests (1 robots + 30 pages) at 1 req/s; 146 queued |
| the same with `--force --max-pages 5` | Apple answered **304** for the already-mirrored root, so nothing was rewritten; 4 new pages |
| `sync android-compose --max-pages 30` | `llms.txt` discovery found 383 in-scope pages of 622; 30 new, 0 errors, 32 requests |
| `search NavigationStack` | #1 `NavigationStack` (exact title), then "Understanding the navigation stack" and the `navigationDestination` modifiers |
| `search LazyColumn` | #1 "Lazy lists and lazy grids" (`/develop/ui/compose/lists`) |
| `search NavigationView` | #1 `NavigationView [DEPRECATED]` |
| `OPENBEAST_OFFLINE=true live NavigationStack` | `LIVE FETCH UNAVAILABLE (offline: OFFLINE=true …). Serving the MIRROR copy` |
| `pack` → `unpack` into a second store with `OFFLINE=true` | 69 files verified, 67 pages indexed, search answers. A 63-page mirror is about 2 MB on disk and 190 KB packed |

### 7.1 Proven live (2026-11-29, this Mac, a scratch store)

Three pages per source, at the source's own delay, with the shipped
User-Agent. "In scope" is what discovery reported.

| `sync <source> --max-pages 3` | discovery | first pages mirrored | a search that finds one |
|---|---|---|---|
| `opencode` | 72 in scope (sitemap) | Intro, Agents, Attachments | `agents subagent` → `opencode:/docs/agents` |
| `llama-cpp` | 9 roots, 17 queued | LLaMA.cpp HTTP Server (143 KB), llama-server Development Documentation, llama.cpp | `llama-server slots endpoint` → `llama-cpp:/ggml-org/llama.cpp/master/tools/server/README` |
| `vllm` | 345 in scope (sitemap) | Welcome to vLLM, Benchmark Suites, Benchmark CLI | `benchmark` → `vllm:/en/latest/benchmarking/` |
| `comfyui` | 2,077 in scope (sitemap) | ComfyUI Server Routes (HTTP and WebSocket API), two API-reference pages | `websocket routes` → `comfyui:/development/comfyui-server/comms_routes` |
| `fastapi` | 138 in scope (sitemap) | Tutorial - User Guide, Features, Learn | `tutorial` → `fastapi:/tutorial/` |
| `open-webui` | 369 in scope (sitemap) | Getting Started with Open WebUI, Deploying Open WebUI, Open WebUI on AWS ECS / Fargate | `ECS Fargate` → `open-webui:/deployment/aws-ecs` |
| `mcp` | 117 in scope of 366 (`llms.txt`) | Specification, What is the Model Context Protocol (MCP)?, Architecture overview | `architecture` → `mcp:/docs/2026-07-28/learn/architecture` |
| `docker` | 740 in scope (sitemap) | Docker Compose, Compose file reference, Completion | `compose file` → `docker:/reference/compose-file` |
| `hf-hub` | 283 in scope of 283 (`llms.txt`) | Hugging Face Hub documentation, two more | `resource groups` → `hf-hub:/docs/hub/security-resource-groups` |
| `searxng` | links, 154 queued | Welcome to SearXNG, Settings, User information | `settings` → `searxng:/admin/settings/index.html` |
| `kotlin` | 370 in scope of 505 before the Multiplatform prefix was allowed | Basic syntax overview, two more | `basic syntax` → `kotlin:/docs/_llms/basic-syntax` |
| `android-compose-ref` | 2,375 in scope of 47,989 (`llms.txt`) | androidx.compose.runtime (120 KB), two classes | `remember` → the `androidx.compose.runtime` package page |
| `android-kotlin` | 38 of 38 | Kotlin and Android, Add Kotlin to an existing app, Adopt Kotlin for large teams | titles now come from the index |
| `android-build` | 87 of 87 | Configure your build, two more | `version catalog` → `android-build:/build/tool-and-library-dependencies` |
| `blender-python` | — | none: HTTP 403 | exit code 1, "nothing was mirrored" |

Every run above ended with 0 errors and 4 or 5 HTTP requests (robots.txt,
the index, three pages), `blender-python` excepted.

- **`dgx-spark` was not synced**: it is behind `--accept-terms`, and that
  decision is the operator's. One page was read with `live` (which saves
  nothing): `live https://docs.nvidia.com/dgx/dgx-spark/spark-clustering.html
  --source dgx-spark` returned "ConnectX-7 Networking", rendered through
  the HTML adapter.
- **Offline path, new sources included**: `pack` of the 14 sources above
  (56 files, 296 KB) → `unpack` into a second store under `OFFLINE=true`:
  56 files verified, 42 pages indexed, the llama.cpp search answers, `sync`
  exits 3, and `live` serves the mirror copy and says so.

---

### 7.2 What the reference rig holds (checked 2026-11-29)

Read from the RTX 5090 rig with `scripts/docs.sh status`, not synced for the
occasion: **one source is mirrored there, `tailscale`, 715 pages, last synced
2026-11-18.** The rig's checkout predates the 2026-11-29 scan, so the other
25 sources in `sources.toml` are available to sync and are not mirrored there
yet. Which sources a machine holds differs per machine; `status` says.

## 8. Open risks and next steps

- **Apple's terms.** See §2.3. The current terms page was not re-read (DNS
  failure from here), and the archived wording forbids mirroring and robots.
  The `--accept-terms` gate makes this the operator's explicit decision.
  Before any shared or commercial deployment, someone should read the live
  terms.
- **Formats can drift.** DocC `schemaVersion 0.3.0` and Android's `.md.txt`
  and `llms.txt` are not documented contracts. The golden tests catch
  rendering regressions, but not upstream changes. The adapters already
  render unknown DocC block types by recursing into `content` /
  `inlineContent`, check every container's type instead of assuming it
  (a list where a dict was expected renders as nothing), and `render()`
  turns anything an adapter trips over into a per-page error: one page of
  drifted JSON, or pathological HTML, is counted under `errors` and the
  crawl moves on instead of ending with a traceback.
- **Bounded crawls are breadth-first from the roots.** A full SwiftUI mirror
  is several thousand pages, roughly 1–2 hours at 1 req/s. Apple's
  `tutorials/data/index/<framework>` endpoint would give a complete page list
  for full mirrors, and is not wired yet.
- **Probed at three pages, not mirrored in full.** Every non-Apple source
  was live-checked on 2026-11-29 (§2.5, §7.1), three pages each. A full
  crawl of an HTML source can still meet a page whose layout the selectors
  do not fit; read a few pages after the first big sync.
- **`blender-python` cannot be mirrored today.** docs.blender.org answers
  403 to this client. Blender can build the same reference locally from an
  installed Blender (its `doc/python_api` generator); an adapter that reads
  that output would give beast-apps' Blender capability its docs without
  asking the site.
- **`dgx-spark` and NVIDIA's terms.** The site terms forbid robots and
  robots.txt invites `ai-input`; the gate leaves the choice to the operator.
- **`llama-cpp` tracks `master`.** The mirror can describe a flag the
  pinned build does not have yet. Mirroring the tag `scripts/engine.sh` has
  pinned would need a per-rig root, which a static `sources.toml` has not.
- **HTML sites key a page with and without a trailing slash separately.**
  The markdown adapter folds the two (§3.3); for HTML they can be different
  resources, so a site that links both spellings is fetched twice.
- **No scheduled refresh.** `refresh_days` only decides what a sync
  re-checks and what `status` calls STALE; nothing runs `sync` on a timer.
- **Pull, not push.** See §5. The measurable win would be a
  harness-injected doc card for Swift/Kotlin tasks, and it needs eval units
  with headroom in those languages first.
- **No bundle.sh integration yet.** `bundle.sh build --with-docs` should
  carry a docs tarball alongside the weights, signed by the same key.
- **Staleness is reported, not repaired.** `doctor.sh` WARNs on every STALE
  source since 2026-12-25 (§4); re-syncing it is still the operator's step,
  done while online.
