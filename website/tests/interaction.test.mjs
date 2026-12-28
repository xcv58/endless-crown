import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const themeSource = readFileSync(new URL('../dist/theme.js', import.meta.url), 'utf8');
const demoSource = readFileSync(new URL('../dist/demo.js', import.meta.url), 'utf8');
const key = 'endless-crown-appearance';

function events(properties = {}) {
  const listeners = {};
  return Object.assign(properties, {
    addEventListener(type, handler) { (listeners[type] ??= []).push(handler); },
    setAttribute(name, value) { (this.attributes ??= {})[name] = value; },
    async emit(type, event = {}) {
      for (const handler of listeners[type] ?? []) await handler(event);
    },
  });
}

function theme({ dark = false, saved = null, blocked = false } = {}) {
  const storage = new Map(saved === null ? [] : [[key, saved]]);
  const toggle = events({ hidden: true, dataset: {} });
  const reset = events({ hidden: true });
  const system = events({ matches: dark });
  const meta = {};
  const root = { dataset: {}, style: {} };
  let ready = false;
  const document = events({
    documentElement: root,
    querySelector: () => meta,
    querySelectorAll: (selector) => ready ? (selector === '[data-appearance]' ? [toggle] : [reset]) : [],
  });
  const window = events({ matchMedia: () => system });
  const guard = () => { if (blocked) throw new Error('Storage blocked'); };
  const localStorage = {
    getItem(k) { guard(); return storage.get(k) ?? null; },
    setItem(k, value) { guard(); storage.set(k, value); },
    removeItem(k) { guard(); storage.delete(k); },
  };
  vm.runInNewContext(themeSource, { document, window, localStorage });
  return {
    root, toggle, reset, system, storage, meta, window,
    async ready() { ready = true; await document.emit('DOMContentLoaded'); },
    async toggleTheme() { await toggle.emit('click'); },
    async followSystem() { await reset.emit('click'); },
  };
}

test('system appearance resolves before DOM readiness and follows system changes', async () => {
  const t = theme({ dark: true });
  assert.equal(t.root.dataset.theme, 'dark');
  assert.equal(t.meta.content, '#101211');
  await t.ready();
  assert.equal(t.reset.attributes['aria-disabled'], 'true');
  assert.equal(t.toggle.hidden, false);
  assert.equal(t.toggle.attributes['aria-label'], 'Switch to light mode');
  t.system.matches = false;
  await t.system.emit('change');
  assert.equal(t.root.dataset.theme, 'light');
  assert.equal(t.toggle.attributes['aria-label'], 'Switch to dark mode');
  assert.equal(t.root.style.colorScheme, 'light');
  assert.equal(t.storage.size, 0);
});

test('manual appearance survives navigation; System clears the override', async () => {
  const t = theme({ dark: true });
  await t.ready();
  await t.toggleTheme();
  assert.equal(t.storage.get(key), 'light');
  await t.system.emit('change');
  assert.equal(t.root.dataset.theme, 'light');
  const nextPage = theme({ dark: true, saved: t.storage.get(key) });
  await nextPage.ready();
  assert.equal(nextPage.toggle.attributes['aria-label'], 'Switch to dark mode');
  assert.equal(nextPage.reset.attributes['aria-disabled'], 'false');
  assert.equal(nextPage.root.dataset.theme, 'light');
  await nextPage.followSystem();
  assert.equal(nextPage.storage.has(key), false);
  assert.equal(nextPage.root.dataset.theme, 'dark');
});

test('blocked storage does not prevent switching; invalid preferences use the system', async () => {
  const t = theme({ blocked: true });
  await t.ready();
  await t.toggleTheme();
  assert.equal(t.root.dataset.theme, 'dark');
  assert.equal(t.storage.size, 0);
  assert.equal(theme({ saved: 'unexpected', dark: true }).root.dataset.theme, 'dark');
});

test('appearance synchronizes across tabs and responds to cleared storage', async () => {
  const t = theme();
  await t.ready();
  await t.window.emit('storage', { key, newValue: 'dark' });
  assert.equal(t.root.dataset.theme, 'dark');
  assert.equal(t.toggle.dataset.mode, 'dark');
  assert.equal(t.toggle.attributes['aria-label'], 'Switch to light mode');
  await t.window.emit('storage', { key: 'unrelated', newValue: 'light' });
  assert.equal(t.root.dataset.theme, 'dark');
  await t.window.emit('storage', { key: null, newValue: null });
  assert.equal(t.root.dataset.theme, 'light');
  assert.equal(t.reset.attributes['aria-disabled'], 'true');
});

function demo({ rejects = false } = {}) {
  const label = {};
  const button = events({ hidden: true, disabled: false, querySelector: () => label });
  const status = { textContent: '' };
  let calls = 0;
  const video = events({
    async play() {
      calls++;
      if (rejects) throw new Error('Playback unavailable');
      await video.emit('play');
      document.activeElement = null;
    },
    focus() { document.activeElement = video; },
  });
  const document = {
    activeElement: button,
    querySelector: (selector) => ({ '#demo-video': video, '#demo-play': button, '#demo-status': status })[selector],
  };
  vm.runInNewContext(demoSource, { document });
  return { video, button, status, label, document, calls: () => calls };
}

