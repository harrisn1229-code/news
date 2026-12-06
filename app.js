'use strict';
/* News — follow musical artists and see their new releases.
   Plain JS, no build. Data: Deezer public API (JSONP). Sync: GitHub contents API. */

/* ======================= utils ======================= */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const now = () => Date.now();
const safeUrl = u => (/^https?:\/\//i.test(u || '') ? u : '');
const enc = encodeURIComponent;
const HOUR = 36e5, DAY = 864e5, STALE = 3 * HOUR;

const I = {
  feed: '<rect x="3.5" y="4.5" width="17" height="15" rx="3.5"/><path d="M8 9.5h8M8 14.5h5"/>',
  following: '<circle cx="9" cy="8" r="3.2"/><path d="M3.5 19c.6-3.3 2.8-5 5.5-5s4.9 1.7 5.5 5"/><path d="M16 5.2a3 3 0 010 5.6M18 14.4c1.6.7 2.6 2.3 3 4.6"/>',
  find: '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
  gear: '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>',
  refresh: '<path d="M20 11a8 8 0 10-2.3 5.7"/><path d="M20 5v6h-6"/>',
  back: '<path d="M15 5l-7 7 7 7"/>',
  close: '<path d="M6 6l12 12M18 6L6 18"/>'
};
const svg = (name, extra = '') => `<svg viewBox="0 0 24 24" aria-hidden="true" ${extra}>${I[name]}</svg>`;
const PLAY = '<svg class="ic-play" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13l11-6.5z" fill="currentColor"/></svg>';
const PAUSE = '<svg class="ic-pause" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z" fill="currentColor"/></svg>';

/* ---- dates: always local, never UTC ---- */
function parseDate(s) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s || '');
  return m && +m[1] > 1900 ? new Date(+m[1], +m[2] - 1, +m[3]) : null;
}
function today() { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), d.getDate()); }
const daysSince = d => Math.round((today() - d) / DAY);
const F = {
  md: new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric' }),
  mdy: new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric' }),
  wmd: new Intl.DateTimeFormat('en-US', { weekday: 'short', month: 'short', day: 'numeric' }),
  wmdy: new Intl.DateTimeFormat('en-US', { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' })
};
function relDate(s) {
  const d = parseDate(s); if (!d) return '';
  const n = daysSince(d), sameYear = d.getFullYear() === new Date().getFullYear();
  if (n < 0) return (sameYear ? F.wmd : F.wmdy).format(d);
  if (n === 0) return 'Today';
  if (n === 1) return 'Yesterday';
  if (n < 7) return n + ' days ago';
  return (sameYear ? F.md : F.mdy).format(d);
}
function fullDate(s) {
  const d = parseDate(s); if (!d) return '';
  return (daysSince(d) < 0 ? F.wmdy : F.mdy).format(d);
}
function ago(ts) {
  const s = Math.max(0, (now() - ts) / 1000);
  if (s < 45) return 'just now';
  if (s < 3600) return Math.round(s / 60) + ' min ago';
  if (s < 86400) return Math.round(s / 3600) + ' h ago';
  return Math.round(s / 86400) + ' d ago';
}
const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
function longDur(s) {
  const m = Math.round(s / 60);
  return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`;
}
function fans(n) {
  n = +n || 0;
  if (n >= 1e6) return (n / 1e6).toFixed(1).replace(/\.0$/, '') + 'M fans';
  if (n >= 1e3) return (n / 1e3).toFixed(n >= 1e5 ? 0 : 1).replace(/\.0$/, '') + 'K fans';
  return n + ' fans';
}
const TYPE = { album: 'Album', ep: 'EP', single: 'Single', compile: 'Compilation' };
const img = (u, cls = '') => (safeUrl(u) ? `<img ${cls ? `class="${cls}" ` : ''}src="${esc(u)}" alt="" loading="lazy" decoding="async">` : '');

/* ======================= storage ======================= */
const KEY = 'news.v1';
const DEFAULT_SYNC = { token: '', owner: 'harrisn1229-code', repo: 'news-data', path: 'data.json' };

function blank() {
  return {
    follows: [], unfollowed: {}, seen: [], cache: {}, lastRefresh: 0,
    settings: { months: 6, showCompilations: false }, settingsAt: 0,
    sync: { ...DEFAULT_SYNC }, suggest: null
  };
}
function normalize(o) {
  const b = blank(), s = { ...b, ...o };
  s.settings = { ...b.settings, ...(o.settings || {}) };
  if (![3, 6, 12].includes(+s.settings.months)) s.settings.months = 6;
  s.settings.months = +s.settings.months;
  s.sync = { ...b.sync, ...(o.sync || {}) };
  s.follows = (Array.isArray(o.follows) ? o.follows : []).filter(f => f && f.id != null)
    .map(f => ({ id: String(f.id), name: f.name || '', picture: f.picture || '', followedAt: +f.followedAt || now() }));
  s.unfollowed = {};
  Object.entries(o.unfollowed || {}).forEach(([k, v]) => { s.unfollowed[String(k)] = +v || 0; });
  s.seen = (Array.isArray(o.seen) ? o.seen : []).map(String);
  s.cache = o.cache && typeof o.cache === 'object' ? o.cache : {};
  return s;
}
function load() {
  try {
    const raw = localStorage.getItem(KEY);
    const o = raw && JSON.parse(raw);
    if (o && typeof o === 'object') return normalize(o);
  } catch (e) { /* fall through */ }
  return blank();
}
const S = load();
let seenSet = new Set(S.seen);
function save() {
  try { localStorage.setItem(KEY, JSON.stringify(S)); } catch (e) { /* storage full or blocked */ }
}
function addSeen(id) {
  id = String(id);
  if (seenSet.has(id)) return false;
  seenSet.add(id); S.seen.push(id);
  if (S.seen.length > 5000) { S.seen = S.seen.slice(-5000); seenSet = new Set(S.seen); }
  return true;
}
/* Call after any change that should reach GitHub (follows/unfollowed/seen/settings). */
function changed() { save(); scheduleSync(); }

/* ======================= Deezer (JSONP) ======================= */
let cbN = 0;
function jsonp(url, timeout = 10000) {
  return new Promise((resolve, reject) => {
    const name = '__dz' + (++cbN) + '_' + Math.random().toString(36).slice(2, 7);
    const el = document.createElement('script');
    let done = false, timer;
    const cleanup = late => {
      done = true; clearTimeout(timer); el.remove();
      if (late) window[name] = () => { delete window[name]; }; else delete window[name];
    };
    window[name] = data => { if (done) return; cleanup(); resolve(data); };
    el.onerror = () => { if (done) return; cleanup(); reject(new Error('network')); };
    timer = setTimeout(() => { if (done) return; cleanup(true); reject(new Error('timeout')); }, timeout);
    el.src = url + (url.includes('?') ? '&' : '?') + 'output=jsonp&callback=' + name;
    document.head.appendChild(el);
  });
}
/* throttle: <=4 concurrent, <=8 starts per second */
const Q = { active: 0, queue: [], last: 0, timer: 0 };
function limited(fn) { return new Promise((res, rej) => { Q.queue.push({ fn, res, rej }); pump(); }); }
function pump() {
  if (Q.active >= 4 || !Q.queue.length) return;
  const wait = Q.last + 125 - now();
  if (wait > 0) { if (!Q.timer) Q.timer = setTimeout(() => { Q.timer = 0; pump(); }, wait); return; }
  const job = Q.queue.shift();
  Q.active++; Q.last = now();
  job.fn().then(job.res, job.rej).finally(() => { Q.active--; pump(); });
  pump();
}
async function dz(path, params = {}) {
  const qs = new URLSearchParams(params).toString();
  const url = 'https://api.deezer.com' + path + (qs ? '?' + qs : '');
  for (let i = 0; ; i++) {
    const d = await limited(() => jsonp(url));
    if (d && d.error) {
      if (d.error.code === 4 && i < 3) { await sleep(2000); continue; }
      throw new Error(d.error.message || 'api error');
    }
    return d;
  }
}
const memoMap = new Map();
function memo(key, ttl, fn) {
  const hit = memoMap.get(key);
  if (hit && now() - hit.at < ttl) return hit.p;
  const p = fn();
  memoMap.set(key, { at: now(), p });
  p.catch(() => memoMap.delete(key));
  return p;
}

/* ======================= sources.music ======================= */
const artistIdx = new Map();   // id -> {id,name,picture,big,fans,link}
const albumIdx = new Map();    // id -> album with artistId/artistName
function normArtist(a) {
  const o = { id: String(a.id), name: a.name || '', picture: a.picture_medium || a.picture || '', big: a.picture_xl || a.picture_medium || '', fans: a.nb_fan || 0, link: a.link || '' };
  const prev = artistIdx.get(o.id);
  artistIdx.set(o.id, { ...prev, ...o });
  return artistIdx.get(o.id);
}
const normAlbum = a => ({ id: String(a.id), title: a.title || '', cover: a.cover_medium || a.cover || '', date: a.release_date || '', type: a.record_type || 'album', link: a.link || '' });

const sources = {
  music: {
    async searchArtists(q) { const d = await dz('/search/artist', { q, limit: 20 }); return (d.data || []).map(normArtist); },
    artist: id => memo('a' + id, 5 * 60e3, async () => normArtist(await dz('/artist/' + id))),
    async albums(id) { const d = await dz(`/artist/${id}/albums`, { limit: 100 }); return (d.data || []).map(normAlbum); },
    top: id => memo('t' + id, 5 * 60e3, async () => ((await dz(`/artist/${id}/top`, { limit: 5 })).data || [])
      .map(t => ({ id: String(t.id), title: t.title, duration: t.duration, preview: t.preview, cover: t.album && t.album.cover_medium }))),
    related: id => memo('r' + id, 5 * 60e3, async () => ((await dz(`/artist/${id}/related`, { limit: 12 })).data || []).map(normArtist)),
    album: id => memo('b' + id, 5 * 60e3, async () => {
      const d = await dz('/album/' + id);
      return {
        id: String(d.id || id), title: d.title || '', cover: d.cover_medium || d.cover_xl || '', big: d.cover_xl || d.cover_medium || '',
        label: d.label || '', date: d.release_date || '', duration: d.duration || 0, nb: d.nb_tracks || 0, type: d.record_type || 'album', link: d.link || '',
        artistId: d.artist ? String(d.artist.id) : '', artistName: d.artist ? d.artist.name : '',
        tracks: ((d.tracks && d.tracks.data) || []).map(t => ({ id: String(t.id), title: t.title, duration: t.duration, preview: t.preview }))
      };
    })
  }
};

/* ======================= follow / refresh ======================= */
const isFollowing = id => S.follows.some(f => f.id === String(id));

function toggleFollow(id) {
  id = String(id);
  if (isFollowing(id)) {
    S.follows = S.follows.filter(f => f.id !== id);
    S.unfollowed[id] = now();
    delete S.cache[id];
  } else {
    const a = artistIdx.get(id) || {};
    S.follows.push({ id, name: a.name || '', picture: a.picture || '', followedAt: now() });
    delete S.unfollowed[id];
  }
  changed();
  syncFollowButtons(id);
  if (isFollowing(id)) refreshAll(false);
  else renderCurrent();
  updateBadge();
}

async function refreshArtist(f) {
  const list = await sources.music.albums(f.id);
  const first = !S.cache[f.id];
  S.cache[f.id] = { fetchedAt: now(), albums: list };
  if (first) list.forEach(a => addSeen(a.id));    // backlog is not "new"
  if (!f.name || !f.picture) {
    try { const a = await sources.music.artist(f.id); f.name = f.name || a.name; f.picture = f.picture || a.picture; } catch (e) { /* quiet */ }
  }
}
let refreshing = null;
function refreshAll(force) {
  if (refreshing) return force ? refreshing : refreshing.then(() => refreshAll(false));
  const list = S.follows.filter(f => force || !S.cache[f.id] || now() - S.cache[f.id].fetchedAt > STALE);
  if (!list.length) return Promise.resolve();
  let done = 0, ok = 0;
  setProgress(0.04); setRefreshing(true);
  refreshing = (async () => {
    await Promise.all(list.map(async f => {
      try { await refreshArtist(f); ok++; } catch (e) { /* quiet per artist */ }
      setProgress(++done / list.length);
    }));
    if (ok) { S.lastRefresh = now(); changed(); } else toast('Offline');
    refreshing = null;
    setProgress(1); setRefreshing(false);
    renderCurrent(); updateBadge();
  })();
  return refreshing;
}

/* ======================= feed model ======================= */
function feedItems() {
  const t = today(), cutoff = new Date(t.getFullYear(), t.getMonth() - S.settings.months, t.getDate());
  const used = new Set(), out = [];
  for (const f of S.follows) {
    const c = S.cache[f.id]; if (!c) continue;
    for (const a of c.albums) {
      if (used.has(a.id)) continue;
      if (a.type === 'compile' && !S.settings.showCompilations) continue;
      const d = parseDate(a.date); if (!d || d < cutoff) continue;
      used.add(a.id);
      const item = { ...a, d, artistId: f.id, artistName: f.name };
      albumIdx.set(a.id, item);
      out.push(item);
    }
  }
  return out.sort((x, y) => y.d - x.d);
}
const unseenCount = () => feedItems().filter(a => !seenSet.has(a.id)).length;
const typeOk = (a, f) => f === 'all' || a.type === f;

/* ======================= player ======================= */
const audio = new Audio();
audio.preload = 'none';
let playKey = null;
function togglePlay(key, url) {
  if (!url) return;
  if (playKey === key) { if (audio.paused) audio.play().catch(() => {}); else audio.pause(); }
  else { playKey = key; audio.src = url; audio.play().catch(() => {}); }
  syncPlayer();
}
function stopAudio(prefix) {
  if (prefix && !(playKey || '').startsWith(prefix)) return;
  audio.pause(); playKey = null; syncPlayer();
}
function syncPlayer() {
  $$('.trk').forEach(el => {
    const on = el.dataset.pk === playKey;
    el.classList.toggle('active', on);
    el.classList.toggle('playing', on && !audio.paused);
    if (!on) el.style.setProperty('--p', '0');
  });
}
audio.addEventListener('play', syncPlayer);
audio.addEventListener('pause', syncPlayer);
audio.addEventListener('ended', () => { playKey = null; syncPlayer(); });
audio.addEventListener('timeupdate', () => {
  const p = audio.duration ? audio.currentTime / audio.duration : 0;
  $$('.trk.active').forEach(el => el.style.setProperty('--p', p.toFixed(3)));
});
const trackBtn = (pk, t, withCover) => `<button class="trk" data-act="play" data-pk="${esc(pk)}" data-url="${esc(safeUrl(t.preview))}" ${t.preview ? '' : 'disabled'} aria-label="Play ${esc(t.title)}">
  <span class="pp">${PLAY}${PAUSE}</span>${withCover ? img(t.cover, 'tc') : ''}<span class="tt">${esc(t.title)}</span><span class="dur">${t.duration ? mmss(t.duration) : ''}</span></button>`;

/* ======================= UI plumbing ======================= */
const view = $('#view'), topEl = $('#top');
let cur = null, lastTab = 'feed', idx = 0, relOpen = false;
let feedFilter = 'all', discoFilter = 'all', followSort = 'latest';
const find = { q: '', res: null, loading: false, err: false, tok: 0 };
const scrollPos = {};
let toastTimer;

function toast(msg) {
  const el = $('#toast'); el.textContent = msg; el.classList.add('on');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => el.classList.remove('on'), 3000);
}
function setProgress(p) {
  const b = $('#bar'); b.classList.add('on'); b.style.transform = `scaleX(${p})`;
  if (p >= 1) setTimeout(() => { b.classList.remove('on'); setTimeout(() => { b.style.transform = 'scaleX(0)'; }, 300); }, 250);
}
function setRefreshing(on) { const b = $('[data-act="refresh"]'); if (b) b.classList.toggle('spin', on); }
function makeSheet(sel) {
  const el = $(sel), body = $('.sbody', el), box = $('.sheet', el);
  return {
    el, body,
    get isOpen() { return el.classList.contains('open'); },
    open(html) { body.innerHTML = html; box.scrollTop = 0; el.classList.add('open'); lock(); },
    set(html) { body.innerHTML = html; },
    close() { el.classList.remove('open'); lock(); }
  };
}
function lock() { document.body.classList.toggle('lock', !!$('.sheetwrap.open')); }
const relSheet = makeSheet('#relSheet'), setSheet = makeSheet('#setSheet');
$$('.x').forEach(x => { x.innerHTML = svg('close'); });

function guard(label, fn) {
  try { fn(); } catch (e) {
    console.error(label, e);
    view.innerHTML = '<div class="empty"><span>Something went wrong.</span><button class="btn" data-act="reload">Reload</button></div>';
  }
}
const emptyHtml = (line, btn, href) => `<div class="empty"><span>${esc(line)}</span>${btn ? `<a class="btn pri" href="${href}">${esc(btn)}</a>` : ''}</div>`;
const skelRows = n => Array.from({ length: n }, () => '<div class="rel"><div class="cov sk"></div><div class="meta"><i class="sk l1"></i><i class="sk l2"></i></div></div>').join('');
const skelPeople = n => Array.from({ length: n }, () => '<div class="row"><div class="ph sk"></div><div class="meta"><i class="sk l1"></i><i class="sk l2"></i></div></div>').join('');

/* ---- tabs ---- */
const TABS = [['feed', 'Feed'], ['following', 'Following'], ['find', 'Find']];
$('#tabs .tabin').innerHTML = TABS.map(([id, label]) =>
  `<a class="tab" href="#${id}" data-tab="${id}">${svg(id)}<span>${label}</span>${id === 'feed' ? '<b class="pill" id="badge"></b>' : ''}</a>`).join('');
function activateTab(t) { $$('.tab').forEach(a => a.classList.toggle('on', a.dataset.tab === t)); }
function updateBadge() {
  const n = unseenCount(), b = $('#badge');
  if (b) b.textContent = n ? (n > 99 ? '99+' : String(n)) : '';
  try { if (navigator.setAppBadge) { n ? navigator.setAppBadge(n) : navigator.clearAppBadge(); } } catch (e) { /* unsupported */ }
}

/* ---- header ---- */
function renderTop() {
  const gear = `<button class="iconbtn" data-act="settings" aria-label="Settings">${svg('gear')}</button>`;
  let h;
  if (cur.kind === 'artist') {
    h = `<button class="iconbtn" data-act="back" aria-label="Back">${svg('back')}</button><span class="grow"></span>${gear}`;
  } else if (cur.tab === 'find') {
    h = `<input id="q" class="search" type="search" placeholder="Search artists" aria-label="Search artists" autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="search" value="${esc(find.q)}">${gear}`;
  } else if (cur.tab === 'feed') {
    h = `<h1 class="title">Music</h1>${unseenCount() ? '<button class="txtbtn" data-act="markall">Mark all seen</button>' : ''}
      <button class="iconbtn${refreshing ? ' spin' : ''}" data-act="refresh" aria-label="Refresh">${svg('refresh')}</button>${gear}`;
  } else {
    h = `<h1 class="title">Following</h1>${gear}`;
  }
  topEl.innerHTML = `<div class="topin">${h}</div>`;
}
function updateHeader() { if (cur && cur.kind === 'tab' && cur.tab === 'feed') renderTop(); }

/* ======================= Feed ======================= */
function relItem(a, grid) {
  const unseen = !seenSet.has(a.id);
  return `<a class="rel" href="#release-${esc(a.id)}" data-rel="${esc(a.id)}">
    <span class="cov">${img(a.cover)}</span>
    <span class="meta"><span class="t">${esc(a.title)}</span>${a.artistName ? `<span class="ar">${esc(a.artistName)}</span>` : ''}
    <span class="sub"><em class="badge">${esc(TYPE[a.type] || 'Release')}</em><span>${esc(relDate(a.date))}</span></span></span>
    ${unseen ? '<i class="dot" aria-label="New"></i>' : ''}</a>`;
}
function chipsHtml(scope, active) {
  return `<div class="chips" role="group">${[['all', 'All'], ['album', 'Albums'], ['ep', 'EPs'], ['single', 'Singles']]
    .map(([v, l]) => `<button class="chip${active === v ? ' on' : ''}" data-act="chip" data-scope="${scope}" data-v="${v}" aria-pressed="${active === v}">${l}</button>`).join('')}</div>`;
}
function feedHtml() {
  if (!S.follows.length) return emptyHtml('No artists yet.', 'Find artists', '#find');
  const all = feedItems();
  const missing = S.follows.some(f => !S.cache[f.id]);
  if (!all.length && (refreshing || missing)) return `<div class="chips"></div><div class="rels">${skelRows(8)}</div>`;
  const items = all.filter(a => typeOk(a, feedFilter));
  let body;
  if (!items.length) body = `<div class="empty"><span>${all.length ? 'Nothing here.' : 'No new releases.'}</span></div>`;
  else {
    const groups = [['Upcoming', []], ['This week', []], ['This month', []], ['Earlier', []]];
    items.forEach(a => { const n = daysSince(a.d); groups[n < 0 ? 0 : n < 7 ? 1 : n < 30 ? 2 : 3][1].push(a); });
    groups[0][1].reverse();   // upcoming: soonest first
    body = groups.filter(g => g[1].length).map(([name, list]) =>
      `<section><h2 class="sec">${name}</h2><div class="rels mdgrid">${list.map(relItem).join('')}</div></section>`).join('');
  }
  return chipsHtml('feed', feedFilter) + body;
}

/* ======================= Following ======================= */
function latestOf(f) {
  const c = S.cache[f.id]; if (!c) return null;
  let best = null;
  for (const a of c.albums) {
    if (a.type === 'compile' && !S.settings.showCompilations) continue;
    const d = parseDate(a.date); if (!d) continue;
    if (!best || d > best.d) best = { ...a, d };
  }
  return best;
}
function followingHtml() {
  if (!S.follows.length) return emptyHtml('No artists yet.', 'Find artists', '#find');
  const rows = S.follows.map(f => ({ f, l: latestOf(f) }));
  if (followSort === 'az') rows.sort((a, b) => (a.f.name || '~').localeCompare(b.f.name || '~', undefined, { sensitivity: 'base' }));
  else rows.sort((a, b) => (b.l ? b.l.d : 0) - (a.l ? a.l.d : 0));
  const seg = `<div class="bar2"><div class="seg" role="group">${[['latest', 'Latest'], ['az', 'A–Z']]
    .map(([v, l]) => `<button class="${followSort === v ? 'on' : ''}" data-act="sort" data-v="${v}" aria-pressed="${followSort === v}">${l}</button>`).join('')}</div></div>`;
  return seg + rows.map(({ f, l }) => `<div class="row"><a class="rowlink" href="#artist-${esc(f.id)}">
    ${f.picture ? img(f.picture, 'ph') : '<span class="ph sk"></span>'}
    <span class="meta"><span class="t">${esc(f.name || 'Artist')}</span>${l ? `<span class="ar">${esc(l.title)} · ${esc(relDate(l.date))}</span>` : ''}</span></a></div>`).join('');
}

/* ======================= Find ======================= */
const followBtn = (id, cls = '') => {
  const on = isFollowing(id);
  return `<button class="fbtn ${cls}${on ? ' on' : ''}" data-act="follow" data-follow="${esc(id)}" aria-pressed="${on}">${on ? 'Following' : 'Follow'}</button>`;
};
function syncFollowButtons(id) {
  const on = isFollowing(id);
  $$(`[data-follow="${id}"]`).forEach(b => { b.classList.toggle('on', on); b.textContent = on ? 'Following' : 'Follow'; b.setAttribute('aria-pressed', on); });
}
const artistRow = a => `<div class="row"><a class="rowlink" href="#artist-${esc(a.id)}">${img(a.picture, 'ph') || '<span class="ph"></span>'}
  <span class="meta"><span class="t">${esc(a.name)}</span><span class="ar">${esc(fans(a.fans))}</span></span></a>${followBtn(a.id)}</div>`;

let sugPromise = null;
function getSuggestions() {
  const sg = S.suggest;
  if (sg && now() - sg.at < DAY && !(sg.n === 0 && S.follows.length)) return Promise.resolve(sg.items);
  if (sugPromise) return sugPromise;
  sugPromise = (async () => {
    const counts = new Map();
    await Promise.all(S.follows.map(async f => {
      try { (await sources.music.related(f.id)).forEach(a => { const c = counts.get(a.id) || { a, n: 0 }; c.n++; counts.set(a.id, c); }); } catch (e) { /* quiet */ }
    }));
    const items = [...counts.values()].sort((x, y) => y.n - x.n || y.a.fans - x.a.fans).slice(0, 30).map(c => c.a);
    if (items.length || !S.follows.length) { S.suggest = { at: now(), n: S.follows.length, items }; save(); }
    sugPromise = null;
    return items;
  })();
  return sugPromise;
}
function renderFind() {
  const out = $('#findOut');
  if (!out || !cur || cur.tab !== 'find') return;
  const q = find.q.trim();
  if (q) {
    if (find.loading) out.innerHTML = skelPeople(6);
    else if (find.err) out.innerHTML = '<div class="empty"><span>Search failed.</span><button class="btn" data-act="retry">Retry</button></div>';
    else if (find.res && !find.res.length) out.innerHTML = '<div class="empty"><span>No results.</span></div>';
    else out.innerHTML = (find.res || []).map(artistRow).join('');
    return;
  }
  if (!S.follows.length) { out.innerHTML = ''; return; }
  out.innerHTML = skelPeople(5);
  getSuggestions().then(items => {
    if (!$('#findOut') || cur.tab !== 'find' || find.q.trim()) return;
    const list = items.filter(a => !isFollowing(a.id)).slice(0, 20);
    $('#findOut').innerHTML = list.length ? `<h2 class="sec">Suggested</h2>${list.map(artistRow).join('')}` : '';
  });
}
let searchTimer;
async function runSearch() {
  const q = find.q.trim(), tok = ++find.tok;
  if (!q) { find.res = null; find.err = false; find.loading = false; renderFind(); return; }
  find.loading = true; find.err = false; renderFind();
  try { const r = await sources.music.searchArtists(q); if (tok !== find.tok) return; find.res = r; }
  catch (e) { if (tok !== find.tok) return; find.err = true; }
  find.loading = false; renderFind();
}
document.addEventListener('input', e => {
  if (e.target.id === 'q') { find.q = e.target.value; clearTimeout(searchTimer); searchTimer = setTimeout(runSearch, 350); }
});

/* ======================= Artist page ======================= */
let artistTok = 0, artistAlbums = [];
function heroHtml(a) {
  return `<section class="ahero" id="ahero">${img(a.big || a.picture, 'abg')}${img(a.big || a.picture, 'aphoto') || '<span class="aphoto sk"></span>'}
    <div class="atext"><h1 class="aname">${esc(a.name || ' ')}</h1>${a.fans ? `<span class="sub">${esc(fans(a.fans))}</span>` : ''}${followBtn(a.id, 'lg')}</div></section>`;
}
function linksHtml(a) {
  const q = enc(a.name || '');
  const l = (href, label) => `<a class="btn" href="${esc(href)}" target="_blank" rel="noopener">${label}</a>`;
  return `<div class="links">${safeUrl(a.link) ? l(a.link, 'Deezer') : ''}${l('https://news.google.com/search?q=' + q, 'News')}${l('https://www.songkick.com/search?query=' + q, 'Tour dates')}</div>`;
}
function renderDisco() {
  const el = $('#adisco'); if (!el) return;
  const list = artistAlbums.filter(a => (a.type !== 'compile' || S.settings.showCompilations) && typeOk(a, discoFilter));
  if (!artistAlbums.length) { el.innerHTML = ''; return; }
  el.innerHTML = `<h2 class="sec">Releases</h2>${chipsHtml('disco', discoFilter)}
    <div class="rels grid">${list.map(a => relItem({ ...a, artistName: '' })).join('') || '<div class="note">Nothing here.</div>'}</div>`;
}
function showArtist(id) {
  const tok = ++artistTok;
  discoFilter = 'all'; artistAlbums = [];
  const known = artistIdx.get(id) || S.follows.find(f => f.id === id) || { id, name: '', picture: '' };
  view.innerHTML = heroHtml(known) + `<div id="alinks"></div><section id="atop"><h2 class="sec">Top tracks</h2>${skelRows(3).replace(/cov sk/g, 'cov sk')}</section>
    <section id="adisco"></section><section id="asim"></section>`;
  const live = () => tok === artistTok;
  sources.music.artist(id).then(a => {
    if (!live()) return;
    $('#ahero').outerHTML = heroHtml(a);
    $('#alinks').innerHTML = linksHtml(a);
    const f = S.follows.find(x => x.id === id);
    if (f && (!f.name || !f.picture)) { f.name = f.name || a.name; f.picture = f.picture || a.picture; save(); }
  }).catch(() => {});
  sources.music.top(id).then(list => {
    if (!live()) return;
    $('#atop').innerHTML = list.length ? `<h2 class="sec">Top tracks</h2><div class="tracks">${list.map(t => trackBtn('a' + t.id, t, true)).join('')}</div>` : '';
    syncPlayer();
  }).catch(() => { if (live()) $('#atop').innerHTML = ''; });
  const cached = S.cache[id] && S.cache[id].albums;
  (cached ? Promise.resolve(cached) : memo('l' + id, 5 * 60e3, () => sources.music.albums(id))).then(list => {
    if (!live()) return;
    const name = (artistIdx.get(id) || {}).name || (known.name || '');
    artistAlbums = list.map(a => { const o = { ...a, d: parseDate(a.date), artistId: id, artistName: name }; albumIdx.set(a.id, o); return o; })
      .sort((x, y) => (y.d || 0) - (x.d || 0));
    renderDisco();
  }).catch(() => {});
  sources.music.related(id).then(list => {
    if (!live() || !list.length) return;
    $('#asim').innerHTML = `<h2 class="sec">Similar</h2><div class="hscroll">${list.map(a => `<div class="sim"><a href="#artist-${esc(a.id)}">${img(a.picture, 'ph') || '<span class="ph"></span>'}</a>
      <a class="n" href="#artist-${esc(a.id)}">${esc(a.name)}</a>${followBtn(a.id, 'sm')}</div>`).join('')}</div>`;
  }).catch(() => {});
}

/* ======================= Release sheet ======================= */
let relTok = 0;
function releaseHtml(b, d) {
  const a = { ...b, ...(d || {}) };
  const q = enc(`${a.artistName || ''} ${a.title || ''}`.trim());
  const meta = [TYPE[a.type] || 'Release', fullDate(a.date), d && d.label, d && d.nb ? `${d.nb} tracks` : '', d && d.duration ? longDur(d.duration) : ''].filter(Boolean).map(esc).join(' · ');
  const link = (href, label) => `<a class="btn" href="${esc(href)}" target="_blank" rel="noopener">${label}</a>`;
  let tracks;
  if (!d) tracks = `<div class="tracks">${skelRows(5).replace(/<div class="cov sk"><\/div>/g, '')}</div>`;
  else if (d.failed) tracks = '<div class="note">Couldn’t load tracks.</div>';
  else tracks = `<div class="tracks">${d.tracks.map(t => trackBtn('r' + t.id, t, false)).join('')}</div>`;
  return `${img(a.big || a.cover, 'bigcov')}<h2 class="rtitle">${esc(a.title)}</h2>
    ${a.artistId ? `<a class="rartist" href="#artist-${esc(a.artistId)}">${esc(a.artistName)}</a>` : ''}
    <div class="rmeta">${meta}</div>${tracks}
    <div class="listen">${safeUrl(a.link) ? link(a.link, 'Deezer') : ''}${link('https://open.spotify.com/search/' + q, 'Spotify')}
    ${link('https://music.apple.com/us/search?term=' + q, 'Apple Music')}${link('https://www.youtube.com/results?search_query=' + q, 'YouTube')}</div>`;
}
function markSeen(id) {
  if (!addSeen(id)) return;
  changed();
  $$(`[data-rel="${id}"] .dot`).forEach(d => d.remove());
  updateBadge(); updateHeader();
}
async function openRelease(id) {
  const tok = ++relTok;
  relOpen = true;
  const base = albumIdx.get(id) || { id, title: '', cover: '', date: '', type: 'album' };
  relSheet.open(releaseHtml(base, null));
  markSeen(id);
  let d;
  try { d = await sources.music.album(id); } catch (e) { d = { failed: true, tracks: [] }; }
  if (tok !== relTok) return;
  relSheet.set(releaseHtml({ ...base, ...(d.failed ? {} : { cover: d.cover, big: d.big }) }, d.failed ? d : { ...d, artistName: d.artistName || base.artistName }));
  syncPlayer();
}
function closeRelease() {
  if (!relOpen) return;
  relOpen = false; relTok++; relSheet.close(); stopAudio('r');
}

/* ======================= Settings ======================= */
let syncState = { busy: false, err: '', again: false };
function syncStatusText() {
  if (!S.sync.token) return '';
  if (syncState.busy) return 'Syncing';
  if (syncState.err) return syncState.err;
  return S.sync.lastAt ? 'Synced ' + ago(S.sync.lastAt) : '';
}
function updateSyncStatus() { const el = $('#syncStatus'); if (el) el.textContent = syncStatusText(); }
function settingsHtml() {
  const s = S.settings, y = S.sync;
  const field = (k, ph, type = 'text') => `<input class="in" data-sync="${k}" type="${type}" placeholder="${ph}" aria-label="${ph}" value="${esc(y[k] || '')}" autocomplete="off" autocapitalize="off" spellcheck="false">`;
  return `<h2 class="sh first">Feed</h2>
    <div class="seg" role="group">${[3, 6, 12].map(n => `<button data-act="months" data-v="${n}" class="${s.months === n ? 'on' : ''}" aria-pressed="${s.months === n}">${n} months</button>`).join('')}</div>
    <label class="trow"><span>Compilations</span><span class="switch"><input type="checkbox" data-act="comp" ${s.showCompilations ? 'checked' : ''}><i></i></span></label>
    <h2 class="sh">GitHub sync</h2>
    ${field('token', 'Token', 'password')}${field('owner', 'Owner')}${field('repo', 'Repo')}${field('path', 'Path')}
    <div class="srow"><button class="btn pri" data-act="sync">${y.token ? 'Sync now' : 'Connect'}</button><span class="sub" id="syncStatus">${esc(syncStatusText())}</span></div>
    <h2 class="sh">Data</h2>
    <div class="srow"><button class="btn" data-act="export">Export</button><button class="btn" data-act="clear">Clear cache</button></div>
    <div id="expBox"></div>
    <textarea class="ta" id="imp" placeholder="Paste JSON" aria-label="Import JSON"></textarea>
    <button class="btn" data-act="import">Import</button>`;
}

/* ======================= GitHub sync ======================= */
let syncTimer;
function scheduleSync() { if (!S.sync.token) return; clearTimeout(syncTimer); syncTimer = setTimeout(syncNow, 3000); }
const b64enc = s => { const b = new TextEncoder().encode(s); let r = ''; b.forEach(c => { r += String.fromCharCode(c); }); return btoa(r); };
const b64dec = s => { const r = atob(String(s).replace(/\s/g, '')); return new TextDecoder().decode(Uint8Array.from(r, c => c.charCodeAt(0))); };

function payload() {
  return {
    follows: S.follows.map(f => ({ id: f.id, name: f.name, picture: f.picture, followedAt: f.followedAt })),
    unfollowed: S.unfollowed, seen: S.seen, settings: S.settings, settingsAt: S.settingsAt, updatedAt: new Date().toISOString()
  };
}
function canon(o) {
  o = o && typeof o === 'object' ? o : {};
  const fl = (Array.isArray(o.follows) ? o.follows : []).filter(f => f && f.id != null)
    .map(f => ({ id: String(f.id), name: f.name || '', picture: f.picture || '', followedAt: +f.followedAt || 0 })).sort((a, b) => a.id.localeCompare(b.id));
  const un = {}; Object.keys(o.unfollowed || {}).sort().forEach(k => { un[k] = +o.unfollowed[k] || 0; });
  const st = o.settings || {};
  return JSON.stringify({ fl, un, seen: [...new Set((o.seen || []).map(String))].sort(), st: [st.months, !!st.showCompilations] });
}
/* Merge a remote/imported object into local state. Returns number of follows added. */
function mergeData(r) {
  r = r && typeof r === 'object' ? r : {};
  const t = now();
  const local = new Map(S.follows.map(f => [f.id, f]));
  const unf = { ...S.unfollowed };
  Object.entries(r.unfollowed || {}).forEach(([k, v]) => { unf[String(k)] = Math.max(unf[String(k)] || 0, +v || 0); });
  let added = 0;
  for (const rf of (Array.isArray(r.follows) ? r.follows : [])) {
    if (!rf || rf.id == null) continue;
    const id = String(rf.id), lf = local.get(id);
    if (lf) { lf.name = lf.name || rf.name || ''; lf.picture = lf.picture || rf.picture || ''; lf.followedAt = Math.max(lf.followedAt || 0, +rf.followedAt || 0); }
    else { local.set(id, { id, name: rf.name || '', picture: rf.picture || '', followedAt: +rf.followedAt || t }); added++; }
  }
  for (const [id, f] of [...local]) {
    const u = unf[id]; if (!u) continue;
    if (f.followedAt > u) delete unf[id];
    else { local.delete(id); delete S.cache[id]; if (added && !isFollowing(id)) added--; }
  }
  (Array.isArray(r.seen) ? r.seen : []).forEach(addSeen);
  if (r.settings && typeof r.settings === 'object' && ((+r.settingsAt || 0) > S.settingsAt || (!S.settingsAt && !+r.settingsAt))) {
    const m = +r.settings.months;
    if ([3, 6, 12].includes(m)) S.settings.months = m;
    if (typeof r.settings.showCompilations === 'boolean') S.settings.showCompilations = r.settings.showCompilations;
    S.settingsAt = +r.settingsAt || S.settingsAt;
  }
  S.follows = [...local.values()]; S.unfollowed = unf;
  return added;
}
function ghUrl() {
  const y = S.sync, p = String(y.path || 'data.json').split('/').map(enc).join('/');
  return `https://api.github.com/repos/${enc(y.owner)}/${enc(y.repo)}/contents/${p}`;
}
async function ghError(res) {
  let m = ''; try { m = (await res.json()).message; } catch (e) { /* ignore */ }
  return res.status === 401 ? 'Bad token' : (m || 'Error ' + res.status);
}
async function syncNow() {
  clearTimeout(syncTimer);
  if (!S.sync.token) { updateSyncStatus(); return; }
  if (syncState.busy) { syncState.again = true; return; }
  syncState.busy = true; syncState.err = ''; updateSyncStatus();
  try {
    const headers = { Authorization: 'Bearer ' + S.sync.token, Accept: 'application/vnd.github+json' };
    const res = await fetch(ghUrl(), { headers, cache: 'no-store' });
    let sha, remote = null;
    if (res.status !== 404) {
      if (!res.ok) throw new Error(await ghError(res));
      const j = await res.json(); sha = j.sha;
      try { remote = JSON.parse(b64dec(j.content) || '{}'); } catch (e) { remote = {}; }
    }
    const added = mergeData(remote || {});
    const out = payload();
    if (!remote || canon(remote) !== canon(out)) {
      const put = await fetch(ghUrl(), {
        method: 'PUT', headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: 'Update data', content: b64enc(JSON.stringify(out, null, 2)), ...(sha ? { sha } : {}) })
      });
      if (!put.ok) throw new Error(await ghError(put));
    }
    S.sync.lastAt = now(); save();
    if (added) refreshAll(false);
    renderCurrent(); updateBadge();
  } catch (e) {
    syncState.err = e && e.message === 'Failed to fetch' ? 'Offline' : (e && e.message) || 'Sync failed';
  } finally {
    syncState.busy = false; updateSyncStatus();
    if (syncState.again) { syncState.again = false; syncNow(); }
  }
}

