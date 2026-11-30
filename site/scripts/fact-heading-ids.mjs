/** Keep a fact's fragment stable when its heading gains a description or translation. */
export function factHeadingIds() {
  return (tree, file) => {
    if (!file.path?.replaceAll('\\', '/').endsWith('/reference/protocol-facts.md')) return;

    for (const heading of tree.children) {
      if (heading.type !== 'element' || heading.tagName !== 'h3') continue;
      const match = /^PF-\d+\b/.exec(headingText(heading).trim());
      if (match) heading.properties.id = match[0].toLowerCase();
    }
  };
}

function headingText(node) {
  return node.value ?? node.children.map(headingText).join('');
}
