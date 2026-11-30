import { defineRouteMiddleware } from '@astrojs/starlight/route-data';
import course from './generated/course.json';
import { referenceLabel } from '../settings.mjs';

// Starlight can fall back to English, but it has no English route for a
// reference whose only source file is Chinese.
const chineseOnly = new Set(course.references
  .filter((reference) => !reference.en)
  .map((reference) => 'zh-cn/reference/' + reference.slug));

export const onRequest = defineRouteMiddleware(({ locals }) => {
  const route = locals.starlightRoute;
  for (const group of route.sidebar) {
    if (group.type !== 'group') continue;
    for (const link of group.entries) {
      if (link.type !== 'link') continue;
      const ref = course.references.find(({ slug }) => link.href.endsWith(`/reference/${slug}/`));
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
