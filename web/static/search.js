const search = document.querySelector('input[name=q]');
if (search) {
  const clear = document.querySelector('.clear');
  const sync = () => { clear.hidden = !search.value; };
  search.addEventListener('input', sync);
  clear.addEventListener('click', () => { search.value = ''; sync(); search.focus(); });
  sync();
  document.addEventListener('keydown', event => {
    if (event.key !== '/' || event.ctrlKey || event.altKey || event.metaKey ||
        /INPUT|TEXTAREA|SELECT/.test(event.target.tagName) || event.target.isContentEditable) return;
    event.preventDefault();
    search.focus();
    search.select();
  });
  const q = search.defaultValue.trim();
  if (q) {
    const terms = new Set([q, ...q.split(/\s+/)]);
    if (typeof Intl.Segmenter === 'function') {
      const words = new Intl.Segmenter('zh-CN', {granularity:'word'});
      for (const word of words.segment(q)) {
        if (word.isWordLike && word.segment.length > 1) terms.add(word.segment);
      }
    }
    const pattern = new RegExp('(' + [...terms].filter(Boolean)
      .sort((a,b) => b.length - a.length).map(v => v.replace(/[.*+?^$()|[\]\\]/g, '\\$&')).join('|') + ')', 'iu');
    for (const el of document.querySelectorAll('.title,.snippet')) {
      const node = el.firstChild;
      if (!node || node.nodeType !== Node.TEXT_NODE) continue;
      const fragment = document.createDocumentFragment();
      node.data.split(pattern).forEach((part,i) => {
        if (!part) return;
        const item = i % 2 ? document.createElement('mark') : document.createTextNode('');
        item.textContent = part;
        fragment.appendChild(item);
      });
      node.replaceWith(fragment);
    }
  }
}