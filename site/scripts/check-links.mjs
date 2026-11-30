import { readdir, readFile } from 'node:fs/promises';
import path from 'node:path';
import { parse } from 'parse5';
import { siteUrl } from '../settings.mjs';

// In srcset, a URL can contain commas (notably data: URLs). Descriptors
// end at a comma, and a bare URL can end with a separator of its own.
function* imageCandidates(srcset) {
  let remaining = srcset.trim();
  while (remaining) {
    const [url] = remaining.match(/^\S+/);
    yield url.replace(/,+$/, '');
    remaining = remaining.slice(url.length);
    if (!url.endsWith(',')) remaining = remaining.replace(/^[^,]*/, '');
    remaining = remaining.replace(/^[,\s]+/, '');
  }
}

function readPage(html, pageUrl) {
  const anchors = new Set();
  const links = new Set();
  let base;

  function visit(node, languageMenu = false) {
    languageMenu ||= node.tagName === 'starlight-lang-select';
    if (node.tagName === 'meta' && node.attrs.some(({ name, value }) =>
      (name === 'property' || name === 'name') && ['og:image', 'twitter:image'].includes(value))) {
      const image = node.attrs.find(({ name }) => name === 'content');
      if (image) links.add(image.value);
    }
    for (const { name, value } of node.attrs ?? []) {
      if (name === 'id' || (name === 'name' && node.tagName === 'a')) {
        anchors.add(value);
      } else if (node.tagName === 'base' && name === 'href') {
        base ??= new URL(value, pageUrl);
      } else if (['href', 'src', 'poster'].includes(name) ||
        (languageMenu && node.tagName === 'option' && name === 'value')) {
        links.add(value);
      } else if (name === 'srcset' || name === 'imagesrcset') {
        for (const url of imageCandidates(value)) links.add(url);
      }
    }
    for (const child of node.childNodes ?? []) visit(child, languageMenu);
  }

  visit(parse(html));
  return { anchors, links, base: base ?? pageUrl };
}

function linkError(raw, base, files, pages) {
  const url = new URL(raw, base);
  if (url.origin !== siteUrl.origin) return;

  // Pages redirects a project root without its trailing slash.
  if (url.pathname === siteUrl.pathname.slice(0, -1)) url.pathname += '/';
  if (!url.pathname.startsWith(siteUrl.pathname)) return 'outside the project base';
  const route = decodeURIComponent(url.pathname.slice(siteUrl.pathname.length));
  const file = files.has(route) ? route : path.posix.join(route, 'index.html');
  if (!files.has(file)) return 'missing file';

  const fragment = decodeURIComponent(url.hash.slice(1).split(':~:')[0]);
  const target = pages.get(file);
  if (target && fragment && fragment.toLowerCase() !== 'top' && !target.anchors.has(fragment)) {
    return 'missing anchor';
  }
}

async function checkLinks(directory) {
  const entries = await readdir(directory, { recursive: true, withFileTypes: true });
  const files = new Set();
  const pages = new Map();
  for (const entry of entries) {
    if (!entry.isFile()) continue;
    const filename = path.join(entry.parentPath, entry.name);
    const file = path.relative(directory, filename).split(path.sep).join('/');
    files.add(file);
    if (file.endsWith('.html')) {
      const route = file.split('/').map(encodeURIComponent).join('/').replace(/(^|\/)index\.html$/, '$1');
      pages.set(file, readPage(await readFile(filename, 'utf8'), new URL(route, siteUrl)));
    }
  }
  if (!pages.has('index.html')) throw new Error('Missing built homepage in ' + directory);

  let broken = 0;
  for (const [file, page] of pages) {
    for (const raw of page.links) {
      let error;
      try {
        error = linkError(raw, page.base, files, pages);
      } catch {
        error = 'invalid URL';
      }
      if (error) {
        console.error(file + ' → ' + raw + ' (' + error + ')');
        broken++;
      }
    }
  }
  if (broken) throw new Error('Found ' + broken + ' broken internal references.');
  console.log('Checked internal links in ' + pages.size + ' HTML pages.');
}

try {
  await checkLinks(path.resolve(process.argv[2] ?? 'dist'));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
