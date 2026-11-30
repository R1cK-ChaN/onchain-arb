import assert from 'node:assert/strict';
import { siteUrl } from '../settings.mjs';

export async function checkReader(page, file, course) {
  const zh = file.startsWith('zh-cn/');
  const home = siteUrl.pathname + (zh ? 'zh-cn/' : '');
  if (file === '404.html') {
    assert.equal(await page.locator('link[rel="canonical"]').count(), 0);
    assert.equal(await page.locator('meta[name="robots"]').getAttribute('content'), 'noindex');
    for (const locale of ['', 'zh-cn/']) {
      assert.equal(await page.locator(`main a[href="${siteUrl.pathname}${locale}#lessons"]`).count(), 1);
    }
  } else if (file.includes('lessons/')) {
    const slug = file.split('lessons/')[1].split('/')[0];
    const index = course.lessons.findIndex((entry) => entry.slug === slug);
    const lesson = course.lessons[index];
    const header = page.locator('.lesson-details');
    assert.equal(await header.locator('strong').textContent(), lesson.needs.join(' + ') || (zh ? '无' : 'None'));
    assert.equal(await header.locator(`a[href$="/tree/main/lessons/${slug}"]`).count(), 1);
    for (const [rel, neighbor] of [['prev', course.lessons[index - 1]], ['next', course.lessons[index + 1]]]) {
      const link = header.locator(`[rel="${rel}"]`);
      if (neighbor) assert.equal(await link.getAttribute('href'), `${home}lessons/${neighbor.slug}/`);
      else assert.equal(await link.count(), 0);
    }
    assert.equal(await header.locator('[hreflang]').count(), Number(zh || !!lesson.zh));
  } else if (file.includes('reference/')) {
    const references = course.references.filter((entry) => zh || entry.en);
    const links = page.locator('#starlight__sidebar a[href*="/reference/"]');
    assert.deepEqual(await links.evaluateAll((anchors) => anchors.map((a) => decodeURIComponent(a.pathname.split('/').at(-2)))),
      references.map((ref) => ref.slug), 'Reference sidebar order');
    for (const reference of references) {
      const link = page.locator(`#starlight__sidebar a[href$="/reference/${reference.slug}/"]`);
      assert.equal(await link.count(), 1);
      if (zh && !reference.zh) assert.match(await link.textContent(), /英文/);
    }
    if (file.includes('/protocol-facts/')) {
      const article = page.locator('.sl-markdown-content');
      const sections = await article.locator('h2').evaluateAll((items) => items.map((h) => h.id));
      assert.deepEqual(await article.locator('.fact-index a').evaluateAll((items) =>
        items.map((a) => decodeURIComponent(a.hash.slice(1)))), sections);
      assert.ok(await article.locator('h3').evaluateAll((items) => items.every((heading) => {
        const id = /^PF-\d+\b/.exec(heading.textContent.trim())?.[0];
        return !id || heading.id === id.toLowerCase();
      })), 'Fact number must match its permanent fragment');
    }
    if (file.includes('/glossary/')) {
      assert.ok(await page.locator('.sl-markdown-content h2').evaluateAll((terms) => {
        const fragments = new Set([...document.querySelectorAll('a.sl-anchor-link')].map((link) => decodeURIComponent(link.hash)));
        return terms.length > 0 && terms.every(({ id }) => id && fragments.has('#' + id));
      }), 'Glossary term missing a permalink');
    }
    if (file.includes('/literature/')) assert.ok(await page.locator('.evidence-note').count() > 0);
  } else if (file === 'index.html' || file === 'zh-cn/index.html') {
    const numbers = await page.locator('.path-row .path-number').allTextContents();
    assert.deepEqual(numbers.sort(), course.lessons.map((lesson) => lesson.number).sort());
    assert.equal(await page.locator('.path-group').count(), new Set(course.lessons.map((lesson) => JSON.stringify(lesson.group))).size);
    if (zh) assert.ok(await page.locator('.course-notes h2').evaluateAll((headings) => headings.every((heading) => {
      const range = document.createRange();
      range.selectNodeContents(heading);
      return range.getClientRects().length === 1;
    })), 'Chinese margin headings should fit on one line');
  }
}

