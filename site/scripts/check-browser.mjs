import assert from 'node:assert/strict';
import { mkdirSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { preview } from 'astro';
import { chromium } from 'playwright-core';
import sharp from 'sharp';
import { siteUrl } from '../settings.mjs';
import { checkKeyboard, checkLayout, checkReader } from './browser-reader.mjs';

const filter = process.argv[2];
const figuresOnly = filter === 'figures';
const files = readdirSync('dist', { recursive: true }).filter((name) => name.endsWith('.html'));
const pages = files.filter((name) => figuresOnly
  ? /<img\b[^>]*src="[^"]*\/figures\/[^"]+\.svg"/.test(readFileSync(join('dist', name), 'utf8'))
  : !filter || new RegExp(filter).test(name));
assert.ok(pages.length, 'No built pages matched');
const shots = process.env.BROWSER_SHOTS;
const axeScript = fileURLToPath(import.meta.resolve('axe-core/axe.min.js'));
if (shots) mkdirSync(shots, { recursive: true });
const course = JSON.parse(readFileSync('src/generated/course.json', 'utf8'));

async function checkFigure(image, theme, shotName) {
  await image.scrollIntoViewIfNeeded();
  await image.evaluate((element) => element.decode());
  const { alt, fits, ink, paper } = await image.evaluate((element) => {
    const rect = element.getBoundingClientRect();
    return {
      alt: element.alt,
      fits: element.naturalWidth > 0 && rect.width > 0 && rect.left >= 0 && rect.right <= innerWidth,
      ink: getComputedStyle(element).color,
      paper: getComputedStyle(document.body).backgroundColor,
    };
  });
  assert.ok(alt.trim() && fits, 'Figure needs an accessible name and must fit the viewport');
  const png = await image.screenshot({ path: shots && join(shots, shotName + '-figure.png') });
  const { data, info } = await sharp(png).removeAlpha().raw().toBuffer({ resolveWithObject: true });
  for (const color of [ink, paper]) {
    const rgb = color.match(/\d+/g).map(Number);
    let matches = 0;
    for (let index = 0; index < data.length; index += info.channels) {
      if (rgb.every((value, offset) => value === data[index + offset])) matches++;
    }
    assert.ok(matches > 10, `${shotName} lacks ${theme} ${color} pixels`);
  }
}

const server = await preview({ logLevel: 'error', server: { host: '127.0.0.1', port: 0 } });
const local = `http://127.0.0.1:${server.port}${siteUrl.pathname}`;
let browser;
try {
  const card = await sharp('dist/social-card.png').metadata();
  assert.deepEqual([card.format, card.width, card.height], ['png', 1200, 630]);
  const robots = await (await fetch(local + 'robots.txt')).text();
  assert.ok(robots.includes('Sitemap: ' + siteUrl + 'sitemap-index.xml'));
  const sitemap = await (await fetch(local + 'sitemap-0.xml')).text();
  for (const file of files.filter((name) => name !== '404.html')) {
    assert.ok(sitemap.includes(`<loc>${siteUrl}${file.replace(/index\.html$/, '')}</loc>`), `Sitemap omits ${file}`);
  }
  browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
  let loads = 0;
  let figures = 0;
  let audits = 0;
  const violations = new Map();
  const externalRequests = new Set();
  for (const theme of ['light', 'dark']) {
    const context = await browser.newContext({ colorScheme: theme === 'dark' ? 'light' : 'dark', reducedMotion: 'reduce' });
    context.on('request', (request) => {
      const url = new URL(request.url());
      if (/^https?:$/.test(url.protocol) && url.origin !== new URL(local).origin) externalRequests.add(url.origin);
    });
    await context.addInitScript((selected) => localStorage.setItem('starlight-theme', selected), theme);
    const page = await context.newPage();
    for (const width of figuresOnly ? [320] : [320, 390, 768, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      for (const file of pages) {
        const route = file.replace(/index\.html$/, '');
        const shotName = `${file.replaceAll('/', '_')}-${width}-${theme}`;
        try {
          const response = await page.goto(local + route);
          assert.ok(response.ok() || (file.endsWith('404.html') && response.status() === 404));
          await page.evaluate(() => document.fonts.ready);
          assert.equal(await page.locator('html').getAttribute('data-theme'), theme);
          assert.ok(await page.title());
          assert.ok(await page.locator('meta[name="description"]').getAttribute('content'));
          assert.equal(await page.locator('meta[property="og:image"]').getAttribute('content'), new URL('social-card.png', siteUrl).href);
          await checkReader(page, file, course);
          await checkLayout(page);
          assert.ok(await page.evaluate(() => {
            const assets = [...document.querySelectorAll('link[rel="stylesheet"], script[src]')]
              .map((asset) => asset.href || asset.src);
            const has = (name) => assets.some((url) => url.includes('/_astro/' + name + '.'));
            return has('home') === !!document.querySelector('.course-hero') &&
              has('tables') === !!document.querySelector('.table-scroll') &&
              has('scroll-code') === !!document.querySelector('.sl-markdown-content :is(code, pre)') &&
              (!!document.querySelector('#starlight__sidebar') ||
                ![...document.scripts].some((script) => script.textContent.includes('sl-sidebar-state'))) &&
              !performance.getEntriesByType('resource').some(({ name }) => name.includes('/pagefind/')) &&
              [...document.querySelectorAll('.sl-markdown-content img[src*="/figures/"][src$=".svg"]')].every((img) =>
                img.loading === 'lazy' && img.decoding === 'async' && Number(img.getAttribute('width')) > 0 &&
                Number(img.getAttribute('height')) > 0);
          }), 'Reader assets must match the content on this page');
          if (width === 320) {
            for (const image of await page.locator('.sl-markdown-content img[src*="/figures/"][src$=".svg"]').all()) {
              await checkFigure(image, theme, shotName);
              figures++;
            }
          }
          if (shots && !figuresOnly) await page.screenshot({ path: join(shots, shotName + '.png') });
          if (!figuresOnly && [320, 1280].includes(width)) {
            await page.waitForFunction(() => [...document.querySelectorAll('.expressive-code pre')]
              .every((block) => block.scrollWidth <= block.clientWidth || block.tabIndex === 0));
            await page.addScriptTag({ path: axeScript });
            const findings = await page.evaluate(async () => {
              const { violations } = await window.axe.run({
                runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'best-practice'] },
                resultTypes: ['violations'],
              });
              return violations.map(({ id, nodes }) => [id, nodes.slice(0, 2).map(({ target, failureSummary }) => [target, failureSummary])]);
            });
            for (const [rule, examples] of findings) {
              const key = `${rule} (${theme})`;
              if (!violations.has(key)) violations.set(key, { file, width, examples });
            }
            audits++;
          }
          loads++;
        } catch (error) {
          throw new Error(`${shotName}: ${error.message}`, { cause: error });
        }
      }
    }
    if (pages.includes('404.html')) {
      for (const locale of ['', 'zh-cn/']) {
        const missing = await page.goto(local + locale + 'missing/deep/path/');
        assert.equal(missing.status(), 404);
        assert.ok(await page.getByRole('link', { name: '浏览中文课程目录' }).isVisible());
      }
    }
    const census = course.lessons.find((lesson) => lesson.slug === '09-long-tail-census');
    if (census?.zh && pages.includes(`lessons/${census.slug}/index.html`)) {
      for (const locale of ['', 'zh-cn/']) await checkKeyboard(page, local, theme, locale, census.slug);
    }
    await context.close();
  }
  console.log(`${pages.length} pages, ${loads} viewport/theme checks, ${figures} figure checks, ${audits} axe audits.`);
  assert.equal(violations.size, 0, JSON.stringify(Object.fromEntries(violations), null, 2));
  assert.deepEqual([...externalRequests], [], 'Pages requested an external resource');
} finally {
  await browser?.close();
  await server.stop();
}
