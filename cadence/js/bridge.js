(function () {
  'use strict';
  if (window.__cadence_boot) return;
  if (location.hostname !== 'music.youtube.com' && !window.__CADENCE_TEST) return;
  window.__cadence_boot = true;

  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const player = () => $('#movie_player');
  const bar = () => $('ytmusic-player-bar');
  const video = () => $('#movie_player video') || $('video');

  // Signed-in accounts get a newer UI (ytmusic-miniplayer) with unlabelled-by-id buttons.
  // Map them by position around the play button (the first "Tonal" button).
  function mini() {
    const m = $('ytmusic-miniplayer');
    if (!m) return null;
    const bs = $$('button', m);
    const i = bs.findIndex(function (b) { return /Tonal/.test(b.className); });
    if (i < 2) return null;
    return {
      shuffle: bs[0], prev: bs[i - 1], play: bs[i], next: bs[i + 2], repeat: bs[i + 3],
      like: bs[i + 4], dislike: bs[i + 5], mute: bs[i + 6],
      slider: $('input[type=range]:not([class*=ProgressBar])', m)
    };
  }
  const pressed = function (b) { return !!b && b.getAttribute('aria-pressed') === 'true'; };

  let py = null;
  const pending = [];
  function send(obj) {
    const s = JSON.stringify(obj);
    if (py) py.report(s); else pending.push(s);
  }
  function connect() {
    if (typeof QWebChannel === 'undefined' || !window.qt || !qt.webChannelTransport) {
      setTimeout(connect, 150);
      return;
    }
    new QWebChannel(qt.webChannelTransport, function (ch) {
      py = ch.objects.cadence;
      pending.splice(0).forEach(function (s) { py.report(s); });
      last = '';
      tick(true);
    });
  }

  function pickArt(md) {
    if (!md || !md.artwork || !md.artwork.length) return '';
    let best = md.artwork[md.artwork.length - 1], bw = -1;
    md.artwork.forEach(function (a) {
      const w = parseInt(String(a.sizes || '0x0').split('x')[0], 10) || 0;
      if (w >= bw) { bw = w; best = a; }
    });
    return best.src || '';
  }

  function disabled(el) {
    return !el || el.hasAttribute('disabled') || el.getAttribute('aria-disabled') === 'true';
  }

  function shuffleState(b) {
    return b ? b.hasAttribute('shuffle-on') : null;
  }

  // Gapless playback can keep one media clock running through the whole queue, so the third song
  // "starts" at 8:20 of 13:05. Rebase it on the track's own length whenever the two disagree.
  const clock = { id: '', base: 0, end: 0 };
  function timeline() {
    const v = video(), mp = player();
    let pos = v ? v.currentTime : 0, dur = v ? v.duration : 0, id = '', len = 0;
    try { id = mp.getVideoData().video_id || ''; } catch (e) { /* not ready */ }
    try { const d = mp.getDuration(); if (d > 0) { dur = d; pos = mp.getCurrentTime(); } } catch (e) { /* no API */ }
    try {
      const vd = mp.getPlayerResponse().videoDetails;
      if (vd.videoId === id) len = Number(vd.lengthSeconds) || 0;
    } catch (e) { /* no API */ }
    if (!isFinite(dur)) dur = 0;
    if (!isFinite(pos)) pos = 0;
    const ad = !!(mp && mp.classList.contains('ad-showing'));
    if (id !== clock.id && !ad) {
      if (!clock.id) clock.base = 0;
      else clock.base = Math.abs(pos - clock.end) < 3 ? clock.end : (pos < 3 ? 0 : pos);
      clock.id = id;
    }
    const running = !ad && len > 0 && dur > len + 5;
    if (!ad) clock.end = clock.base + (len || dur);
    const offset = running ? clock.base : 0;
    if (running) dur = len;
    return { pos: Math.max(0, pos - offset), dur: Math.round(dur * 100) / 100, offset: offset };
  }

  // Loudness. The page's own scale is raw amplitude: 3% is already loud and the top half barely changes.
  // Cadence speaks in slider positions with a cubic curve, like system volume controls. The page's API
  // also rounds to whole percents, so the exact amplitude is set on the <video> itself.
  let desiredVolume = (typeof window.__CADENCE_VOLUME === 'number') ? window.__CADENCE_VOLUME : null;
  let norm = 1, lastSet = -1;
  const toLevel = function (amp) { return Math.cbrt(Math.max(0, Math.min(1, amp))); };
  const wantAmp = function () { return Math.pow(Math.max(0, Math.min(1, desiredVolume)), 3); };
  const wantPct = function () { return Math.ceil(wantAmp() * 100 - 1e-9); };
  function volumeIsOurs(mp) {
    return desiredVolume !== null && Math.abs(mp.getVolume() - wantPct()) < 0.5;
  }
  function fineVolume() {
    const mp = player(), v = video();
    try {
      if (!v || !mp || !mp.getVolume || !volumeIsOurs(mp)) return;
      const pct = wantPct();
      // The page wrote this value: what differs from the plain percentage is its per-song loudness levelling.
      if (pct > 0 && Math.abs(v.volume - lastSet) > 1e-7) norm = Math.max(0.01, Math.min(1, v.volume * 100 / pct));
      lastSet = wantAmp() * norm;
      if (Math.abs(v.volume - lastSet) > 1e-7) v.volume = lastSet;
    } catch (e) { /* not ready */ }
  }

  function snapshot() {
    const v = video(), b = bar(), mp = player();
    const md = navigator.mediaSession && navigator.mediaSession.metadata;
    let vd = null;
    try { vd = mp && mp.getVideoData && mp.getVideoData(); } catch (e) { /* not ready */ }
    const like = b && $('ytmusic-like-button-renderer', b);
    let vol = 1, muted = false;
    try {
      if (mp && mp.getVolume) {
        vol = volumeIsOurs(mp) ? desiredVolume : toLevel(mp.getVolume() / 100);
        muted = !!(mp.isMuted && mp.isMuted());
      } else if (v) { vol = toLevel(v.volume); muted = v.muted; }
    } catch (e) { /* ignore */ }
    const m = mini();
    let repeat = (b && b.getAttribute('repeat-mode')) || 'NONE';
    let shuffle = shuffleState(b), likeState = (like && like.getAttribute('like-status')) || 'INDIFFERENT';
    let canNext = b ? !disabled($('.next-button', b)) : true, canPrev = b ? !disabled($('.previous-button', b)) : true;
    if (m && !b) {
      repeat = pressed(m.repeat) ? (/\b1\b|yksi|one|track|kappale/i.test(m.repeat.getAttribute('aria-label') || '') ? 'ONE' : 'ALL') : 'NONE';
      shuffle = pressed(m.shuffle);
      likeState = pressed(m.like) ? 'LIKE' : (pressed(m.dislike) ? 'DISLIKE' : 'INDIFFERENT');
      canNext = !disabled(m.next);
      canPrev = !disabled(m.prev);
    }
    return {
      videoId: (vd && vd.video_id) || '',
      title: md ? md.title : ((vd && vd.title) || ''),
      artist: md ? md.artist : ((vd && vd.author) || ''),
      album: md ? md.album : '',
      art: pickArt(md),
      duration: timeline().dur,
      playing: !!v && !v.paused && !v.ended,
      volume: vol,
      muted: muted,
      repeat: repeat,
      shuffle: shuffle,
      like: likeState,
      isAd: !!(mp && mp.classList.contains('ad-showing')),
      isVideo: !!(b && b.hasAttribute('is-video')),
      canNext: canNext,
      canPrev: canPrev,
      url: location.pathname + location.search
    };
  }

  function applyDesiredVolume() {
    if (desiredVolume === null) return;
    const mp = player();
    try {
      if (mp && mp.getVolume && !volumeIsOurs(mp)) cmds.volume(desiredVolume);
      else fineVolume();
    } catch (e) { /* ignore */ }
  }
  ['loadstart', 'play', 'loadedmetadata'].forEach(function (ev) {
    document.addEventListener(ev, applyDesiredVolume, true);
  });
  document.addEventListener('volumechange', fineVolume, true);

  // Volume changed with the page's own slider or keys: keep it instead of undoing it on the next track.
  function adoptVolume(e) {
    if (!e.isTrusted || desiredVolume === null) return;
    const t = e.target && e.target.closest ? e.target : null;
    const key = e.type === 'keyup';
    if (key ? (!/^[-=+_]$/.test(e.key) || (t && t.closest('input, textarea'))) :
      !(t && t.closest('#volume-slider, .volume, ytmusic-miniplayer input[type=range]'))) return;
    setTimeout(function () {
      const mp = player();
      try {
        if (volumeIsOurs(mp)) return;
        desiredVolume = toLevel(mp.getVolume() / 100);
        fineVolume();
        send({ t: 'volume', v: desiredVolume });
      } catch (err) { /* ignore */ }
    }, 250);
  }
  ['pointerup', 'wheel', 'keyup'].forEach(function (ev) { document.addEventListener(ev, adoptVolume, { capture: true, passive: true }); });

  // Tells the app that a person touched the page, so a song they start is never mistaken for autoplay.
  let touched = false;
  function onTouch(e) {
    if (touched || !e.isTrusted) return;
    touched = true;
    send({ t: 'input' });
  }
  ['pointerdown', 'keydown'].forEach(function (ev) { document.addEventListener(ev, onTouch, true); });

  let last = '';
  let lastPosSent = 0;
  function tick(force) {
    if (!py && !force) return;
    fineVolume();
    let s;
    try { s = snapshot(); } catch (e) { return; }
    const key = JSON.stringify(s);
    const v = video();
    const now = Date.now();
    if (key !== last) {
      last = key;
      s.pos = timeline().pos;
      lastPosSent = now;
      send({ t: 'state', s: s });
    } else if (v && !v.paused && now - lastPosSent > 500) {
      lastPosSent = now;
      send({ t: 'pos', p: timeline().pos });
    }
  }

  ['play', 'pause', 'playing', 'ended', 'loadedmetadata', 'durationchange', 'volumechange', 'emptied'].forEach(function (ev) {
    document.addEventListener(ev, function () { tick(); }, true);
  });
  document.addEventListener('seeked', function (e) {
    if (e.target && e.target === video()) {
      lastPosSent = Date.now();
      send({ t: 'seeked', p: timeline().pos });
    }
  }, true);
  setInterval(tick, 400);

  function click(el) {
    if (!el) return false;
    const b = (el.tagName === 'BUTTON' ? el : $('button', el)) || el;
    b.click();
    return true;
  }

  function api(name) {
    const mp = player();
    if (mp && typeof mp[name] === 'function') mp[name]();
  }

  const cmds = {
    sync: function () { last = ''; tick(); },
    toggle: function () {
      const m = mini(), v = video();
      if (!click(m && !bar() ? m.play : $('#play-pause-button', bar()))) api(v && v.paused ? 'playVideo' : 'pauseVideo');
    },
    play: function () { const v = video(); if (v && v.paused) cmds.toggle(); },
    pause: function () { const v = video(); if (v && !v.paused) cmds.toggle(); },
    next: function () { const m = mini(); if (!click(m && !bar() ? m.next : $('.next-button', bar()))) api('nextVideo'); },
    prev: function () { const m = mini(); if (!click(m && !bar() ? m.prev : $('.previous-button', bar()))) api('previousVideo'); },
    seek: function (sec) {
      const mp = player(), at = sec + timeline().offset;
      if (mp && mp.seekTo) mp.seekTo(at, true);
      else { const v = video(); if (v) v.currentTime = at; }
    },
    volume: function (level) {
      desiredVolume = level;
      const pct = wantPct();
      const m = mini();
      if (m && !bar() && m.slider) {
        try {
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(m.slider, pct);
          m.slider.dispatchEvent(new Event('input', { bubbles: true }));
          m.slider.dispatchEvent(new Event('change', { bubbles: true }));
        } catch (e) { /* ignore */ }
      }
      const sl = $('#volume-slider', bar());
      if (sl) { try { sl.value = pct; sl.dispatchEvent(new CustomEvent('change', { bubbles: true })); } catch (e) { /* ignore */ } }
      const mp = player();
      if (mp && mp.setVolume) { mp.setVolume(pct); if (pct > 0 && mp.isMuted && mp.isMuted()) mp.unMute(); fineVolume(); }
      else { const v = video(); if (v) v.volume = wantAmp(); }
    },
    mute: function (on) {
      const mp = player();
      if (mp && mp.mute) { if (on) mp.mute(); else mp.unMute(); }
      else { const v = video(); if (v) v.muted = !!on; }
    },
    like: function () { const m = mini(); if (m && !bar()) { click(m.like); return; } const r = $('#like-button-renderer', bar()); const b = r && $$('button', r); if (b && b[0]) b[0].click(); },
    dislike: function () { const m = mini(); if (m && !bar()) { click(m.dislike); return; } const r = $('#like-button-renderer', bar()); const b = r && $$('button', r); if (b && b[1]) b[1].click(); },
    shuffle: function () { const m = mini(); if (m && !bar()) click(m.shuffle); else click($('.shuffle', bar())); },
    repeat: function () { const m = mini(); if (m && !bar()) click(m.repeat); else click($('.repeat', bar())); },
    nav: function (i) {
      const want = ['FEmusic_home', 'FEmusic_explore', 'FEmusic_library_landing'][i];
      const all = $$('ytmusic-guide-entry-renderer');
      const e = all.find(function (g) {
        const ep = g.data && g.data.navigationEndpoint;
        return ep && ep.browseEndpoint && ep.browseEndpoint.browseId === want;
      }) || all[i];
      if (e) e.click();
      else location.href = ['/', '/explore', '/library'][i];
    },
    focusSearch: function () {
      // On a narrow page the box is folded into an icon that has to be pressed first. Once open, that same icon means "back".
      let tries = 0, pressed = false;
      (function go() {
        const i = $('ytmusic-search-box input');
        if (i && i.offsetWidth) { i.focus(); i.select(); return; }
        const b = $('ytmusic-search-box');
        if (b && !pressed && !b.hasAttribute('opened')) pressed = click($('.search-button', b));
        if (++tries < 20) setTimeout(go, 60);
      })();
    },
    playerPage: function (tab) {
      const isOpen = function () {
        const pp = $('ytmusic-player-page');
        return !!(pp && pp.hasAttribute('player-page-open') || (bar() && bar().hasAttribute('player-page-open')));
      };
      const open = isOpen();
      if (open && typeof tab !== 'number') {
        // Pressed again: put the player away. YouTube has two layouts and not both have a button for it.
        click($('ytmusic-player-page .player-minimize-button') || (bar() && $('.toggle-player-page-button', bar())));
        setTimeout(function () {
          if (!isOpen()) return;
          if (history.length > 1) history.back();
          else cmds.nav(0);
        }, 500);
      } else if (!open) {
        const t = $('ytmusic-miniplayer ytmusic-track-info') || $('ytmusic-miniplayer [class*=LeftSection]');
        if (t) t.click();
        else click($('.toggle-player-page-button', bar()) || $('.middle-controls', bar()) || $('.content-info-wrapper', bar()));
      }
      if (typeof tab === 'number') {
        setTimeout(function () { const t = $$('#tabsContent tp-yt-paper-tab')[tab]; if (t) t.click(); }, 250);
      }
    },
    probe: function () { return snapshot(); }
  };

  window.__cadence = {
    cmd: function (name, arg) {
      const f = cmds[name];
      if (!f) return null;
      try {
        const r = f(arg);
        if (name !== 'probe') setTimeout(function () { last = ''; tick(); }, 450);
        return r;
      } catch (e) { send({ t: 'error', m: String(e) }); return null; }
    },
    snapshot: snapshot
  };

  connect();
})();
