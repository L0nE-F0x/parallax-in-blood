'use strict';

const $ = selector => document.querySelector(selector);
function showNav(open) {
  $('header').classList.toggle('open', open);
  $('#menu').setAttribute('aria-expanded', String(open));
}
$('#menu').onclick = () => showNav(!$('header').classList.contains('open'));
$('nav').onclick = () => showNav(false);
document.addEventListener('click', e => {
  if (!e.target.closest('header')) showNav(false);
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && $('header').classList.contains('open')) {
    showNav(false);
    $('#menu').focus();
  }
});

// The still is the same camera as the loop. Keep it if autoplay is blocked.
const scenes = [['rime', 'Rime Sound'], ['rings', 'Outer rings'], ['galaxy', 'Spiral galaxy']];
const scene = $('.scene');
const ambient = $('#ambient');
const motion = $('#motion');
const viewer = $('#viewer');
let current = 0, visible = false;
let animate = !matchMedia('(prefers-reduced-motion: reduce)').matches && !navigator.connection?.saveData;

function showMotion(playing) {
  motion.setAttribute('aria-label', playing ? 'Pause scene animation' : 'Play scene animation');
  motion.querySelector('use').setAttribute('href', playing ? '#pause' : '#play');
}
function syncMotion() {
  if (current || !animate || !visible || viewer.open || document.hidden) {
    ambient.pause();
    showMotion(false);
    return;
  }
  if (!ambient.src) ambient.src = 'media/rime.mp4';
  ambient.play().catch(() => showMotion(false));
}
ambient.onplaying = () => {
  if (!current) $('.stage').classList.add('playing');
  showMotion(true);
};
motion.onclick = () => {
  animate = ambient.paused;
  syncMotion();
};
new IntersectionObserver(([entry]) => {
  visible = entry.isIntersecting;
  syncMotion();
}).observe($('.hero'));
document.addEventListener('visibilitychange', syncMotion);
function step(direction) {
  current = (current + direction + scenes.length) % scenes.length;
  const [key, label] = scenes[current];
  $('.stage').classList.remove('playing');
  $('.stage').classList.toggle('alt', current !== 0);
  scene.src = 'media/' + key + '.webp';
  $('.number b').textContent = String(current + 1).padStart(2, '0');
  $('#location').textContent = label;
  motion.hidden = current !== 0;
  syncMotion();
}
$('#prev').onclick = () => step(-1);
$('#next').onclick = () => step(1);

function bindChoices(id, onSelect) {
  const buttons = $(id).querySelectorAll('button');
  for (const button of buttons) {
    button.onclick = () => {
      for (const item of buttons) item.setAttribute('aria-pressed', String(item === button));
      onSelect(button.dataset.key, button.textContent);
    };
  }
}
bindChoices('#coasts', (key, name) => {
  for (const weather of ['clear', 'storm']) {
    const img = $('#' + weather);
    img.alt = name + (weather === 'clear' ? ' in clear weather' : ' in a storm');
    img.src = 'media/' + key + '-' + weather + '.webp';
  }
});
$('#weather').oninput = e => {
  const split = e.target.value + '%';
  $('#comparison').style.setProperty('--split', split);
  e.target.setAttribute('aria-valuetext', split + ' clear');
};

const views = {
  editor: [$('#ui').alt, $('#caption').textContent],
  'site-check': ['Site check outlines a chandlery and its entrance in Rime Sound', 'Press I to check the ground. The solid line marks the building and the dashed line shows the approach. Agents can run the same test with project_audit_site.'],
  'agent-saved': ['Quay before the proposed edit', 'Start with the saved scene. The agent’s proposal has its own preview.'],
  'agent-proposed': ['A taller lookout above Quay', 'The scenery agent proposes raising the lookout above the rooftops.'],
  'agent-difference': ['Pixels changed by the lookout highlighted in orange', 'Compare both frames from the same camera before approving or rejecting the change.']
};
bindChoices('#tools', key => {
  $('#ui').src = 'media/' + key + '.webp';
  [$('#ui').alt, $('#caption').textContent] = views[key];
});

const movie = $('#movie');
const large = $('#large');
function openViewer(video) {
  movie.hidden = !video;
  large.hidden = video;
  if (video) {
    $('#description').textContent = 'Tempest · Automated playthrough · Contains lightning';
    if (!movie.src) movie.src = 'media/tempest.mp4';
    movie.currentTime = 0;
    movie.play().catch(() => { /* Native controls remain available. */ });
  } else {
    large.src = $('#ui').src;
    large.alt = $('#ui').alt;
    $('#description').textContent = $('#caption').textContent;
  }
  viewer.showModal();
  syncMotion();
}
for (const button of document.querySelectorAll('.watch')) button.onclick = () => openViewer(true);
$('.screen').onclick = $('#expand').onclick = () => openViewer(false);
$('#dismiss').onclick = () => viewer.close();
viewer.onclick = e => { if (e.target === viewer) viewer.close(); };
viewer.onclose = () => {
  movie.pause();
  syncMotion();
};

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
    getSelection().removeAllRanges();
    getSelection().addRange(range);
    label.textContent = 'Selected';
  }
  reset = setTimeout(() => { label.textContent = 'Copy'; }, 2500);
};
