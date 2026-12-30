const root = document.documentElement;
const select = (query) => document.querySelector(query);
const all = (query) => document.querySelectorAll(query);
const menu = select('.menu');
const nav = select('#main-nav');

function markLocation() {
  const inDocs = /^\/(docs|reference)\//.test(location.pathname);
  for (const link of nav.querySelectorAll('a')) {
    const current = inDocs ? link.pathname === '/docs/' :
      link.pathname === location.pathname && link.hash === location.hash;
    if (current) link.setAttribute('aria-current', 'location');
    else link.removeAttribute('aria-current');
  }
}
markLocation();
window.addEventListener('hashchange', markLocation);

function closeMenu() {
  menu.setAttribute('aria-expanded', 'false');
  nav.classList.remove('open');
  menu.querySelector('use').setAttribute('href', '#menu');
}
menu.hidden = false;
menu.addEventListener('click', () => {
  if (nav.classList.contains('open')) return closeMenu();
  menu.setAttribute('aria-expanded', 'true');
  menu.querySelector('use').setAttribute('href', '#close');
  nav.classList.add('open');
  nav.querySelector('a').focus({preventScroll: true});
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && nav.classList.contains('open')) {
    closeMenu();
    menu.focus();
  }
});
document.addEventListener('click', (e) => {
  if (!menu.contains(e.target)) closeMenu();
});
select('.mast').addEventListener('focusout', (e) => {
  if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) closeMenu();
});

const steps = {
  saved: ['Saved scene', 'East Spire blocks the stairway in Meridian. Its X position is zero.'],
  review: ['Agent review', 'The proposal moves the spire to X 3. Studio shows the new layout and the operation for review.'],
  approved: ['Approved scene', 'East Spire at X 3, to the right of the steps after approval.'],
  studio: ['Studio edit', 'The Inspector shows X 4 after an additional one-metre adjustment in Studio.'],
};
const studio = select('#workbench');
const dialog = select('#viewer');
const frame = select('.viewer-frame');
const zoom = select('.zoom');
const order = Object.keys(steps);
const scrub = select('.scrub');
let step = 'saved';
let view;
let enlarged = false;

function updateImages() {
  const theme = root.dataset.skin;
  const skin = theme === 'ink' ? 'Ink' : 'Proof';
  const shot = '/assets/' + step + '-' + theme + '.webp';
  const art = '/assets/' + theme + '.webp';
  if (studio) {
    if (step === 'saved') studio.srcset = '/assets/saved-' + theme + '-small.webp 800w, ' + shot + ' 1920w';
    else studio.removeAttribute('srcset');
    studio.src = shot;
    studio.alt = steps[step][1];
    select('[data-view="studio"]').href = shot;
    select('[data-view="art"]').href = art;
    select('#frame-caption').textContent = steps[step][0];
  }
  if (!view) return;
  const isArt = view === 'art';
  scrub.hidden = isArt;
  select('#counter').textContent = (order.indexOf(step) + 1) + ' / ' + order.length;
  const image = new Image();
  if (!isArt) image.className = 'capture';
  image.alt = isArt ? 'A red-cloaked explorer faces a split sun over a valley of stone towers.' : steps[step][1];
  select('#screen-name').textContent = (isArt ? 'Split Sun' : 'Meridian') + ' / ' + skin;
  select('#screen-caption').textContent = isArt ? 'Parallax concept art · AI-assisted illustration' : 'Private Studio preview · ' + steps[step][1];
  image.addEventListener('error', () => {
    if (image.isConnected) select('#screen-caption').textContent = 'Image unavailable. ' + image.alt;
  });
  // Keep the same part of the scene in view when comparing two full-size shots.
  const left = frame.scrollLeft;
  const top = frame.scrollTop;
  image.src = isArt ? art : shot;
  frame.replaceChildren(image);
  if (enlarged) frame.scrollTo(left, top);
}

