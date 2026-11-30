import assert from 'node:assert/strict';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import test from 'node:test';
import { pathToFileURL } from 'node:url';
import { createMarkdownProcessor } from '@astrojs/markdown-remark';
import { referenceLabel, repoUrl, siteUrl } from '../settings.mjs';
import { factHeadingIds } from './fact-heading-ids.mjs';
import { proseTokens } from './prose-tokens.mjs';
import { scrollableTables } from './scrollable-tables.mjs';
import { sync } from './sync.mjs';

test('discover content, localize routes and prune removed source files', (t) => {
  const root = mkdtempSync(join(tmpdir(), 'course-sync-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  function store(path, body) {
    mkdirSync(dirname(join(root, path)), { recursive: true });
    writeFileSync(join(root, path), body);
  }
  const read = (path) => readFileSync(join(root, path), 'utf8');
  const content = 'site/src/content/docs/';
  const source = 'lessons/15-sample/';
  const figure = 'figures/plot 1.svg';
  const body = [
    '# Lesson sample',
    '',
    'An *example* paragraph',
    'on two lines.',
    '',
    'Read PF-7, **PF-8** and [PF-9 and PF-10](../../docs/protocol-facts.md).',
    '[Facts](../../docs/protocol-facts.md#pf-7-adjustment) · [Next](../16-next/#run-it)',
    '',
    '[Program][file] · [Config](foundry.toml) · [Test](test/Fork.t.sol#L3)',
    '',
    '[file]: ./sample.py',
    '',
    '![Plot](<figures/plot 1.svg>)',
    '',
    '<img src="figures/plot%201.svg" alt="Plot">',
    '',
    '~~~sh',
    'echo PF-7',
    '~~~',
  ].join('\n');
  store(source + 'README.md', body);
  store(source + 'README.zh.md', '# 示例课\n\n见 PF-7、[下一课](../16-next)和[英文原文](README.md)。');
  store(source + 'sample.py', '');
  store(source + 'foundry.toml', '');
  store(source + figure, '<svg><text fill="currentColor">Sample</text></svg>');
  store('lessons/16-next/README.md', '# Next\n\nSecond.\n\n## Run it');
  store('docs/protocol-facts.md', '# Facts\n\n[Jump](#pf-7-adjustment)\n\n### PF-7 — Adjustment');
  store('docs/literature.zh.md', '# 文献');
  store(content + 'index.mdx', 'landing');
  store(content + 'zh-cn/index.mdx', 'landing');

  const course = sync(root);
  assert.deepEqual(course.lessons.map(({ number }) => number), ['15', '16']);
  assert.deepEqual(course.lessons[0].needs, ['Python', 'Foundry']);
  assert.deepEqual(course.lessons[0].en, {
    title: 'Lesson sample', summary: 'An example paragraph on two lines.', hasFigures: true,
  });
  assert.equal(course.lessons[0].zh.title, '示例课');
  assert.equal(course.lessons[1].zh, undefined);
  assert.deepEqual(course.references, [
    { slug: 'protocol-facts', en: { title: 'Facts' } },
    { slug: 'literature', zh: { title: '文献' } },
  ]);
  assert.deepEqual(JSON.parse(read('site/src/generated/course.json')), course);
  assert.ok(read(content + 'reference/protocol-facts.md').includes('[Jump](#pf-7)'));
  const en = read(content + 'lessons/15-sample.md');
  for (const id of [7, 8, 9, 10]) assert.ok(en.includes('[PF-' + id + '](../../reference/protocol-facts/#pf-' + id + ')'));
  assert.ok(en.includes('[Next](../16-next/#run-it)'));
  assert.ok(en.includes('[Facts](../../reference/protocol-facts/#pf-7)'));
  assert.ok(en.includes(repoUrl + '/edit/main/' + source + 'README.md'));
  for (const file of ['sample.py', 'foundry.toml', 'test/Fork.t.sol#L3']) {
    assert.ok(en.includes(repoUrl + '/blob/main/' + source + file));
  }
  const imageHref = siteUrl.pathname + 'figures/15-sample/plot%201.svg';
  assert.ok(en.includes('![Plot](' + imageHref + ')'));
  assert.ok(en.includes('<img src="' + imageHref + '" alt="Plot">'));
  const publishedFigure = read('site/public/figures/15-sample/plot 1.svg');
  assert.match(publishedFigure, /<text fill="currentColor">Sample<\/text>/);
  assert.match(publishedFigure, /svg:root\s*\{[^}]*color: var\(--ink\)/);
  assert.doesNotMatch(read(source + figure), /<style>/);
  assert.ok(en.includes('echo PF-7\n'));
  const zh = read(content + 'zh-cn/lessons/15-sample.md');
  assert.ok(zh.includes('/edit/main/' + source + 'README.zh.md'));
  assert.ok(zh.includes('[下一课](../16-next/)'));
  assert.ok(zh.includes('[英文原文](' + siteUrl.pathname + 'lessons/15-sample/)'));
  assert.ok(existsSync(join(root, content, 'zh-cn/reference/literature.md')));
  assert.equal(existsSync(join(root, content, 'zh-cn/lessons/16-next.md')), false);

  store('docs/corrections.zh.md', '# 勘误记录\n\n见[协议事实](protocol-facts.md)。');
  store('docs/corrections.md', '# Corrections log\n\nRead the [notes](<Field Notes 100%.md>).');
  store('docs/Field Notes 100%.md', '# Notes from the field\n\nA measurement.');
  store('docs/protocol-facts.zh.md', '# 协议事实\n\n## 以太坊主网\n\n### PF-7');
  const updated = sync(root);
  assert.deepEqual(updated.references.map(({ slug }) => slug), ['protocol-facts', 'literature', 'field-notes-100', 'corrections']);
  const notes = updated.references.find(({ slug }) => slug === 'field-notes-100');
  assert.equal(referenceLabel(notes, true), 'Notes from the field（英文）');
  const corrections = updated.references.find(({ slug }) => slug === 'corrections');
  assert.equal(referenceLabel(corrections, false), 'Corrections log');
  assert.equal(referenceLabel(corrections, true), '勘误记录');
  assert.match(read(content + 'reference/corrections.md'), /\[notes\]\(\.\.\/field-notes-100\/\)/);
  assert.match(read(content + 'zh-cn/reference/corrections.md'), /\[协议事实\]\(\.\.\/protocol-facts\/\)/);
  assert.match(read(content + 'zh-cn/reference/protocol-facts.md'), /title: "协议事实"/);

  rmSync(join(root, source + 'README.zh.md'));
  rmSync(join(root, 'docs/literature.zh.md'));
  rmSync(join(root, source + figure));
  sync(root);
  assert.equal(existsSync(join(root, content, 'zh-cn/lessons/15-sample.md')), false);
  assert.equal(existsSync(join(root, content, 'zh-cn/reference/literature.md')), false);
  assert.equal(existsSync(join(root, 'site/public/figures/15-sample/plot 1.svg')), false);
  for (const home of ['index.mdx', 'zh-cn/index.mdx']) assert.equal(read(content + home), 'landing');
});

test('Astro uses the permanent fact ID for the heading and its table of contents', async () => {
  const renderer = await createMarkdownProcessor({ syntaxHighlight: false, rehypePlugins: [factHeadingIds] });
  const { code, metadata } = await renderer.render('### PF-7 — A heading with a description', {
    fileURL: pathToFileURL('/site/src/content/docs/reference/protocol-facts.md'),
  });
  assert.match(code, /<h3 id="pf-7">PF-7/);
  assert.deepEqual(metadata.headings.map(({ slug }) => slug), ['ethereum-mainnet', 'pf-7']);
});

test('keep English section links when fact sections are translated or reordered', async (t) => {
  const root = mkdtempSync(join(tmpdir(), 'course-section-links-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  mkdirSync(join(root, 'docs'));
  mkdirSync(join(root, 'lessons'));
  const facts = (headings) => headings.join('\n\n');
  writeFileSync(join(root, 'docs/protocol-facts.md'), facts([
    '# Facts', '### PF-1', '## Base!', '### PF-2', '## Rollups', '### PF-3', '## Base!', '### PF-4',
  ]));
  writeFileSync(join(root, 'docs/protocol-facts.zh.md'), facts([
    '# 事实', '## 以太坊主网', '### PF-1', '## 第二组', '### PF-4', '## Rollups', '### PF-3', '## 第一组', '### PF-2',
  ]));
  sync(root);
  const path = join(root, 'site/src/content/docs/zh-cn/reference/protocol-facts.md');
  const body = readFileSync(path, 'utf8').split('---\n').slice(2).join('---\n');
  const renderer = await createMarkdownProcessor({ syntaxHighlight: false, rehypePlugins: [factHeadingIds] });
  const { code } = await renderer.render(body, { fileURL: pathToFileURL(path) });
  for (const [local, alias] of [['以太坊主网', 'ethereum-mainnet'], ['第二组', 'base-1'], ['第一组', 'base']]) {
    assert.ok(code.includes('<h2 id="' + local + '"><span id="' + alias + '"></span>' + local + '</h2>'));
    assert.ok(code.includes('href="#' + local + '">' + local + '</a>'));
  }
  assert.equal(code.match(/id="rollups"/g).length, 1);
});

test('group new lessons by cited fact sections, independent of numbering and translation', (t) => {
  const root = mkdtempSync(join(tmpdir(), 'course-venues-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  mkdirSync(join(root, 'docs'));
  writeFileSync(join(root, 'docs/protocol-facts.md'), '# Facts\n\n### PF-70\n\n### PF-22\n\n## New venue\n\n### PF-2 — Fact');
  const examples = [
    ['28-new', 'Read `PF-2`.\n\n```\nPF-70\n```', ['New venue']],
    ['40-mixed', '[PF-2](#fact) and PF-70', ['Ethereum mainnet', 'New venue']],
    ['41-main', 'PF-70', ['Ethereum mainnet']],
    ['42-missing', 'PF-2 and PF-777', []],
    ['43-none', 'No citations', []],
    ['44-batch', 'Read PF-2 via Multicall3 (PF-22).', ['New venue']],
    ['45-reversed', 'PF-70, PF-70 and PF-2', ['Ethereum mainnet', 'New venue']],
    ['46-method', 'Batch requests using PF-22.', []],
  ];
  for (const [slug, body] of examples) {
    const dir = join(root, 'lessons', slug);
    mkdirSync(dir, { recursive: true });
    writeFileSync(join(dir, 'README.md'), '# Lesson\n\n' + body);
    writeFileSync(join(dir, 'README.zh.md'), '# 课程\n\nPF-70');
  }
  const { lessons } = sync(root);
  assert.deepEqual(lessons.map((lesson) => lesson.group), examples.map((example) => example[2]));
});

test('preserve evidence wording, bare identifiers and the text of links and code', async () => {
  const renderer = await createMarkdownProcessor({ syntaxHighlight: false, rehypePlugins: [proseTokens] });
  const address = '0x' + 'ab'.repeat(20);
  const body = `数字（已核对），地址 ${address}。 [Paper (checked)](https://example.org) and \`(derived)\`.`;
  const render = async (page) => (await renderer.render(body, {
    fileURL: pathToFileURL(`/site/src/content/docs/zh-cn/reference/${page}.md`),
  })).code;
  const literature = await render('literature');
  assert.match(literature, /<span class="evidence-note">（已核对）<\/span>/);
  assert.ok(literature.includes(`<code>${address}</code>`));
  assert.match(literature, /Paper \(checked\)<\/a> and <code>\(derived\)<\/code>/);
  assert.doesNotMatch(await render('glossary'), /evidence-note/);
});

test('use meaningful row and column headers for observation tables', async () => {
  const renderer = await createMarkdownProcessor({ syntaxHighlight: false, rehypePlugins: [scrollableTables] });
  const { code } = await renderer.render('## Results\n\n| Depth | |\n|---|---|\n| Median | 4 |\n\n| | Pool |\n|---|---|\n| First | 2 |');
  assert.match(code, /<caption>Depth<\/caption>/);
  assert.match(code, /<th scope="row">Median<\/th>/);
  assert.match(code, /<th scope="col">Pool<\/th>/);
  assert.match(code, /<th scope="row">First<\/th>/);
  assert.match(code, /aria-label="Table 2 — Results"/);
  assert.doesNotMatch(code, /<th><\/th>/);
});
