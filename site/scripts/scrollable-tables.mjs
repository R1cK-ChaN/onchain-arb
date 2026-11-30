// Put overflow on a keyboard-focusable region while preserving the table grid.
export function scrollableTables() {
  return (tree, file) => {
    const label = file.path?.includes('/zh-cn/') ? '可横向滚动的表格' : 'Scrollable table';
    function wrapTables(parent) {
      parent.children?.forEach((child, index) => {
        if (child.tagName === 'table') {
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
