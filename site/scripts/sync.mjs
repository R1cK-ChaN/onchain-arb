import { cpSync, lstatSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, posix, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { toString } from 'mdast-util-to-string';
import { parseFragment } from 'parse5';
import remarkGfm from 'remark-gfm';
import remarkParse from 'remark-parse';
import remarkStringify from 'remark-stringify';
import { unified } from 'unified';
import { repoUrl, siteUrl } from '../settings.mjs';

const markdown = unified().use(remarkParse).use(remarkGfm).use(remarkStringify);
const referenceNames = ['protocol-facts', 'glossary', 'literature'];
const factsRoute = 'reference/protocol-facts';
const figureExtension = /\.(?:apng|avif|bmp|gif|ico|jpe?g|pdf|png|svg|tiff?|webp)$/i;
const stat = (path) => lstatSync(path, { throwIfNoEntry: false });

function pageLink(from, to) {
  // Both locales have the same route depth, including English fallback pages.
  return (posix.relative(from, to) || '.') + '/';
}

function factFragment(hash) {
  const id = /^#(pf-\d+)(?:$|-)/i.exec(hash);
  return id ? '#' + id[1].toLowerCase() : hash;
}

function resolveLink(url, source, route) {
  if (url.startsWith('#') && route === factsRoute) return factFragment(url);
  if (!url || /^(?:[/#?]|[a-z][a-z\d+.-]*:)/i.test(url)) return url;

  const target = new URL(url, 'https://repository.invalid/' + source);
  const path = target.pathname.slice(1).replace(/\/$/, '');
  const lesson = /^(lessons\/\d+-[^/]+)(?:\/README(?:\.zh)?\.md)?$/.exec(path);
  const reference = /^docs\/([^/]+?)(?:\.zh)?\.md$/.exec(path);
  let targetRoute;
  if (lesson) targetRoute = lesson[1];
  else if (referenceNames.includes(reference?.[1])) targetRoute = 'reference/' + reference[1];
  else if (!path || path === 'README.md') targetRoute = '';

  if (targetRoute !== undefined) {
    let href = pageLink(route, targetRoute);
    // An explicit link to the translation, or back to the same page's original.
    if (path.endsWith('.zh.md')) href = siteUrl.pathname + 'zh-cn/' + targetRoute + '/';
    else if (source.endsWith('.zh.md') && route === targetRoute && path.endsWith('.md')) {
      href = siteUrl.pathname + targetRoute + '/';
    }
    return href + target.search + (targetRoute === factsRoute ? factFragment(target.hash) : target.hash);
  }

  const figure = /^lessons\/([^/]+)\/figures\/(.+)$/.exec(path);
  if (figure && figureExtension.test(path)) {
    return siteUrl.pathname + 'figures/' + figure[1] + '/' + figure[2] + target.search + target.hash;
  }
  const view = target.pathname.endsWith('/') ? '/tree/main' : '/blob/main';
  return repoUrl + view + target.pathname + target.search + target.hash;
}

// Preserve the rest of an HTML fragment, even a lone opening tag in inline Markdown.
function rewriteHtml(html, resolveUrl) {
  const edits = [];
  function visit(node) {
    for (const attr of node.attrs ?? []) {
      if (attr.name !== 'src' && attr.name !== 'href') continue;
      const url = resolveUrl(attr.value);
      if (url === attr.value) continue;
      const loc = node.sourceCodeLocation.attrs[attr.name];
      const quoted = url.replaceAll('&', '&amp;').replaceAll('"', '&quot;').replaceAll('<', '&lt;');
      edits.push({ ...loc, value: attr.name + '="' + quoted + '"' });
    }
    node.childNodes?.forEach(visit);
  }
  visit(parseFragment(html, { sourceCodeLocationInfo: true }));
  for (const { startOffset, endOffset, value } of edits.reverse()) {
    html = html.slice(0, startOffset) + value + html.slice(endOffset);
  }
  return html;
}

function factLinks(node, factUrl) {
  const parts = [];
  let start = 0;
  for (const match of node.value.matchAll(/\bPF-\d+\b/g)) {
    if (start < match.index) parts.push({ type: node.type, value: node.value.slice(start, match.index) });
    const id = match[0];
    parts.push({ type: 'link', url: factUrl(id), children: [{ type: node.type, value: id }] });
    start = match.index + id.length;
  }
  if (start === 0) return [node];
  if (start < node.value.length) parts.push({ type: node.type, value: node.value.slice(start) });
  return parts;
}

function rewriteMarkdown(tree, source, route) {
  const isLesson = route.startsWith('lessons/');
  const resolveUrl = (url) => resolveLink(url, source, route);
  const factUrl = (id) => pageLink(route, factsRoute) + '#' + id.toLowerCase();

  function rewrite(node) {
    if ('url' in node) node.url = resolveUrl(node.url);
    if (node.type === 'html') node.value = rewriteHtml(node.value, resolveUrl);
    if (node.type === 'link' || node.type === 'linkReference') {
      // An image inside a link still has a source of its own.
      for (const child of node.children) {
        if (child.type === 'image') child.url = resolveUrl(child.url);
      }
      const label = toString(node, { includeImageAlt: false });
      if (isLesson && /^PF-\d+$/.test(label)) {
        return [{ type: 'link', url: factUrl(label), children: node.children }];
      }
      if (isLesson && /\bPF-\d+\b/.test(label)) {
        // Split grouped citations without nesting one link inside another.
        const parts = factLinks({ type: 'text', value: label }, factUrl);
        return parts.map((part) => part.type === 'link' ? part : { ...node, children: [part] });
      }
      return [node];
    }
    if (isLesson && (node.type === 'text' || node.type === 'inlineCode')) return factLinks(node, factUrl);
    if (node.children) node.children = node.children.flatMap(rewrite);
    return [node];
  }
  rewrite(tree);
}

function write(path, text) {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, text);
}

function publishPage(root, source, route, order) {
  const tree = markdown.parse(readFileSync(join(root, source), 'utf8'));
  const index = tree.children.findIndex((node) => node.type === 'heading' && node.depth === 1);
  if (index < 0) throw new Error(source + ' needs an H1 for its page title.');
  const [heading] = tree.children.splice(index, 1);
  const title = toString(heading);
  const intro = tree.children.slice(index).find((node) => node.type === 'paragraph');
  const summary = intro ? toString(intro).replace(/\s+/g, ' ').trim() : '';
  rewriteMarkdown(tree, source, route);
  const frontmatter = [
    '---',
    'title: ' + JSON.stringify(title),
    'editUrl: ' + JSON.stringify(repoUrl + '/edit/main/' + source),
    'sidebar:',
    '  order: ' + order,
    '---',
    '',
  ].join('\n');
  const locale = source.endsWith('.zh.md') ? 'zh-cn' : '';
  write(join(root, 'site/src/content/docs', locale, route + '.md'), frontmatter + markdown.stringify(tree));
  return { title, summary };
}

function copyFigures(source, destination) {
  if (!stat(source)?.isDirectory()) return;
  cpSync(source, destination, {
    recursive: true,
    filter(file) {
      const info = stat(file);
      return !posix.basename(file).startsWith('.') && (info.isDirectory() || (info.isFile() && figureExtension.test(file)));
    },
  });
}

export function sync(root = resolve(import.meta.dirname, '../..')) {
  const content = join(root, 'site/src/content/docs');
  const figures = join(root, 'site/public/figures');
  // These subdirectories belong to the generator. Leave the authored landing pages in place.
  for (const locale of ['', 'zh-cn']) {
    for (const section of ['lessons', 'reference']) {
      rmSync(join(content, locale, section), { recursive: true, force: true });
    }
  }
  rmSync(figures, { recursive: true, force: true });

  const course = { lessons: [], references: [] };
  const directories = readdirSync(join(root, 'lessons'), { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && /^\d{2,}-.+/.test(entry.name))
    .sort((a, b) => a.name.localeCompare(b.name, 'en', { numeric: true }));
  for (const { name: slug } of directories) {
    const route = 'lessons/' + slug;
    const dir = join(root, route);
    const files = readdirSync(dir, { withFileTypes: true }).filter((entry) => entry.isFile()).map((entry) => entry.name);
    if (!files.includes('README.md')) continue;
    const number = slug.split('-')[0];
    const needs = [];
    if (files.some((file) => file.endsWith('.py'))) needs.push('Python');
    if (files.includes('foundry.toml')) needs.push('Foundry');
    const lesson = { slug, number, needs, en: publishPage(root, route + '/README.md', route, Number(number)) };
    if (files.includes('README.zh.md')) lesson.zh = publishPage(root, route + '/README.zh.md', route, Number(number));
    course.lessons.push(lesson);
    copyFigures(join(dir, 'figures'), join(figures, slug));
  }
  for (const [order, slug] of referenceNames.entries()) {
    const reference = { slug };
    for (const [locale, suffix] of [['en', '.md'], ['zh', '.zh.md']]) {
      const source = 'docs/' + slug + suffix;
      if (!stat(join(root, source))?.isFile()) continue;
      const { title } = publishPage(root, source, 'reference/' + slug, order);
      reference[locale] = { title };
    }
    if (reference.en || reference.zh) course.references.push(reference);
  }
  write(join(root, 'site/src/generated/course.json'), JSON.stringify(course, null, 2) + '\n');
  return course;
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  const { lessons, references } = sync();
  console.log('Synced course. Lessons: %d. References: %d.', lessons.length, references.length);
}