/* ======================= routing ======================= */
const TAB_IDS = TABS.map(t => t[0]);
function renderTab() {
  const t = cur.tab;
  if (t === 'feed') view.innerHTML = feedHtml();
  else if (t === 'following') view.innerHTML = followingHtml();
  else { view.innerHTML = '<div id="findOut"></div>'; renderFind(); }
}
/* re-render the visible tab body after data changes (not while typing in Find) */
function renderCurrent() {
  if (!cur) return;
  updateHeader();
  if (cur.kind === 'tab' && cur.tab !== 'find') { const y = window.scrollY; guard('render', renderTab); window.scrollTo(0, y); }
  else if (cur.kind === 'artist') renderDisco();
  if (setSheet.isOpen) updateSyncStatus();
}
function leave() { if (cur) scrollPos[cur.hash] = window.scrollY; stopAudio(); }
function enterTab(t) {
  leave(); lastTab = t; cur = { kind: 'tab', tab: t, hash: t };
  renderTop(); activateTab(t); guard('render', renderTab);
  window.scrollTo(0, scrollPos[t] || 0);
}
function route() {
  const h = (location.hash || '#feed').slice(1);
  let m;
  if ((m = /^release-(\d+)$/.exec(h))) {
    if (!cur) enterTab('feed');
    openRelease(m[1]); return;
  }
  const wasOpen = relOpen;
  closeRelease();
  if ((m = /^artist-(\d+)$/.exec(h))) {
    if (wasOpen && cur && cur.hash === h) return;
    leave(); cur = { kind: 'artist', id: m[1], hash: h };
    renderTop(); activateTab(lastTab); guard('artist', () => showArtist(m[1]));
    window.scrollTo(0, 0);
  } else {
    const t = TAB_IDS.includes(h) ? h : 'feed';
    if (wasOpen && cur && cur.hash === t) return;
    enterTab(t);
  }
}
function nav(hash) {
  const here = (location.hash || '#feed').slice(1);
  if (hash === here) { if (!/^release/.test(hash)) window.scrollTo({ top: 0 }); return; }
  const tabToTab = TAB_IDS.includes(hash) && TAB_IDS.includes(here);
  if (tabToTab) history.replaceState({ i: idx }, '', '#' + hash);
  else history.pushState({ i: ++idx }, '', '#' + hash);
  route();
}
function goBack(fallback) {
  if (idx > 0) history.back();
  else { history.replaceState({ i: 0 }, '', '#' + fallback); route(); }
}
window.addEventListener('popstate', e => { idx = (e.state && e.state.i) || 0; route(); });

