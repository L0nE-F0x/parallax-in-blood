'use strict';

const $ = (selector, root = document) => root.querySelector(selector);
const menu = $('#menu');
function showMenu(open) {
  $('header').classList.toggle('open', open);
  menu.setAttribute('aria-expanded', String(open));
  $('use', menu).setAttribute('href', open ? '#close' : '#menu-icon');
}
menu.onclick = () => showMenu(menu.getAttribute('aria-expanded') !== 'true');
document.addEventListener('click', e => {
  if (!menu.contains(e.target)) showMenu(false);
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && menu.getAttribute('aria-expanded') === 'true') {
    showMenu(false);
    menu.focus();
  }
});

const viewer = $('#viewer');
const large = $('#large');
function zoom() {
  const enlarged = large.classList.toggle('zoomed');
  const panel = $('.viewer-scroll');
  panel.scrollLeft = (panel.scrollWidth - panel.clientWidth) / 2;
  panel.scrollTop = (panel.scrollHeight - panel.clientHeight) / 2;
  large.setAttribute('aria-pressed', String(enlarged));
}
large.onclick = zoom;
large.setAttribute('role', 'button');
large.setAttribute('aria-label', 'Toggle actual pixel size');
large.tabIndex = 0;
large.onkeydown = e => {
  if (e.key === 'Enter' || e.key === ' ') {
    e.preventDefault();
    zoom();
  }
};
$('#dismiss').onclick = () => viewer.close();
viewer.onclick = event => {
  if (event.target === viewer) viewer.close();
};

const views = {
  workbench: [$('#ui').alt, $('#workbench .caption').textContent],
  hub: ['Project Hub with a library on the left and a live scene preview on the right.',
        'Create a project, open a local folder or explore the built-in Harbor scene.'],
  approach: ['Site check outlines the boathouse and the entrance blocked by the chandlery.',
             'The boathouse sits on dry ground, but building #4 blocks its approach. Press I to check a site.'],
  'agent-saved': ['Saved lookout in the Workbench agent review panel.', 'The saved scene before the edit.'],
  'agent-proposed': ['The proposed lookout stands taller in the same scene.', 'The proposed scene with the taller lookout.'],
  'agent-difference': ['The agent review panel highlights the changed pixels in orange.',
                       'The difference view highlights the taller lookout and its reflection. Press F4 to review a proposal.']
};

for (const gallery of document.querySelectorAll('[data-gallery]')) {
  const options = Array.from(gallery.querySelectorAll('[data-view]'));
  const shot = $('.screen img', gallery);
  const caption = $('.caption', gallery);
  const current = () => options.find(b => b.getAttribute('aria-pressed') === 'true');
  const preview = () => {
    $('#description').textContent = current().textContent + '   /   Parallax';
    large.classList.remove('zoomed');
    large.setAttribute('aria-pressed', 'false');
    large.src = shot.src;
    large.alt = shot.alt;
  };
  function select(button) {
    const key = button.dataset.view;
    options.forEach(b => b.setAttribute('aria-pressed', String(b === button)));
    shot.src = 'media/' + key + '.webp';
    [shot.alt, caption.textContent] = views[key];
  }
  function navigate(event, expanded) {
    const dir = {'ArrowLeft': -1, 'ArrowRight': 1}[event.key];
    if (!dir || (expanded && large.classList.contains('zoomed'))) return;
    event.preventDefault();
    const next = options[(options.indexOf(current()) + dir + options.length) % options.length];
    select(next);
    if (expanded) preview();
    else next.focus();
  }
  options.forEach(button => {
    button.onclick = () => select(button);
    button.onkeydown = event => navigate(event, false);
  });
  $('.screen', gallery).onclick = $('.expand', gallery).onclick = () => {
    preview();
    viewer.onkeydown = event => navigate(event, true);
    viewer.showModal();
  };
}
// Load a matched pair before displaying either side. A late response may
// never replace the camera picked by a more recent click.
let request = 0;
const cameras = [...document.querySelectorAll('[data-camera]')];
const statusText = $('.cam-status');
async function selectCamera(button) {
  const ticket = ++request;
  const key = button.dataset.camera;
  const pair = [100, 0].map(amount => {
    const image = new Image();
    image.src = 'media/north-' + key + '-' + amount + '.webp';
    return image;
  });
  statusText.textContent = 'Loading ' + key + ' view…';
  try {
    await Promise.all(pair.map(image => image.decode()));
    if (ticket !== request) return;
    document.querySelectorAll('.weather img').forEach((img, i) => {
      img.src = pair[i].src;
      img.alt = 'Northpoint, ' + key + ' camera in ' + (i ? 'clear weather' : 'rain');
    });
    cameras.forEach(b => b.setAttribute('aria-pressed', String(b === button)));
    statusText.textContent = 'Cape Aster / ' + button.firstChild.textContent.trim();
  } catch {
    if (ticket === request) statusText.textContent = 'Camera unavailable. Try again.';
  }
}
cameras.forEach((button, i) => {
  button.onclick = () => selectCamera(button);
  button.onkeydown = event => {
    if (!['ArrowLeft','ArrowRight'].includes(event.key)) return;
    event.preventDefault();
    const next = cameras[(i + (event.key === 'ArrowRight' ? 1 : -1) + cameras.length) % cameras.length];
    next.focus();
    selectCamera(next);
  };
});

const weather = $('#weather');
weather.oninput = () => {
  $('.weather').style.setProperty('--pos', weather.value + '%');
  weather.setAttribute('aria-valuetext', weather.value + '% clear');
};
weather.oninput();
let reset;
$('#copy').onclick = async () => {
  const commands = $('#commands');
  const label = $('#copy span');
  clearTimeout(reset);
  try {
    await navigator.clipboard.writeText(commands.textContent);
    label.textContent = 'Copied';
  } catch {
    const range = document.createRange();
    range.selectNodeContents(commands);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    label.textContent = 'Selected for copying';
  }
  reset = setTimeout(() => { label.textContent = 'Copy commands'; }, 2500);
};
