import { readFile } from 'node:fs/promises';
import { unified } from '@astrojs/markdown-remark';
import starlight from '@astrojs/starlight';
import { defineConfig } from 'astro/config';
import { factHeadingIds } from './scripts/fact-heading-ids.mjs';
import { figureImages } from './scripts/figure-images.mjs';
import { headingPermalinks } from './scripts/heading-permalinks.mjs';
import { proseTokens } from './scripts/prose-tokens.mjs';
import { scrollableTables } from './scripts/scrollable-tables.mjs';
import { repoUrl, siteUrl } from './settings.mjs';

export default defineConfig({
  site: siteUrl.origin,
  base: siteUrl.pathname,
  trailingSlash: 'always',
  prefetch: false,
  vite: {
    plugins: [{
      name: 'starlight-sidebar-state',
      enforce: 'pre',
      async load(id) {
        // Starlight 0.43.2 mounts its sidebar persistence script on splash pages too.
        // Use the same render condition as the sidebar so those pages cannot reset its state.
        if (!id.endsWith('/@astrojs/starlight/dist/components/Page.astro')) return;
        const source = await readFile(id, 'utf8');
        return source.replace('<script src="../components-internals/SidebarPersistState"></script>',
          '{starlightRoute.hasSidebar && $&}');
      },
    }],
  },
  markdown: {
    processor: unified({ rehypePlugins: [factHeadingIds, scrollableTables, proseTokens, headingPermalinks, figureImages] }),
  },
  integrations: [
    starlight({
      title: 'onchain-arb',
      disable404Route: true,
      markdown: { headingLinks: false },
      head: [
        { tag: 'meta', attrs: { property: 'og:image', content: new URL('social-card.png', siteUrl).href } },
        { tag: 'meta', attrs: { property: 'og:image:width', content: '1200' } },
        { tag: 'meta', attrs: { property: 'og:image:height', content: '630' } },
      ],
      locales: {
        root: { label: 'English', lang: 'en' },
        'zh-cn': { label: '简体中文', lang: 'zh-CN' },
      },
      sidebar: [
        {
          label: 'Lessons',
          translations: { 'zh-CN': '课程' },
          items: [{ autogenerate: { directory: 'lessons' } }],
        },
        {
          label: 'Reference',
          translations: { 'zh-CN': '参考资料' },
          items: [{ autogenerate: { directory: 'reference' } }],
        },
      ],
      social: [{ icon: 'github', label: 'GitHub', href: repoUrl }],
      editLink: { baseUrl: repoUrl + '/edit/main/' },
      favicon: '/favicon.svg',
      routeMiddleware: './src/route-middleware.ts',
      customCss: ['./src/styles/course.css'],
      components: {
        LanguageSelect: './src/components/CourseLanguageSelect.astro',
        SiteTitle: './src/components/SiteTitle.astro',
        Hero: './src/components/Hero.astro',
        PageTitle: './src/components/LessonPageTitle.astro',
        Search: './src/components/CourseSearch.astro',
      },
    }),
  ],
});
