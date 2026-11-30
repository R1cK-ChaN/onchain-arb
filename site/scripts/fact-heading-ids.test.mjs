import assert from 'node:assert/strict';
import test from 'node:test';
import { pathToFileURL } from 'node:url';
import { createMarkdownProcessor } from '@astrojs/markdown-remark';
import { factHeadingIds } from './fact-heading-ids.mjs';
import { headingPermalinks } from './heading-permalinks.mjs';

const renderer = await createMarkdownProcessor({ syntaxHighlight: false, rehypePlugins: [factHeadingIds] });
const render = (markdown, source) => renderer.render(markdown, { fileURL: pathToFileURL('/site/src/content/docs/' + source) });

test('index the actual section fragments', async () => {
  const markdown = [
    'Introduction.', '### PF-4 — First',
    '## Base & L2', '### PF-7 — Second', '## Base & L2',
  ].join('\n\n');
  const { code, metadata } = await render(markdown, 'reference/protocol-facts.md');
  const sections = metadata.headings.filter(({ depth }) => depth === 2);
  const index = code.match(/<nav\b[^>]*>(.*?)<\/nav>/s)?.[1];
  assert.ok(index);
  assert.ok(code.indexOf('Introduction.') < code.indexOf('<nav') && code.indexOf('</nav>') < code.indexOf('<h2'));
  assert.deepEqual(Array.from(index.matchAll(/href="#([^"]+)"/g), (match) => match[1]), sections.map(({ slug }) => slug));
  assert.equal(sections.length, 3);
  assert.equal(new Set(sections.map(({ slug }) => slug)).size, 3);
  assert.match(code, /<h3 id="pf-7">PF-7 — Second<\/h3>/);
  assert.doesNotMatch((await render(markdown, 'reference/glossary.md')).code, /fact-index|href="#pf-7"/);
});

test('index a translated section title', async () => {
  const { code } = await render('### PF-7 — 条目\n\n## 币安行情\n\n### PF-4：行情', 'zh-cn/reference/protocol-facts.md');
  assert.match(code, /aria-label="按章节浏览"/);
  assert.match(code, /href="#ethereum-mainnet">以太坊主网<\/a>/);
  assert.match(code, /href="#币安行情">币安行情<\/a>/);
});

test('a heading permalink has its own localized name and preserves the outline and authored links', async () => {
  const renderer = await createMarkdownProcessor({ syntaxHighlight: false, rehypePlugins: [factHeadingIds, headingPermalinks] });
  const { code, metadata } = await renderer.render('### PF-7 — [术语](https://example.org)\n\n## 重复\n\n## 重复', {
    fileURL: pathToFileURL('/site/src/content/docs/zh-cn/reference/protocol-facts.md'),
  });
  assert.deepEqual(metadata.headings.map(({ slug, text }) => [slug, text]), [
    ['ethereum-mainnet', '以太坊主网'], ['pf-7', 'PF-7 — 术语'], ['重复', '重复'], ['重复-1', '重复'],
  ]);
  assert.match(code, /<h3 id="pf-7">PF-7 — <a href="https:\/\/example.org">术语<\/a><\/h3><a class="sl-anchor-link" href="#pf-7" aria-label="链接到“PF-7 — 术语”">#<\/a>/);
  assert.doesNotMatch(code, /<svg/);
});
