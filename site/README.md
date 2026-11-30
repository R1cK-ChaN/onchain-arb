# Course site

The site publishes the lesson READMEs and references from this repository. English is at the root of the Pages site. Simplified Chinese is under `zh-cn/`.

## Run locally

Use Node 22.23.4 or a later Node 22 release. From the repository root:

```sh
cd site
npm --cache ./.npm-cache ci
npm run dev
```

Open <http://localhost:4321/onchain-arb/>. Restart the dev server after changing a source README or reference to sync it again.

## Build and check

Run in `site/`:

```sh
npm --cache ./.npm-cache test
npm --cache ./.npm-cache run build
npm --cache ./.npm-cache run check-links
npm --cache ./.npm-cache run check-browser
npm run preview
```

The build rerenders the Markdown, including changes to its transforms. It writes the static pages, Pagefind search index, social card, sitemap and project `robots.txt` to `dist/`. Open <http://localhost:4321/onchain-arb/> on the preview server to try search. The link check reads the built files locally and reports broken internal destinations, heading anchors and share images.

`check-browser` starts a local preview and uses Playwright's headless Chromium. If using an installed Chromium, set `CHROMIUM_PATH` to its executable. The check loads every built page at 320, 390, 768 and 1280 px in both themes. It checks page-specific assets, reference and lesson navigation, and the rendered figure colors at 320 px. It runs axe at 320 and 1280 px and exercises keyboard navigation, table scrolling, language selection and search. Set `BROWSER_SHOTS=.astro/review` to keep screenshots. Pass `-- figures` to check just the illustrated pages at 320 px.

## Edit the course

- Edit an English lesson in `lessons/NN-slug/README.md`. Put its Simplified Chinese translation in `README.zh.md` alongside it. Each locale uses the source heading and first paragraph in its course index. Starlight serves the English lesson at the Chinese URL until a translation exists.
- The directory supplies the lesson number. Tool requirements come from the English “Run it” section. When it names neither Python nor Foundry, a Python file or `foundry.toml` in the lesson directory supplies the corresponding tool. Put lesson images under `figures/` and link them from the README.
- The index groups lessons by the `PF-` citations in the English README's prose. Each fact belongs to the preceding venue heading (`##`) in `docs/protocol-facts.md`. The opening section covers Ethereum mainnet. PF-22 describes a shared read method and does not select a venue. Each lesson appears once under its venue or named combination of venues, in fact-section order. For example, the pool studies that use exchange prices appear under “Ethereum mainnet and Binance market data”. Both languages use the same groups. Unknown citations or a lesson with no venue-specific citations produce “Other studies”.
- Add any Markdown reference directly under `docs/`. Pair `NAME.md` with `NAME.zh.md` for a translation. The H1 supplies the page title. The original three references keep their menu order and short labels. Further documents follow in filename order and use their H1 in the menus. A Chinese reference link marked `（英文）` opens the English text in the Chinese navigation. The two home introductions describe the review process and the measurement windows, and link to `corrections.md` when available.
- Links in lesson and reference articles follow the language of the source text. An English lesson served at a Chinese URL still links to English lesson sections. A translation links to Chinese routes. The exception is a link to a section whose fragment is written in ASCII, such as `README.md#what-it-does`: translated headings have other anchors, so it opens the English page. To send a reader to a translated section, name the Chinese file and heading, as in `README.zh.md#实验步骤`. Links that name a Chinese file, a Chinese-only reference, or the current article's English original open that version.
- The protocol facts page lists its sections above the first entry. A fact such as `PF-4` has the permanent fragment `#pf-4`. Sync compares the fact headings in the English and Chinese sources. A Chinese citation opens the translated entry when available and the English entry when only the English heading exists. The Chinese facts page ends with links to all entries awaiting translation. Adding a translated heading removes its entry from this list on the next sync.
- Translated fact sections retain English fragment aliases, matched by their shared fact numbers. Other article headings, including glossary terms, have localized, keyboard-accessible permalinks.
- Edit the two landing pages, components and styles in `src/`. The sync script rebuilds the lesson pages, reference pages, course index data and figures before development and production builds. The visual decisions are in [DESIGN.md](DESIGN.md).

## Page weight

The landing pages load the course index and fork drawing stylesheet. Article
features select their styles from the rendered content. Code scrolling runs
on pages with code. The common shell handles navigation and theme selection.
Starlight's sidebar state writer runs only where there is a sidebar. Search
loads Pagefind's interface and stylesheet when the reader opens the dialog.
Link prefetching is disabled. Lesson figures are separate, lazy-loaded images
with space reserved for each SVG before it arrives.

The November 30, 2026 builds used the same 29 lessons and three references.
The Chinese protocol facts route served the English fallback in both builds.
Sizes below are HTML bytes on disk, before compression.

| Page | Before | After |
| --- | ---: | ---: |
| Protocol facts, Chinese route | 241,971 | 146,606 |
| Protocol facts, English | 240,872 | 145,503 |
| Literature, English | 181,008 | 156,539 |
| Literature, Chinese | 179,465 | 155,262 |
| All 67 pages | 4,495,722 | 4,048,005 |

Measure uncompressed HTML bytes from the production build in `site/`:

```sh
find dist -name '*.html' -printf '%s %P\n' | sort -nr | head
```

## GitHub Pages

Select **GitHub Actions** as the Pages publishing source in the repository settings. The Pages workflow builds and checks the site on relevant pushes to `main`. Maintainers can also run it from the Actions tab. Its deployment artifact serves [the course](https://r1ck-chan.github.io/onchain-arb/).
