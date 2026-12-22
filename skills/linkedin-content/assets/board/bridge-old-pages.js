/* Added by the board server to each 1.8.0 page it serves. The page's buttons send to the board
   instead of the clipboard, and the first stage and the week title lead back to the week board. */
(function () {
  'use strict';
  var me = document.currentScript;
  var find = function (s) { var m = /[?&]t=([^&#]+)/.exec(s || ''); return m ? m[1] : ''; };
  var T = find(me && me.src) || find(location.search);
  var page = (me && me.getAttribute('data-page')) || decodeURIComponent(location.pathname.replace(/^\/page\//, ''));
  var home = '/?tools=1&t=' + T;

  var send = function (text) {
    return fetch('/say?t=' + T, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: String(text), page: page })
    }).then(function (r) { return r.json(); }, function () {
      throw { code: 'the board is not connected' };
    }).then(function (j) {
      if (!j || !j.ok) throw { code: (j && j.why) || 'not sent' };
      return j;
    });
  };
  /* The page's own buttons and comment box send through an object called PC.cm. Give it one that sends
     to the board. The page builds its PC when it finishes loading, so this is applied then as well. */
  var cm = {
    canSendToClaude: function () { return Promise.resolve('available'); },
    anchorFor: function () { return Promise.resolve(null); },
    sendToClaude: function (o) { return send(o && o.text); }
  };
  function take() {
    var pc = window.PC = window.PC || {};
    pc.cm = cm;
    pc.can = 'available';
    if (typeof pc.check === 'function') { try { pc.check(); } catch (e) {} }
    if (typeof pc.post !== 'function' || !pc.ready) {
      pc.post = function (text, btn) {
        var label = btn ? ((btn.querySelector && btn.querySelector('.lbl')) || btn) : null;
        var say = function (words) {
          if (label) label.textContent = words;
          if (btn && btn.classList) btn.classList.add('copied');
        };
        send(text).then(function () { say('Sent to Claude'); }, function (e) {
          say('Not sent: ' + ((e && e.code) || 'error') + '. Copy it for the chat.');
        });
      };
    }
  }
  /* A page written before 2.0.2 puts its "Comment on ..." chip at the top right of whatever the pointer is over,
     which is where "Use hook B" sits, so the press opened a comment box. Here the chip is moved to the first spot
     that covers no button, link or field: top right inside, above, below, top left inside. */
  function placeChip(ch, r, pc) {
    var w = ch.offsetWidth || 130, h = ch.offsetHeight || 30;
    var cl = function (v, lo, hi) { return Math.max(lo, Math.min(hi, v)); };
    var x = cl(r.right - w - 6, 8, innerWidth - w - 8);
    var spots = [[x, r.top + 6], [x, r.top - h - 2], [x, r.bottom + 2], [cl(r.left + 6, 8, innerWidth - w - 8), r.top + 6]];
    var controls = [].filter.call(document.querySelectorAll('button,a[href],input,textarea,select,summary'), function (c) {
      return !(pc.ui && pc.ui(c)) && c.offsetParent !== null;
    });
    var free = function (s) {
      if (s[1] < 8 || s[1] > innerHeight - h - 8) return false;
      return !controls.some(function (c) {
        var q = c.getBoundingClientRect();
        return q.left < s[0] + w + 4 && q.right > s[0] - 4 && q.top < s[1] + h + 4 && q.bottom > s[1] - 4;
      });
    };
    var p = spots.find(free);
    if (!p) { ch.style.display = 'none'; return; }
    ch.style.left = p[0] + 'px';
    ch.style.top = p[1] + 'px';
  }
  var chipWatched = false;
  function watchChip() {
    var pc = window.PC;
    if (chipWatched || !pc || typeof pc.hover !== 'function') return;
    chipWatched = true;
    // The chip is fixed to the viewport. A scroll can put the next draft's
    // hook buttons underneath it without producing another pointer event.
    function dismissChip() {
      var ch = document.getElementById('pc-chip');
      if (ch) ch.style.display = 'none';
      pc.cur = null;
    }
    document.addEventListener('scroll', dismissChip, true);
    window.addEventListener('resize', dismissChip);
    /* Run after the page's own placement, including on earlier releases. */
    document.addEventListener('mouseover', function () {
      var now = window.PC, ch = document.getElementById('pc-chip');
      if (!now || !now.cur || !ch || ch.style.display === 'none') return;
      placeChip(ch, now.cur.getBoundingClientRect(), now);
    });
  }

  take();
  window.addEventListener('load', function () { take(); watchChip(); setTimeout(function () { take(); watchChip(); }, 300); });

  /* The other pages of the same post, and files of his the page points at, open through the board. */
  var dir = page.indexOf('/') > 0 ? page.slice(0, page.lastIndexOf('/')) : '';
  // Capture before the older inline handlers, even if a tab has been open through a rewrite.
  // This route returns one boolean. A post page never receives the board token or another post's files.
  if (/^posts\/.+\/ready(?:-\d+)?\.html$/.test(page)) {
    var version = me.getAttribute('data-version') || '';
    var checkUrl = '/copy-status?page=' + encodeURIComponent(page) + '&version=' + version + '&t=' + T;
    function currentCopy() {
      return fetch(checkUrl, {cache: 'no-store'}).then(function (r) {
        if (!r.ok) throw Error();
        return r.json();
      }).then(function (j) { return j.current === true; }).catch(function () { return false; });
    }
    var badge = document.querySelector('.tile-now .tile-badge');
    var sub = document.querySelector('.sheet > p.sub');
    var posted = document.querySelector('.pk [data-c="after you post"]');
    var title = document.querySelector('h1');
    var originalTitle = title && title.textContent;
    var originalSub = sub && sub.textContent;
    var checkNumber = 0;
    function showReviewState(ok) {
      if (badge) badge.textContent = ok ? 'ready' : 'in review';
      if (posted) posted.style.display = ok ? '' : 'none';
      if (title) title.textContent = ok ? originalTitle : originalTitle.replace(/ready to post|finished post/i, 'in review');
      if (sub && document.querySelector('.pk .box .copy-src')) {
        sub.textContent = ok ? originalSub : 'Check the latest version on the board before copying.';
      }
      document.querySelectorAll('.pk .box .copy-btn').forEach(function (b) {
        if (!b.closest('.box').querySelector('.copy-src')) return;
        if (!b.hasAttribute('data-original-label')) b.setAttribute('data-original-label', b.textContent);
        b.disabled = !ok;
        b.textContent = ok ? b.getAttribute('data-original-label') : 'Review the latest version';
      });
    }
    function refreshCopy() {
      var request = ++checkNumber;
      currentCopy().then(function (ok) { if (request === checkNumber) showReviewState(ok); });
    }
    document.addEventListener('click', function (e) {
      var b = e.target.closest('.pk .box .copy-btn');
      var src = b && b.closest('.box').querySelector('.copy-src');
      if (!src) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      currentCopy().then(function (ok) {
        if (!ok) { ++checkNumber; showReviewState(false); return; }
        navigator.clipboard.writeText(src.textContent).then(function () {
          b.textContent = 'Copied';
        }, function () { b.textContent = 'Copy unavailable'; });
      });
    }, true);
    refreshCopy();
    window.addEventListener('focus', refreshCopy);
    document.addEventListener('visibilitychange', function () { if (!document.hidden) refreshCopy(); });
  }
  var STEPS = [[/^drafts/i, 'pick-text.html'], [/^refining/i, 'refining.html'], [/^visual assets/i, 'pick-visual.html'], [/^finished/i, 'ready.html']];
  /* A changed page is written under a new name (ready-2.html, ready-3.html), so a stage leads to the newest
     page of its kind. The stage he is on never becomes a link. */
  var enc = function (p) { return String(p).split('/').map(encodeURIComponent).join('/'); };
  var asked = null;  /* one question to the board for all the stages */
  function newest(name, then) {
    var stage = name.replace(/\.html$/, '');
    asked = asked || fetch('/newest?dir=' + encodeURIComponent(dir) + '&t=' + T).then(function (r) { return r.ok ? r.json() : {}; }, function () { return {}; });
    asked.then(function (found) { if (found && found[stage]) then('/page/' + enc(dir) + '/' + encodeURIComponent(found[stage]) + '?t=' + T); });
  }
  function stepLinks() {
    if (!dir) return;
    [].forEach.call(document.querySelectorAll('.stages .stage'), function (el) {
      var words = (el.textContent || '').trim();
      if (el.getAttribute('aria-current') === 'step' || el.classList.contains('stage-now')) return;
      STEPS.forEach(function (s) {
        if (!s[0].test(words) || el.getAttribute('data-board-link')) return;
        newest(s[1], function (url) {
          if (el.getAttribute('data-board-link')) return;
          el.setAttribute('data-board-link', '1');
          el.setAttribute('role', 'link');
          el.setAttribute('tabindex', '0');
          el.style.cursor = 'pointer';
          el.style.textDecoration = 'underline';
          el.style.textUnderlineOffset = '3px';
          el.addEventListener('click', function () { location.href = url; });
          el.addEventListener('keydown', function (e) { if (e.key === 'Enter') location.href = url; });
        });
      });
    });
  }
  function fileLinks() {
    if (!dir) return;
    [].forEach.call(document.querySelectorAll('a[href^="file:"]'), function (a) {
      var h = a.getAttribute('href');
      try { h = decodeURIComponent(h); } catch (e) { /* a lone % in a file name: the link is used as it is */ }
      var at = h.indexOf('/' + dir + '/');
      if (at < 0) return;
      a.setAttribute('href', '/page/' + enc(h.slice(at + 1)) + '?t=' + T);
      a.setAttribute('target', '_blank');
    });
  }

  /* What Claude is doing, on every post page, as on the board. Shown only while something is being done. */
  var NAMES = { sun: 'Sunday', mon: 'Monday', tue: 'Tuesday', wed: 'Wednesday', thu: 'Thursday', fri: 'Friday', sat: 'Saturday' };
  function doingWords(d) {
    var k = d.kind, base =
      /writ|draft/.test(k) ? 'Claude is writing' :
      /plan/.test(k) ? 'Claude is planning your week' :
      /idea/.test(k) ? 'Claude is writing new ideas' :
      /chang/.test(k) ? 'Claude is changing an idea' :
      /visual|draw/.test(k) ? 'Claude is drawing' :
      /check|fact|critic/.test(k) ? 'Claude is checking' :
      'Claude is working: ' + k.replace(/[_-]/g, ' ');
    return base + (d.day && NAMES[d.day] ? ': ' + NAMES[d.day] : '') + (d.total ? ', ' + d.n + ' of ' + d.total : '');
  }
  function statusLine() {
    if (!window.EventSource || document.getElementById('board-status')) return;
    var el = document.createElement('div');
    el.id = 'board-status';
    el.setAttribute('role', 'status');
    el.setAttribute('aria-live', 'polite');
    el.style.cssText = 'position:fixed;z-index:70;top:22px;left:28px;max-width:230px;box-sizing:border-box;display:none;padding:7px 12px;border-radius:10px;' +
      'background:#1B1F27;color:#FFFFFF;font:600 13px/1.35 "Source Sans 3","Segoe UI",system-ui,sans-serif;box-shadow:0 4px 14px rgba(27,31,39,0.25)';
    document.body.appendChild(el);
    /* A post page holds its connection only while he looks at it: a browser allows six to the board, and
       every page left open in a tab used to keep one (review finding F08). */
    var es = null;
    var listen = function () {
      if (document.hidden) { if (es) { es.close(); es = null; } return; }
      if (es) return;
      es = new EventSource('/stream?week=active&t=' + T);
      es.onmessage = function (e) {
        var d = (JSON.parse(e.data) || {}).doing || {};
        el.textContent = d.kind ? doingWords(d) + '. Keep Claude open.' : '';
        el.style.display = d.kind ? 'block' : 'none';
      };
      es.onerror = function () { el.style.display = 'none'; };
    };
    document.addEventListener('visibilitychange', listen);
    listen();
  }

  function backLink(el) {
    if (!el || el.getAttribute('data-board-link')) return;
    el.setAttribute('data-board-link', '1');
    el.setAttribute('role', 'link');
    el.setAttribute('tabindex', '0');
    el.setAttribute('title', 'Back to the week board');
    el.style.cursor = 'pointer';
    el.style.textDecoration = 'underline';
    el.style.textUnderlineOffset = '3px';
    el.addEventListener('click', function () { location.href = home; });
    el.addEventListener('keydown', function (e) { if (e.key === 'Enter') location.href = home; });
  }
  function link() {
    backLink(document.querySelector('.stages .stage-first') || document.querySelector('.stages .stage'));
    backLink(document.querySelector('.rail-title'));
    stepLinks();
    fileLinks();
    statusLine();
    /* He asked to see the whole text: the post preview opens in full, with no "…more" to press. */
    [].forEach.call(document.querySelectorAll('details.li-details'), function (d) { d.open = true; });
    /* A page written before 2.0.4 lets the post card shrink to the height of its column and hide the rest, so
       the opened post was cut off with nothing to scroll. The card keeps its full height and the column scrolls. */
    [].forEach.call(document.querySelectorAll('article.li, .li'), function (c) { c.style.flexShrink = '0'; });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', link); else link();
})();
