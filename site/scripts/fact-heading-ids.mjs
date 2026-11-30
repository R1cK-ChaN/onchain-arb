import { rehypeHeadingIds } from '@astrojs/markdown-remark';

function link(fragment, label) {
  return {
    type: 'element', tagName: 'a', properties: { href: '#' + fragment },
    children: [{ type: 'text', value: label }],
  };
}

function linkCitations(node, factIds) {
  if (!node.children || ['a', 'pre', 'code'].includes(node.tagName) || /^h[1-6]$/.test(node.tagName)) return;
  // Inline HTML tags are still separate raw nodes at this stage of the Markdown pipeline.
  let literalDepth = 0;
  node.children = node.children.flatMap((child) => {
    if (child.type === 'raw') {
      const tag = /^<(\/?)(?:a|pre|code)\b(?:[^<>"']|"[^"]*"|'[^']*')*>$/i.exec(child.value);
      if (tag) literalDepth = Math.max(0, literalDepth + (tag[1] ? -1 : 1));
      return [child];
    }
    if (literalDepth) return [child];
    if (child.type !== 'text') {
      linkCitations(child, factIds);
      return [child];
    }
    return child.value.split(/(\bPF-\d+\b)/g).filter(Boolean).map((part) =>
      factIds.has(part) ? link(part.toLowerCase(), part) : { type: 'text', value: part });
  });
}

export function factHeadingIds() {
  return (tree, file) => {
    const path = file.path?.replaceAll('\\', '/');
    if (!path?.endsWith('/reference/protocol-facts.md')) return;
    const chinese = path.includes('/zh-cn/');
    const factIds = new Set();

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
      factIds.add(match[0]);
    }

    const sections = tree.children.filter((node) => node.tagName === 'h2');
    if (!sections.length) return;
    linkCitations(tree, factIds);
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
