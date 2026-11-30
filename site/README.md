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

`check-browser` starts a local preview and uses Playwright's headless Chromium. If using an installed Chromium, set `CHROMIUM_PATH` to its executable. The check loads every built page at 320, 390, 768 and 1280 px in both themes. It checks the rendered figure colors at 320 px, runs axe at 320 and 1280 px, and exercises keyboard navigation, table scrolling, language selection and search. Set `BROWSER_SHOTS=.astro/review` to keep screenshots. Pass `-- figures` to check just the illustrated pages at 320 px.

## Edit the course

- Edit an English lesson in `lessons/NN-slug/README.md`. Put its Simplified Chinese translation in `README.zh.md` alongside it. Each locale uses the source heading and first paragraph in its course index. Starlight serves the English lesson at the Chinese URL until a translation exists.
- The directory supplies the lesson number. Tool requirements come from the English “Run it” section. When it names neither Python nor Foundry, a Python file or `foundry.toml` in the lesson directory supplies the corresponding tool. Put lesson images under `figures/` and link them from the README.
- The index groups lessons by the `PF-` citations in the English README's prose. Each fact belongs to the preceding venue heading (`##`) in `docs/protocol-facts.md`. The opening section covers Ethereum mainnet. A lesson citing several sections appears once under “Cross-venue comparisons”. Lessons with missing or unknown citations appear under “Other studies”. Both languages use the English grouping. New venue headings and lesson numbers work automatically.
- Edit reference material in `docs/`. The site publishes `protocol-facts.md`, and publishes `glossary.md` and `literature.md` when available. Translations use the same filenames with the suffix `.zh.md`. A Chinese reference link marked `（英文）` opens the English text in the Chinese navigation. A fact such as `PF-4` has the permanent fragment `#pf-4`. Each glossary term has a heading permalink.
- Edit the two landing pages, components and styles in `src/`. The sync script rebuilds the lesson pages, reference pages, course index data and figures before development and production builds. The visual decisions are in [DESIGN.md](DESIGN.md).

## GitHub Pages

Select **GitHub Actions** as the Pages publishing source in the repository settings. The Pages workflow builds and checks the site on relevant pushes to `main`. Maintainers can also run it from the Actions tab. Its deployment artifact serves [the course](https://r1ck-chan.github.io/onchain-arb/).
