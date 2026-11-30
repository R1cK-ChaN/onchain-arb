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
npm run build
npm run check-links
npm test
npm run preview
```

The build writes static pages and the Pagefind search index to `dist/`. Open <http://localhost:4321/onchain-arb/> on the preview server to try search. The link check reads the built files locally and reports broken internal destinations and heading anchors.

## Edit the course

- Edit an English lesson in `lessons/NN-slug/README.md`. Put its Simplified Chinese translation in `README.zh.md` alongside it. Each locale uses the source heading and first paragraph in its course index. Starlight serves the English lesson at the Chinese URL until a translation exists.
- The lesson directory supplies its number and tool requirements. A Python file adds Python. A `foundry.toml` adds Foundry. Put lesson images under its `figures/` directory and link them from the README.
- Edit reference material in `docs/`. The site publishes `protocol-facts.md`, and publishes `glossary.md` and `literature.md` when available. Translations use the same filenames with the suffix `.zh.md`. A fact such as `PF-4` has the permanent fragment `#pf-4`.
- Edit the two landing pages, components and styles in `src/`. The sync script rebuilds the lesson pages, reference pages, course index data and figures before development and production builds. The visual decisions are in [DESIGN.md](DESIGN.md).

## GitHub Pages

Select **GitHub Actions** as the Pages publishing source in the repository settings. The Pages workflow builds and checks the site on relevant pushes to `main`. Maintainers can also run it from the Actions tab. Its deployment artifact serves [the course](https://r1ck-chan.github.io/onchain-arb/).
