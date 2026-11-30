import { rehypeHeadingIds } from '@astrojs/markdown-remark';

export function headingPermalinks() {
  return (tree, file) => {
    const path = file.path?.replaceAll('\\', '/');
    if (!/\/(lessons|reference)\/[^/]+\.md$/.test(path)) return;
    const chinese = path.includes('/zh-cn/');
    rehypeHeadingIds()(tree, file);
    const labels = new Map(file.data.astro.headings.map(({ slug, text }) => [slug, text]));

    function attach(parent) {
      parent.children?.forEach((node, index) => {
        if (!/^h[1-6]$/.test(node.tagName)) {
          attach(node);
          return;
        }
        const id = node.properties.id;
        const title = labels.get(id);
        parent.children[index] = {
          type: 'element', tagName: 'div', properties: { className: ['sl-heading-wrapper'] },
          children: [node, {
            type: 'element', tagName: 'a',
            properties: { className: ['sl-anchor-link'], href: '#' + id, ariaLabel: chinese ? '链接到“' + title + '”' : 'Link to ' + title },
            children: [{ type: 'text', value: '#' }],
          }],
        };
      });
    }
    attach(tree);
  };
}