function setZoom(active, x = view === 'art' ? .71 : .5, y = .5) {
  enlarged = active;
  frame.classList.toggle('actual', enlarged);
  zoom.textContent = enlarged ? 'Fit image' : 'Actual size';
  frame.scrollLeft = frame.scrollWidth * x - frame.clientWidth / 2;
  frame.scrollTop = frame.scrollHeight * y - frame.clientHeight / 2;
}
frame.addEventListener('click', (event) => {
  const image = event.target;
  if (image.tagName !== 'IMG' || !image.naturalWidth) return;
  if (enlarged) return setZoom(false);
  // Account for letterboxing so a tap on the Inspector opens that exact detail.
  const rect = image.getBoundingClientRect();
  const scale = Math.min(rect.width / image.naturalWidth, rect.height / image.naturalHeight);
  const x = .5 + (event.clientX - rect.left - rect.width / 2) / (image.naturalWidth * scale);
  const y = .5 + (event.clientY - rect.top - rect.height / 2) / (image.naturalHeight * scale);
  if (x >= 0 && x <= 1 && y >= 0 && y <= 1) setZoom(true, x, y);
});
all('[data-view]').forEach(link => link.addEventListener('click', (event) => {
  if (!dialog.showModal || event.metaKey || event.ctrlKey || event.shiftKey) return;
  event.preventDefault();
  view = link.dataset.view;
  updateImages();
  dialog.showModal();
  setZoom(false);
}));
zoom.addEventListener('click', () => setZoom(!enlarged));
select('.dismiss').addEventListener('click', () => dialog.close());
dialog.addEventListener('close', () => {
  // A queued close event may arrive after the next image has opened.
  if (dialog.open) return;
  view = null;
  frame.replaceChildren();
});
dialog.addEventListener('click', (e) => {
  if (e.target === dialog) dialog.close();
});

function applySkin(skin) {
  root.dataset.skin = skin;
  const dark = skin === 'ink';
  select('meta[name="theme-color"]').content = dark ? '#0c0c0d' : '#f5f5f3';
  all('.skin').forEach(button => {
    button.hidden = false;
    button.title = dark ? 'Switch to Proof (light)' : 'Switch to Ink (dark)';
    button.setAttribute('aria-label', button.title);
    if (dialog.contains(button)) button.querySelector('use').setAttribute('href', dark ? '#sun' : '#moon');
  });
  all('[data-theme]').forEach(button => {
    button.setAttribute('aria-pressed', String(skin === button.dataset.theme));
  });
  updateImages();
}
all('.skin, [data-theme]').forEach(button => button.addEventListener('click', () => {
  const skin = button.dataset.theme ?? (root.dataset.skin === 'ink' ? 'proof' : 'ink');
  applySkin(skin);
  try { localStorage.setItem('parallax-skin', skin); } catch { /* Optional persistence. */ }
}));

function showStep(current) {
  step = current;
  all('[data-step]').forEach(button => {
    const active = step === button.dataset.step;
    button.setAttribute('aria-expanded', String(active));
    document.getElementById(button.getAttribute('aria-controls')).hidden = !active;
  });
  updateImages();
}
if (studio) {
  select('.skins').hidden = false;
  const move = (by) => showStep(order[(order.indexOf(step) + by + order.length) % order.length]);
  select('.previous').addEventListener('click', () => move(-1));
  select('.next').addEventListener('click', () => move(1));
  dialog.addEventListener('keydown', (event) => {
    if (view !== 'studio' || enlarged || event.altKey || event.metaKey || event.ctrlKey) return;
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    event.preventDefault();
    move(event.key === 'ArrowLeft' ? -1 : 1);
  });
  all('[data-step]').forEach(button => {
    button.addEventListener('click', () => showStep(button.dataset.step));
    button.addEventListener('keydown', (event) => {
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      const delta = {ArrowLeft:-1, ArrowUp:-1, ArrowRight:1, ArrowDown:1}[event.key];
      if (!delta) return;
      event.preventDefault();
      const index = order.indexOf(button.dataset.step);
      showStep(order[(index + delta + order.length) % order.length]);
      select('[data-step="' + step + '"]').focus({preventScroll:true});
    });
  });
  showStep(step);
}

all('[data-copy]').forEach(button => {
  const source = document.getElementById(button.dataset.copy);
  const label = button.querySelector('span');
  const action = label.textContent;
  label.setAttribute('aria-live', 'polite');
  button.hidden = false;
  let reset;
  button.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(source.textContent.replaceAll('\u00a0',' '));
      label.textContent = 'Copied';
    } catch {
      const selection = window.getSelection();
      selection.selectAllChildren(source);
      label.textContent = 'Text selected';
    }
    clearTimeout(reset);
    reset = setTimeout(() => { label.textContent = action; }, 2400);
  });
});
applySkin(root.dataset.skin);
