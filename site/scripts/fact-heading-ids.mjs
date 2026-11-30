import { rehypeHeadingIds } from '@astrojs/markdown-remark';

function link(fragment, label) {
  return {
    type: 'element', tagName: 'a', properties: { href: '#' + fragment },
    children: [{ type: 'text', value: label }],
  };
}

export function factHeadingIds() {
  return (tree, file) => {
    const path = file.path?.replaceAll('\\', '/');
    if (!path?.endsWith('/reference/protocol-facts.md')) return;
    const chinese = path.includes('/zh-cn/');

    let hasSection = false;
    for (const heading of [...tree.children]) {
      if (heading.tagName === 'h2') hasSection = true;
      if (heading.type !== 'element' || heading.tagName !== 'h3') continue;
      const match = /^PF-\d+\b/.exec(headingText(heading).trim());
      if (!match) continue;
      if (!hasSection) {
        const title = chinese ? '以太坊主网' : 'Ethereum mainnet';
        tree.children.splice(tree.children.indexOf(heading), 0, {
          type: 'element', tagName: 'h2', properties: { id: 'ethereum-mainnet' }, children: [{ type: 'text', value: title }],
        });
        hasSection = true;
      }
      heading.properties.id = match[0].toLowerCase();
    }

    const sections = tree.children.filter((node) => node.tagName === 'h2');
    if (!sections.length) return;
    // Use the same fragments as Astro's outline, including duplicate or translated titles.
    rehypeHeadingIds()(tree, file);
    tree.children.splice(tree.children.indexOf(sections[0]), 0, {
      type: 'element', tagName: 'nav',
      properties: { className: ['fact-index'], ariaLabel: chinese ? '按章节浏览' : 'Browse by section', dataPagefindIgnore: true },
      children: sections.map((heading) => link(heading.properties.id, headingText(heading))),
    });
  };
}

function headingText(node) {
  return node.type === 'text' ? node.value : (node.children ?? []).map(headingText).join('');
}
