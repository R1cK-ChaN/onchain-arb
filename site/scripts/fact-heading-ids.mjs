/** Keep a fact's fragment stable when its heading gains a description or translation. */
export function factHeadingIds() {
  return (tree, file) => {
    if (!file.path?.replaceAll('\\', '/').endsWith('/reference/protocol-facts.md')) return;

    let hasSection = false;
    for (const heading of [...tree.children]) {
      if (heading.tagName === 'h2') hasSection = true;
      if (heading.type !== 'element' || heading.tagName !== 'h3') continue;
      const match = /^PF-\d+\b/.exec(headingText(heading).trim());
      if (!match) continue;
      if (!hasSection) {
        const title = file.path.includes('/zh-cn/') ? '以太坊主网' : 'Ethereum mainnet';
        tree.children.splice(tree.children.indexOf(heading), 0, {
          type: 'element', tagName: 'h2', properties: { id: 'ethereum-mainnet' }, children: [{ type: 'text', value: title }],
        });
        hasSection = true;
      }
      heading.properties.id = match[0].toLowerCase();
    }
  };
}

function headingText(node) {
  return node.value ?? node.children.map(headingText).join('');
}
