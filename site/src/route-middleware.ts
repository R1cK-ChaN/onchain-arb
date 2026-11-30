import { defineRouteMiddleware } from '@astrojs/starlight/route-data';
import course from './generated/course.json';

// Starlight can fall back to English, but it has no English route for a
// reference whose only source file is Chinese.
const chineseOnly = new Set(course.references
  .filter((reference) => !reference.en)
  .map((reference) => 'zh-cn/reference/' + reference.slug));

export const onRequest = defineRouteMiddleware(({ locals }) => {
  const route = locals.starlightRoute;
  if (route.id === '404') {
    // Pages serves one 404.html for every missing address.
    route.head = route.head.filter(({ attrs }) =>
      !attrs?.hreflang && attrs?.rel !== 'canonical' && attrs?.property !== 'og:url');
  } else if (chineseOnly.has(route.id)) {
    route.head = route.head.filter(({ attrs }) => !attrs?.hreflang || attrs.hreflang === route.lang);
  }
});