export async function checkLayout(page) {
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Page overflows');
  assert.ok(await page.locator('.sl-markdown-content:lang(zh) p').first().evaluateAll((paragraphs) => {
    if (!paragraphs.length) return true;
    const style = getComputedStyle(paragraphs[0]);
    return parseFloat(style.lineHeight) >= parseFloat(style.fontSize) * 1.75 &&
      style.fontFamily.includes('PingFang') && style.wordBreak === 'normal';
  }), 'Chinese prose needs the local CJK stack and reading line height');
  assert.ok(await page.locator('.sl-markdown-content :not(pre) > code').evaluateAll((codes) =>
    codes.every((code) => {
      if (!/^0x[\da-f]{40,}$/i.test(code.textContent)) return true;
      const range = document.createRange();
      range.selectNodeContents(code);
      return range.getClientRects().length === 1;
    })), 'Address wraps inside code');
  assert.ok(await page.locator('.table-scroll').evaluateAll((regions) => regions.every((region) => {
    const wide = region.scrollWidth > region.clientWidth;
    region.scrollLeft = region.scrollWidth;
    const reachable = !wide || (region.tabIndex === 0 && region.scrollLeft > 0);
    region.scrollLeft = 0;
    return reachable && !!region.querySelector('th[scope]');
  })), 'Table needs headers and reachable columns');
}

async function checkFocus(page, selector) {
  const focused = page.locator(selector + ':focus-visible');
  assert.equal(await focused.count(), 1, 'Missing keyboard focus on ' + selector);
  assert.ok(await focused.evaluate((element) => {
    const style = getComputedStyle(element);
    return style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) >= 2;
  }), 'Missing focus outline on ' + selector);
}

export async function checkKeyboard(page, local, theme, locale, slug) {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto(`${local}${locale}lessons/${slug}/`);
  await page.keyboard.press('Tab');
  await checkFocus(page, '.sl-skip-link');
  await page.keyboard.press('Enter');
  assert.equal(new URL(page.url()).hash, '#_top');

  const menu = '.sl-menu-button';
  await page.locator(menu).focus();
  await checkFocus(page, menu);
  await page.keyboard.press('Enter');
  assert.ok(await page.locator('#starlight__sidebar').evaluate((sidebar) => sidebar.matches(':popover-open')));
  const selector = page.locator('starlight-theme-select select:visible');
  await selector.focus();
  await checkFocus(page, 'starlight-theme-select select');
  const otherTheme = theme === 'light' ? 'dark' : 'light';
  await selector.selectOption(otherTheme);
  assert.equal(await page.locator('html').getAttribute('data-theme'), otherTheme);
  await selector.selectOption(theme);
  const language = page.locator('starlight-lang-select select:visible');
  await language.focus();
  await checkFocus(page, 'starlight-lang-select select');
  const otherLocale = locale ? '' : 'zh-cn/';
  await language.selectOption(`${siteUrl.pathname}${otherLocale}lessons/${slug}/`);
  await page.waitForURL(`${local}${otherLocale}lessons/${slug}/#_top`);

  const wide = page.locator('.table-scroll').filter({ has: page.locator('table') });
  const index = await wide.evaluateAll((tables) => tables.findIndex((table) => table.scrollWidth > table.clientWidth));
  assert.ok(index >= 0, 'Keyboard test needs a wide table');
  const table = wide.nth(index);
  await table.focus();
  await checkFocus(page, '.table-scroll');
  await page.keyboard.press('ArrowRight');
  await page.waitForFunction(() => document.activeElement.scrollLeft > 0);

  await page.keyboard.press('Control+k');
  const dialog = page.locator('site-search dialog[open]');
  const input = dialog.getByRole('textbox');
  await input.fill('WETH');
  await dialog.locator('.pagefind-ui__result-link').first().waitFor();
  await page.keyboard.press('Escape');
  assert.equal(await dialog.count(), 0);
}
