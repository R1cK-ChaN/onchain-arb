const evidence = /\b(?:checked|derived|abstract|snippet|vendor|practitioner)\b|核对|推算|摘要|厂商|从业者/i;
const parentheses = /(\([^()\n]*\)|（[^（）\n]*）)/gu;
const identifiers = /\b(0x[\da-f]{40,}|[\da-f]{64})\b/gi;

export function proseTokens() {
  return (tree, file) => {
    const literature = file.path?.replaceAll('\\', '/').endsWith('/reference/literature.md');

    function annotate(node) {
      if (['a', 'code', 'pre'].includes(node.tagName) || !node.children) return;
      node.children = node.children.flatMap((child) => {
        if (child.type !== 'text') {
          annotate(child);
          return [child];
        }
        const parts = literature ? child.value.split(parentheses) : [child.value];
        return parts.flatMap((part) => {
          if (literature && /^[（(]/.test(part) && evidence.test(part)) {
            return [{ type: 'element', tagName: 'span', properties: { className: ['evidence-note'] }, children: [{ type: 'text', value: part }] }];
          }
          return part.split(identifiers).map((value, index) => {
            const text = { type: 'text', value };
            return index % 2 ? { type: 'element', tagName: 'code', properties: {}, children: [text] } : text;
          });
        });
      });
    }
    annotate(tree);
  };
}
