function text(node) {
  return node.value ?? node.children.map(text).join('');
}

function applyHeaders(table) {
  const head = table.children.find((node) => node.tagName === 'thead');
  const cells = head?.children.find((node) => node.tagName === 'tr')?.children.filter((node) => node.tagName === 'th');
  if (!cells?.length) return;
  const titles = cells.map((cell) => text(cell).trim());
  const keyValue = titles.every((title) => !title) || (titles.length === 2 && !titles[1]);
  if (keyValue) {
    table.children = table.children.filter((node) => node !== head);
    if (titles[0]) table.children.unshift({ type: 'element', tagName: 'caption', properties: {}, children: cells[0].children });
  } else {
    cells.forEach((cell, index) => {
      if (titles[index]) cell.properties.scope = 'col';
      else cell.tagName = 'td';
    });
  }
  if (keyValue || !titles[0]) {
    for (const row of table.children.find((node) => node.tagName === 'tbody')?.children ?? []) {
      const key = row.children?.find((node) => node.tagName === 'td');
      if (key && text(key).trim()) {
        key.tagName = 'th';
        key.properties.scope = 'row';
      }
    }
  }
}

export function scrollableTables() {
  return (tree, file) => {
    const zh = file.path?.includes('/zh-cn/');
    let number = 0;
    let heading = '';
    function wrapTables(parent) {
      parent.children?.forEach((child, index) => {
        if (/^h[1-6]$/.test(child.tagName)) heading = text(child);
        if (child.tagName === 'table') {
          applyHeaders(child);
          number++;
          const label = [zh ? `表 ${number}` : `Table ${number}`, heading].filter(Boolean).join(' — ');
          parent.children[index] = {
            type: 'element',
            tagName: 'div',
            properties: { className: ['table-scroll'], role: 'region', tabIndex: 0, ariaLabel: label },
            children: [child],
          };
        } else {
          wrapTables(child);
        }
      });
    }
    wrapTables(tree);
  };
}
