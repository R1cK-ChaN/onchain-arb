const blocks = [...document.querySelectorAll('.sl-markdown-content pre')];
const observer = new ResizeObserver((entries) => {
  for (const { target } of entries) {
    const wide = target.scrollWidth > target.clientWidth;
    if (wide) target.setAttribute('tabindex', '0');
    else target.removeAttribute('tabindex');
    if (target.tagName === 'PRE') {
      if (wide) {
        const number = blocks.indexOf(target) + 1;
        const label = target.matches(':lang(zh)') ? `代码示例 ${number}` : `Code example ${number}`;
        target.setAttribute('role', 'region');
        target.setAttribute('aria-label', label);
      } else {
        target.removeAttribute('role');
        target.removeAttribute('aria-label');
      }
    }
  }
});
for (const block of blocks) observer.observe(block);
for (const code of document.querySelectorAll('.sl-markdown-content :not(pre) > code')) {
  if (!code.closest('table, a')) observer.observe(code);
}
