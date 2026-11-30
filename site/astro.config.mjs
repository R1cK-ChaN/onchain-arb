import { unified } from '@astrojs/markdown-remark';
import starlight from '@astrojs/starlight';
import { defineConfig } from 'astro/config';
import { factHeadingIds } from './scripts/fact-heading-ids.mjs';
import { proseTokens } from './scripts/prose-tokens.mjs';
import { scrollableTables } from './scripts/scrollable-tables.mjs';
import { repoUrl, siteUrl } from './settings.mjs';

export default defineConfig({
  site: siteUrl.origin,
  base: siteUrl.pathname,
  trailingSlash: 'always',
  markdown: {
    processor: unified({ rehypePlugins: [factHeadingIds, scrollableTables, proseTokens] }),
  },
  integrations: [
    starlight({
      title: 'onchain-arb',
      disable404Route: true,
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
        MarkdownContent: './src/components/CourseContent.astro',
      },
    }),
  ],
});