/* ======================= events ======================= */
function copyText(text, ta) {
  if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(text).catch(() => fallbackCopy(ta));
  return fallbackCopy(ta);
}
function fallbackCopy(ta) { try { ta.select(); document.execCommand('copy'); } catch (e) { /* ignore */ } }

document.addEventListener('click', e => {
  const a = e.target.closest('a[href^="#"]');
  if (a && !e.metaKey && !e.ctrlKey) { e.preventDefault(); nav(a.getAttribute('href').slice(1)); return; }
  const el = e.target.closest('[data-act]'); if (!el) return;
  const d = el.dataset;
  switch (d.act) {
    case 'close':
      if (setSheet.el.contains(el)) setSheet.close(); else goBack(cur && cur.kind === 'artist' ? cur.hash : lastTab);
      break;
    case 'back': goBack(lastTab); break;
    case 'reload': location.reload(); break;
    case 'settings': setSheet.open(settingsHtml()); break;
    case 'refresh': refreshAll(true); syncNow(); break;
    case 'markall':
      feedItems().forEach(x => addSeen(x.id)); changed();
      $$('.rel > .dot').forEach(x => x.remove()); updateBadge(); renderTop(); break;
    case 'chip':
      if (d.scope === 'feed') { feedFilter = d.v; renderCurrent(); } else { discoFilter = d.v; renderDisco(); }
      break;
    case 'sort': followSort = d.v; renderCurrent(); break;
    case 'follow': toggleFollow(d.follow || el.dataset.follow); break;
    case 'retry': runSearch(); break;
    case 'play': togglePlay(d.pk, d.url); break;
    case 'months':
      S.settings.months = +d.v; S.settingsAt = now(); changed(); setSheet.set(settingsHtml()); renderCurrent(); updateBadge(); break;
    case 'comp':
      S.settings.showCompilations = el.checked; S.settingsAt = now(); changed(); renderCurrent(); updateBadge(); break;
    case 'sync': syncNow(); break;
    case 'export': {
      const box = $('#expBox');
      box.innerHTML = '<textarea class="ta" id="exp" readonly aria-label="Exported JSON"></textarea><div class="srow"><button class="btn" data-act="copy">Copy</button></div>';
      $('#exp').value = JSON.stringify(payload(), null, 2); break;
    }
    case 'copy': copyText($('#exp').value, $('#exp')); toast('Copied'); break;
    case 'import': {
      try {
        const added = mergeData(JSON.parse($('#imp').value));
        changed(); toast('Imported'); $('#imp').value = '';
        if (added) refreshAll(false);
        renderCurrent(); updateBadge();
      } catch (err) { toast('Invalid JSON'); }
      break;
    }
    case 'clear':
      S.cache = {}; S.lastRefresh = 0; S.suggest = null; save(); toast('Cache cleared');
      renderCurrent(); updateBadge(); refreshAll(true); break;
  }
});
document.addEventListener('change', e => {
  const k = e.target.dataset && e.target.dataset.sync;
  if (k) { S.sync[k] = e.target.value.trim(); save(); }
});
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  if (setSheet.isOpen) setSheet.close(); else if (relOpen) goBack(cur ? cur.hash : 'feed');
});
document.addEventListener('error', e => { if (e.target && e.target.tagName === 'IMG') e.target.style.visibility = 'hidden'; }, true);
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState !== 'visible') return;
  refreshAll(false);
  if (!S.sync.lastAt || now() - S.sync.lastAt > 60e3) syncNow();
});
setInterval(updateSyncStatus, 30e3);

/* ======================= boot ======================= */
(function boot() {
  history.replaceState({ i: 0 }, '', location.hash || '#feed');
  route();
  updateBadge();
  refreshAll(false);
  syncNow();
})();
