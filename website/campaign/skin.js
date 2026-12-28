// Resolve a returning visitor’s choice before the first paint.
try {
  if (localStorage.getItem('parallax-skin') === 'proof') {
    document.documentElement.dataset.skin = 'proof';
    document.querySelector('meta[name="theme-color"]').content = '#f5f5f3';
  }
} catch { /* Storage may be blocked. The control still works for the page. */ }
document.documentElement.classList.add('enhanced');
if (location.pathname === '/' || location.pathname === '/index.html') {
  const hero = document.createElement('link');
  hero.rel = 'preload';
  hero.as = 'image';
  hero.href = '/assets/' + document.documentElement.dataset.skin + '.webp';
  hero.fetchPriority = 'high';
  document.head.append(hero);
}
