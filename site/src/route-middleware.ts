import { defineRouteMiddleware } from '@astrojs/starlight/route-data';
import course from './generated/course.json';
import { referenceLabel } from '../settings.mjs';
import factStyles from './styles/facts.css?inline';
import articleStyles from './styles/article.css?inline';
import codeStyles from './styles/code.css?inline';
import homeSheet from './styles/home.css?url&no-inline';
import lessonStyles from './styles/lesson.css?inline';
import tableSheet from './styles/tables.css?url&no-inline';
import scrollCode from './scripts/scroll-code.js?url&no-inline';

// Starlight can fall back to English, but it has no English route for a
// reference whose only source file is Chinese.
const chineseOnly = new Set(course.references
  .filter((reference) => !reference.en)
  .map((reference) => 'zh-cn/reference/' + reference.slug));

export const onRequest = defineRouteMiddleware(({ locals }) => {
  const route = locals.starlightRoute;
  const html = route.entry.rendered?.html ?? '';
  if (route.entry.data.hero) route.head.push({ tag: 'link', attrs: { rel: 'stylesheet', href: homeSheet } });
  if (route.id.includes('lessons/')) route.head.push({ tag: 'style', content: lessonStyles });
  if (html.includes('class="sl-anchor-link"')) route.head.push({ tag: 'style', content: articleStyles });
  if (html.includes('class="table-scroll"')) route.head.push({ tag: 'link', attrs: { rel: 'stylesheet', href: tableSheet } });
  if (/<(?:code|pre)\b/.test(html)) {
    route.head.push({ tag: 'style', content: codeStyles }, { tag: 'script', attrs: { type: 'module', src: scrollCode } });
  }
  if (html.includes('class="evidence-note"')) {
    route.head.push({ tag: 'style', content: '.evidence-note { color: var(--pencil); font-size: 0.9375em; }' });
  }
  if (route.id.endsWith('reference/protocol-facts')) {
    route.head.push({ tag: 'style', content: factStyles });
  }
  for (const group of route.sidebar) {
    if (group.type !== 'group') continue;
    for (const link of group.entries) {
      if (link.type !== 'link') continue;
      const ref = course.references.find(({ slug }) => decodeURI(link.href).endsWith(`/reference/${slug}/`));
      if (ref) link.label = referenceLabel(ref, route.locale === 'zh-cn');
    }
  }
  route.head.push({ tag: 'meta', attrs: { property: 'og:image:alt', content: route.locale === 'zh-cn'
    ? 'onchain-arb 课程图：本地分叉从公共链的指定区块分出。'
    : 'onchain-arb course diagram. A local fork branches from a pinned block on the public chain.' } });
  if (/^404(?:\.html)?$/.test(route.id)) {
    // Pages serves one 404.html for every missing address.
    route.head = route.head.filter(({ attrs }) =>
      !attrs?.hreflang && attrs?.rel !== 'canonical' && attrs?.property !== 'og:url');
  } else if (chineseOnly.has(route.id)) {
    route.head = route.head.filter(({ attrs }) => !attrs?.hreflang || attrs.hreflang === route.lang);
  }
});
