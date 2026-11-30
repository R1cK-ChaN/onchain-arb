import { copyFileSync, lstatSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { unescape as decodePath } from 'node:querystring';
import { pathToFileURL } from 'node:url';
import GithubSlugger from 'github-slugger';
import { toString } from 'mdast-util-to-string';
import { parseFragment } from 'parse5';
import remarkGfm from 'remark-gfm';
import remarkParse from 'remark-parse';
import remarkStringify from 'remark-stringify';
import { unified } from 'unified';
import { referenceMetadata, repoUrl, siteUrl } from '../settings.mjs';

const markdown = unified().use(remarkParse).use(remarkGfm).use(remarkStringify);
const factsRoute = 'reference/protocol-facts';
const figureExtension = /\.(?:apng|avif|bmp|gif|ico|jpe?g|pdf|png|svg|tiff?|webp)$/i;
const figureTheme = ['paper.css', 'figure.css']
  .map((name) => readFileSync(new URL('../src/styles/' + name, import.meta.url), 'utf8')).join('\n');
const stat = (path) => lstatSync(path, { throwIfNoEntry: false });

function pageLink(route, chinese) {
  return siteUrl.pathname + (chinese ? 'zh-cn/' : '') + (route && route + '/');
}

function factsLink(hash, chinese, missingFacts, { search = '', local = false } = {}) {
  const id = /^#(pf-\d+)(?:$|-)/i.exec(hash)?.[1].toUpperCase();
  const useEnglish = chinese && missingFacts.has(id);
  const page = local && !useEnglish ? '' : pageLink(factsRoute, chinese && !useEnglish);
  return page + search + (id ? '#' + id.toLowerCase() : hash);
}

function resolveLink(url, source, route, { references, missingFacts }) {
  const chinese = source.endsWith('.zh.md');
  if (url.startsWith('#') && route === factsRoute) return factsLink(url, chinese, missingFacts, { local: true });
  if (!url || /^(?:[/#?]|[a-z][a-z\d+.-]*:)/i.test(url)) return url;

  const target = new URL(url, 'https://repository.invalid/' + source);
  const path = target.pathname.slice(1).replace(/\/$/, '');
  const lesson = /^(lessons\/\d+-[^/]+)(?:\/README(?:\.zh)?\.md)?$/.exec(path);
  const referenceName = /^docs\/([^/]+?)(?:\.zh)?\.md$/.exec(path)?.[1];
  const reference = referenceName && (references.get(decodePath(referenceName)) ?? references.get(referenceName));
  let targetRoute;
  if (lesson) targetRoute = lesson[1];
  else if (reference) targetRoute = 'reference/' + reference.slug;
  else if (!path || path === 'README.md') targetRoute = '';

  if (targetRoute !== undefined) {
    // Starlight also serves English sources at Chinese URLs. Pin links to the source language.
    const original = route === targetRoute && path.endsWith('.md');
    // A fragment written in ASCII names a heading of the English text: translated headings have other anchors.
    const englishSection = targetRoute !== factsRoute && !path.endsWith('.zh.md') &&
      target.hash.length > 1 && /^[\x00-\x7f]*$/.test(decodeURIComponent(target.hash));
    const targetChinese = path.endsWith('.zh.md') || (reference && !reference.en) ||
      (chinese && !original && !englishSection);
    if (targetRoute === factsRoute) {
      return factsLink(target.hash, targetChinese, missingFacts, { search: target.search });
    }
    return pageLink(targetRoute, targetChinese) + target.search + target.hash;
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
    const id = match[0];
    const url = factUrl(id);
    if (!url) continue;
    if (start < match.index) parts.push({ type: node.type, value: node.value.slice(start, match.index) });
    parts.push({ type: 'link', url, children: [{ type: node.type, value: id }] });
    start = match.index + id.length;
  }
  if (start === 0) return [node];
  if (start < node.value.length) parts.push({ type: node.type, value: node.value.slice(start) });
  return parts;
}

function linkFactProse(node, factUrl) {
  if (!node.children || ['heading', 'link', 'linkReference'].includes(node.type)) return;
  // Inline HTML can enclose Markdown text between separate opening and closing tags.
  let literalDepth = 0;
  node.children = node.children.flatMap((child) => {
    if (child.type === 'html') {
      const tag = /^<(\/?)(?:a|pre|code)\b(?:[^<>"']|"[^"]*"|'[^']*')*>$/i.exec(child.value);
      if (tag) literalDepth = Math.max(0, literalDepth + (tag[1] ? -1 : 1));
    } else if (!literalDepth) {
      if (child.type === 'text') return factLinks(child, factUrl);
      linkFactProse(child, factUrl);
    }
    return [child];
  });
}

function rewriteMarkdown(tree, source, route, catalog) {
  const isLesson = route.startsWith('lessons/');
  const resolveUrl = (url) => resolveLink(url, source, route, catalog);
  const chinese = source.endsWith('.zh.md');
  const chineseFacts = chinese || catalog.references.get('protocol-facts')?.en === false;
  const factUrl = (id) => factsLink('#' + id, chineseFacts, catalog.missingFacts);
  const definitions = new Map();
  function indexDefinitions(node) {
    if (node.type === 'definition' && !definitions.has(node.identifier)) definitions.set(node.identifier, node.url);
    node.children?.forEach(indexDefinitions);
  }
  if (isLesson) indexDefinitions(tree);
  if (route === factsRoute) {
    linkFactProse(tree, (id) => catalog.sections.has(id) || (chinese && catalog.translated.has(id))
      ? '#' + id.toLowerCase() : undefined);
  }

  function citationTarget(authoredUrl) {
    // Resolve the document first: two IDs in the same citation can need different languages.
    const href = resolveUrl((authoredUrl ?? '').split('#')[0]);
    const path = href.split('?')[0];
    const targetChinese = path === pageLink(factsRoute, true);
    if (!targetChinese && path !== pageLink(factsRoute, false)) return factUrl;
    return (id) => factsLink('#' + id, targetChinese, catalog.missingFacts, { search: href.slice(path.length) });
  }

  function rewrite(node) {
    const authoredUrl = node.url;
    if ('url' in node) node.url = resolveUrl(node.url);
    if (node.type === 'html') node.value = rewriteHtml(node.value, resolveUrl);
    if (node.type === 'link' || node.type === 'linkReference') {
      // An image inside a link still has a source of its own.
      for (const child of node.children) {
        if (child.type === 'image') child.url = resolveUrl(child.url);
      }
      const label = toString(node, { includeImageAlt: false });
      if (isLesson && /\bPF-\d+\b/.test(label)) {
        const labelUrl = citationTarget(authoredUrl ?? definitions.get(node.identifier));
        if (/^PF-\d+$/.test(label)) return [{ type: 'link', url: labelUrl(label), children: node.children }];
        // Split grouped citations without nesting one link inside another.
        const parts = factLinks({ type: 'text', value: label }, labelUrl);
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

function factSections(tree, fragments = new Set()) {
  const slugger = new GithubSlugger();
  const sections = new Map();
  let section = { title: 'Ethereum mainnet', fragment: 'ethereum-mainnet' };
  for (const node of tree.children) {
    if (node.type !== 'heading' || node.depth === 1) continue;
    const title = toString(node, { includeHtml: false }).trim();
    const id = node.depth === 3 && /^PF-\d+\b/.exec(title);
    if (id) {
      sections.set(id[0], section);
      fragments.add(id[0].toLowerCase());
      fragments.add(section.fragment);
    } else {
      const fragment = slugger.slug(title);
      fragments.add(fragment);
      if (node.depth === 2) section = { title, fragment, heading: node };
    }
  }
  return sections;
}

function addSectionAliases(tree, englishSections) {
  const fragments = new Set();
  const translatedSections = factSections(tree, fragments);
  for (const [id, { heading }] of translatedSections) {
    const source = englishSections.get(id)?.fragment;
    if (!heading || !source || fragments.has(source)) continue;
    // Existing lesson links can use the English section name in either locale.
    heading.children.unshift({ type: 'html', value: '<span id="' + source + '"></span>' });
    fragments.add(source);
  }
}

function lessonDetails(tree, sections) {
  const venues = new Set();
  let hasFigures = false;
  function inspect(node) {
    if (node.type === 'image' || node.type === 'imageReference' ||
      (node.type === 'html' && /<img\b/i.test(node.value))) hasFigures = true;
    if (sections && (node.type === 'text' || node.type === 'inlineCode')) {
      for (const [id] of node.value.matchAll(/\bPF-\d+\b/g)) {
        // Lessons use Multicall3 (PF-22) on several chains to batch reads.
        if (id !== 'PF-22') venues.add(sections.get(id)?.title);
      }
    }
    node.children?.forEach(inspect);
  }
  inspect(tree);
  if (!sections) return { hasFigures };
  const sectionOrder = [...new Set(Array.from(sections.values(), (section) => section.title))];
  const group = venues.has(undefined) ? [] : sectionOrder.filter((venue) => venues.has(venue));
  return { group, hasFigures };
}

function runNeeds(tree, files) {
  const start = tree.children.findIndex((node) => node.type === 'heading' && node.depth === 2 && /^run it$/i.test(toString(node)));
  const instructions = [];
  if (start >= 0) {
    for (const node of tree.children.slice(start + 1)) {
      if (node.type === 'heading' && node.depth <= 2) break;
      instructions.push(toString(node));
    }
  }
  const run = instructions.join('\n');
  const needs = [];
  if (/\bpython(?:3(?:\.\d+)*)?\b/i.test(run)) needs.push('Python');
  if (/\b(?:foundry|forge|anvil)\b/i.test(run)) needs.push('Foundry');
  if (needs.length) return needs;
  if (files.some((name) => name.endsWith('.py'))) needs.push('Python');
  if (files.includes('foundry.toml')) needs.push('Foundry');
  return needs;
}

function publishPage(root, source, route, order, catalog, files) {
  const tree = markdown.parse(readFileSync(join(root, source), 'utf8'));
  const details = route.startsWith('lessons/') && lessonDetails(tree, files && catalog.sections);
  const needs = files && runNeeds(tree, files);
  const index = tree.children.findIndex((node) => node.type === 'heading' && node.depth === 1);
  if (index < 0) throw new Error(source + ' needs an H1 for its page title.');
  const [heading] = tree.children.splice(index, 1);
  const title = toString(heading);
  const intro = tree.children.slice(index).find((node) => node.type === 'paragraph');
  const summary = intro ? toString(intro).replace(/\s+/g, ' ').trim() : '';
  const locale = source.endsWith('.zh.md') ? 'zh-cn' : '';
  if (locale && route === factsRoute) {
    addSectionAliases(tree, catalog.sections);
    if (catalog.missingFacts.size) {
      const entries = Array.from(catalog.missingFacts, (id) => '- [' + id + '](#' + id.toLowerCase() + ')');
      tree.children.push(...markdown.parse('## 仅有英文的条目\n\n' + entries.join('\n')).children);
    }
  }
  const slug = route.slice('reference/'.length);
  const reference = route.startsWith('reference/') && Object.hasOwn(referenceMetadata, slug) && referenceMetadata[slug];
  const description = reference ? reference[locale ? 'zh' : 'en'][1] : shortDescription(summary || title, locale || 'en');
  rewriteMarkdown(tree, source, route, catalog);
  const frontmatter = [
    '---',
    'title: ' + JSON.stringify(title),
    'description: ' + JSON.stringify(description),
    'editUrl: ' + JSON.stringify(repoUrl + '/edit/main/' + source.split('/').map(encodeURIComponent).join('/')),
    ...(route === factsRoute ? ['tableOfContents: false'] : []),
    ...(route === 'reference/literature' ? ['tableOfContents:', '  maxHeadingLevel: 2'] : []),
    'sidebar:',
    '  order: ' + order,
    '---',
    '',
  ].join('\n');
  write(join(root, 'site/src/content/docs', locale, route + '.md'), frontmatter + markdown.stringify(tree));
  return { title, summary, ...details, ...(needs && { needs }) };
}

function shortDescription(text, locale) {
  if (text.length <= 180) return text;
  let excerpt = '';
  for (const { segment } of new Intl.Segmenter(locale, { granularity: 'sentence' }).segment(text)) {
    if ((excerpt + segment).trimEnd().length > 180) break;
    excerpt += segment;
  }
  if (excerpt.trim()) return excerpt.trim();
  for (const { segment } of new Intl.Segmenter(locale, { granularity: 'word' }).segment(text)) {
    if ((excerpt + segment).length > 179) break;
    excerpt += segment;
  }
  return excerpt.trimEnd() + '…';
}

function copyFigures(source, destination) {
  if (!stat(source)?.isDirectory()) return;
  mkdirSync(destination, { recursive: true });
  for (const entry of readdirSync(source, { withFileTypes: true })) {
    if (entry.name.startsWith('.')) continue;
    const from = join(source, entry.name);
    const to = join(destination, entry.name);
    if (entry.isDirectory()) copyFigures(from, to);
    if (!entry.isFile() || !figureExtension.test(entry.name)) continue;
    if (/\.svg$/i.test(entry.name)) {
      const svg = readFileSync(from, 'utf8');
      const root = parseFragment(svg, { sourceCodeLocationInfo: true }).childNodes.find((node) => node.tagName === 'svg');
      if (!root) throw new Error('Missing SVG root in ' + from);
      const end = root.sourceCodeLocation.endTag?.startOffset;
      write(to, end === undefined ? svg : svg.slice(0, end) + '<style>' + figureTheme + '</style>' + svg.slice(end));
    } else {
      copyFileSync(from, to);
    }
  }
}

function discoverReferences(root) {
  const files = readdirSync(join(root, 'docs'), { withFileTypes: true })
    .filter((entry) => entry.isFile() && entry.name.endsWith('.md')).map((entry) => entry.name);
  const names = [...new Set(files.map((file) => file.replace(/(?:\.zh)?\.md$/, '')))].sort();
  const order = [...new Set([...Object.keys(referenceMetadata), ...names])].filter((name) => names.includes(name));
  const references = new Map();
  const slugs = new Set();
  for (const name of order) {
    const stem = name.toLowerCase().replace(/[^\p{L}\p{N}-]+/gu, '-').replace(/^-+|-+$/g, '') || 'document';
    let slug = stem === 'index' ? 'index-page' : stem;
    for (let suffix = 2; slugs.has(slug); suffix++) slug = stem + '-' + suffix;
    slugs.add(slug);
    references.set(name, { slug, en: files.includes(name + '.md'), zh: files.includes(name + '.zh.md') });
  }
  return references;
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
  const references = discoverReferences(root);
  function readFactSections(filename) {
    const path = join(root, 'docs', filename);
    return stat(path)?.isFile() ? factSections(markdown.parse(readFileSync(path, 'utf8'))) : new Map();
  }
  const sections = readFactSections('protocol-facts.md');
  const translated = readFactSections('protocol-facts.zh.md');
  const missingFacts = new Set([...sections.keys()].filter((id) => !translated.has(id)));
  const catalog = { references, sections, translated, missingFacts };
  const directories = readdirSync(join(root, 'lessons'), { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && /^\d{2,}-.+/.test(entry.name))
    .sort((a, b) => a.name.localeCompare(b.name, 'en', { numeric: true }));
  for (const { name: slug } of directories) {
    const route = 'lessons/' + slug;
    const dir = join(root, route);
    const files = readdirSync(dir, { withFileTypes: true }).filter((entry) => entry.isFile()).map((entry) => entry.name);
    if (!files.includes('README.md')) continue;
    const number = slug.split('-')[0];
    const { needs, group, ...en } = publishPage(root, route + '/README.md', route, Number(number), catalog, files);
    const lesson = { slug, number, group, needs, en };
    if (files.includes('README.zh.md')) lesson.zh = publishPage(root, route + '/README.zh.md', route, Number(number), catalog);
    course.lessons.push(lesson);
    copyFigures(join(dir, 'figures'), join(figures, slug));
  }
  for (const [name, { slug, en, zh }] of references) {
    const reference = { slug };
    for (const [locale, suffix, exists] of [['en', '.md', en], ['zh', '.zh.md', zh]]) {
      if (!exists) continue;
      const source = 'docs/' + name + suffix;
      const { title } = publishPage(root, source, 'reference/' + slug, course.references.length, catalog);
      reference[locale] = { title };
    }
    course.references.push(reference);
  }
  write(join(root, 'site/src/generated/course.json'), JSON.stringify(course, null, 2) + '\n');
  return course;
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  const { lessons, references } = sync();
  console.log('Synced course. Lessons: %d. References: %d.', lessons.length, references.length);
}