test('video waits for a click, preserves keyboard focus, and offers replay', async () => {
  const d = demo();
  assert.equal(d.calls(), 0);
  assert.equal(d.button.hidden, false);
  await d.button.emit('click');
  assert.equal(d.calls(), 1);
  assert.equal(d.button.hidden, true);
  assert.equal(d.document.activeElement, d.video);
  assert.equal(d.status.textContent, '');
  await d.video.emit('ended');
  assert.equal(d.button.hidden, false);
  assert.equal(d.label.textContent, 'Watch again · 27 sec');
});

test('failed playback permits retry and media errors explain the fallback', async () => {
  const d = demo({ rejects: true });
  await d.button.emit('click');
  assert.equal(d.button.hidden, false);
  assert.equal(d.button.disabled, false);
  assert.match(d.status.textContent, /could not play/);
  await d.video.emit('error');
  assert.equal(d.button.hidden, true);
  assert.match(d.status.textContent, /could not load/);
});

test('website analytics is limited to a single canonical page view per public document', async () => {
  const read = file => readFileSync(new URL('../dist/' + file, import.meta.url), 'utf8');
  const origin = 'https://crown.jenny.media';
  function load(host, pathname, href, referrer = '') {
    const window = events();
    const scripts = [];
    const document = {
      referrer,
      querySelector: () => href && { href },
      createElement: () => ({}),
      head: { appendChild: element => scripts.push(element) },
    };
    vm.runInNewContext(read('analytics.js'), { document, window, location: { origin: host, pathname } });
    return { window, scripts };
  }
  for (const path of ['/', '/privacy/']) {
    const html = read(path.slice(1) + 'index.html');
    assert.ok(html.includes('name="referrer" content="strict-origin"'));
    assert.equal(html.split('src="/analytics.js"').length, 2);
    assert.ok(html.includes('<script async src="/analytics.js"></script>'), 'Analytics must not block the menu or demo');
    const { window, scripts } = load(origin, path, origin + path);
    assert.equal(scripts.length, 0);
    await window.emit('load');
    assert.equal(scripts[0].src, '/_vercel/insights/script.js');
    const [name, filter] = window.vaq[0];
    assert.equal(name, 'beforeSend');
    assert.equal(filter({ type: 'event' }), null);
    assert.equal(filter({ type: 'pageview', url: origin + path + '?test=a#demo' }).url, origin + path);
    assert.equal(filter({ type: 'pageview' }), null);
  }
  const referral = load(origin, '/', origin + '/', 'https://jenny.media/en/apps/');
  await referral.window.emit('load');
  assert.equal(referral.scripts.length, 1);
  for (const args of [
    ['https://preview.vercel.app', '/', origin + '/'],
    [origin, '/', null],
    [origin, '/missing', origin + '/'],
    [origin, '/', origin + '/', 'https://example.org/search?q=private'],
    [origin, '/privacy/', origin + '/privacy/', 'https://example.org/list#private'],
  ]) {
    const { window, scripts } = load(...args);
    await window.emit('load');
    assert.equal(scripts.length, 0);
    assert.equal(window.vaq, undefined);
  }
  assert.doesNotMatch(read('404.html'), /analytics\.js/);
  assert.match(read('privacy/index.html'), /Vercel Web Analytics/);
  assert.ok(read('index.html').includes('href="https://jenny.media/en/apps/guides/"'));
});

test('the guide section links to both Jenny Media pairs and the two Chinese collections', () => {
  const home = readFileSync(new URL('../dist/index.html', import.meta.url), 'utf8');
  const section = home.match(/<section id="guides"[\s\S]*?<\/section>/)[0];
  const paths = [
    'zh/apps/guides/#endless-crown',
    'tw/apps/guides/#endless-crown',
    'en/apps/guides/apple-watch-digital-crown-fidget/',
    'en/apps/tools/apple-watch-fidget-finder/',
    'en/apps/guides/apple-watch-crown-haptics-not-working/',
    'en/apps/tools/apple-watch-haptics-check/',
  ];
  assert.deepEqual([...section.matchAll(/href="([^"]+)"/g)].map(match => match[1]),
    paths.map(path => 'https://jenny.media/' + path));
  assert.match(section, /Plan your Watch setup/);
  assert.match(section, /compare two effects on your Watch/);
  assert.match(section, /same speed for ten seconds per effect/);
  assert.doesNotMatch(section, /haptic finder/i);
  assert.match(section, /hreflang="zh-Hans"/);
  assert.match(section, /hreflang="zh-Hant"/);
  for (const destination of ['guides', 'demo-video', 'questions']) {
    assert.equal(home.split('id="' + destination + '"').length, 2);
  }
  assert.match(home, /<a href="#guides">/);
  assert.match(home, /Haptics Only[\s\S]*tap the screen once[\s\S]*Standard[\s\S]*Ambient/);
  assert.match(home, /My Watch → Apps/);
});

test('the settings FAQ offers an on-Watch comparison while missing taps lead to diagnostics', () => {
  const html = readFileSync(new URL('../dist/index.html', import.meta.url), 'utf8');
  const faq = html.split('id="questions"')[1];
  const answer = question => faq.split(question + '</summary>')[1].split('</details>')[0];
  const settings = answer('How do I change effects and settings?');
  assert.ok(settings.includes('href="https://jenny.media/en/apps/tools/apple-watch-fidget-finder/"'));
  assert.match(settings, /compare on your Watch/);
  assert.ok(answer('Why can’t I feel the Digital Crown?').includes('href="https://jenny.media/en/apps/tools/apple-watch-haptics-check/"'));
});
