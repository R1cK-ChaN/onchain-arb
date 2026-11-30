import { fileURLToPath } from 'node:url';
import sharp from 'sharp';
import { siteUrl } from '../settings.mjs';

const figureBase = new URL('figures/', siteUrl);
const publicFigures = new URL('../public/figures/', import.meta.url);

export function figureImages() {
  return async (tree) => {
    const images = [];
    function visit(node) {
      if (node.tagName === 'img') images.push(node.properties);
      node.children?.forEach(visit);
    }
    visit(tree);
    for (const image of images) {
      const url = new URL(image.src, siteUrl);
      if (!url.href.startsWith(figureBase.href)) continue;
      image.loading = 'lazy';
      image.decoding = 'async';
      // The copied SVGs have intrinsic dimensions or a viewBox. Reserve their space before loading.
      if (!url.pathname.endsWith('.svg') || image.width || image.height) continue;
      const relative = url.pathname.slice(figureBase.pathname.length);
      const { width, height } = await sharp(fileURLToPath(new URL(relative, publicFigures))).metadata();
      image.width = width;
      image.height = height;
    }
  };
}
