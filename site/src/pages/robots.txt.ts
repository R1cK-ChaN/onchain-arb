import { siteUrl } from '../../settings.mjs';

export function GET() {
  const sitemap = new URL('sitemap-index.xml', siteUrl);
  return new Response(`User-agent: *\nAllow: /\nSitemap: ${sitemap}\n`, {
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  });
}
