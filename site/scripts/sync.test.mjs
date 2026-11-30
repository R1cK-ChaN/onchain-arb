import assert from 'node:assert/strict';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import test from 'node:test';
import { pathToFileURL } from 'node:url';
import { createMarkdownProcessor } from '@astrojs/markdown-remark';
import { repoUrl, siteUrl } from '../settings.mjs';
import { factHeadingIds } from './fact-heading-ids.mjs';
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
  store(source + figure, '<svg/>');
  store('lessons/16-next/README.md', '# Next\n\nSecond.\n\n## Run it');
  store('docs/protocol-facts.md', '# Facts\n\n[Jump](#pf-7-adjustment)\n\n### PF-7 — Adjustment');
  store('docs/literature.zh.md', '# 文献');
  store(content + 'index.mdx', 'landing');
  store(content + 'zh-cn/index.mdx', 'landing');

  const course = sync(root);
  assert.deepEqual(course.lessons.map(({ number }) => number), ['15', '16']);
  assert.deepEqual(course.lessons[0].needs, ['Python', 'Foundry']);
  assert.deepEqual(course.lessons[0].en, { title: 'Lesson sample', summary: 'An example paragraph on two lines.' });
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
  assert.equal(read('site/public/figures/15-sample/plot 1.svg'), '<svg/>');
  assert.ok(en.includes('echo PF-7\n'));
  const zh = read(content + 'zh-cn/lessons/15-sample.md');
  assert.ok(zh.includes('/edit/main/' + source + 'README.zh.md'));
  assert.ok(zh.includes('[下一课](../16-next/)'));
  assert.ok(zh.includes('[英文原文](' + siteUrl.pathname + 'lessons/15-sample/)'));
  assert.ok(existsSync(join(root, content, 'zh-cn/reference/literature.md')));
  assert.equal(existsSync(join(root, content, 'zh-cn/lessons/16-next.md')), false);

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
  assert.equal(metadata.headings[0].slug, 'pf-7');
});
