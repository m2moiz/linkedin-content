/* Added by the board server to each 1.8.0 page it serves. The page's buttons send to the board
   instead of the clipboard, and the first stage and the week title lead back to the week board. */
(function () {
  'use strict';
  var me = document.currentScript;
  var find = function (s) { var m = /[?&]t=([^&#]+)/.exec(s || ''); return m ? m[1] : ''; };
  var T = find(me && me.src) || find(location.search);
  var page = (me && me.getAttribute('data-page')) || decodeURIComponent(location.pathname.replace(/^\/page\//, ''));
  var home = '/?t=' + T;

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
  take();
  window.addEventListener('load', function () { take(); setTimeout(take, 300); });

  /* The other pages of the same post, and files of his the page points at, open through the board. */
  var dir = page.indexOf('/') > 0 ? page.slice(0, page.lastIndexOf('/')) : '';
  var STEPS = [[/^drafts/i, 'pick-text.html'], [/^refining/i, 'refining.html'], [/^visual assets/i, 'pick-visual.html'], [/^finished/i, 'ready.html']];
  function stepLinks() {
    if (!dir) return;
    [].forEach.call(document.querySelectorAll('.stages .stage'), function (el) {
      var words = (el.textContent || '').trim();
      STEPS.forEach(function (s) {
        var url = '/page/' + dir + '/' + s[1] + '?t=' + T;
        if (!s[0].test(words) || page.slice(-s[1].length) === s[1] || el.getAttribute('data-board-link')) return;
        fetch(url, { method: 'GET' }).then(function (r) {
          if (!r.ok) return;
          el.setAttribute('data-board-link', '1');
          el.setAttribute('role', 'link');
          el.setAttribute('tabindex', '0');
          el.style.cursor = 'pointer';
          el.style.textDecoration = 'underline';
          el.style.textUnderlineOffset = '3px';
          el.addEventListener('click', function () { location.href = url; });
          el.addEventListener('keydown', function (e) { if (e.key === 'Enter') location.href = url; });
        }, function () {});
      });
    });
  }
  function fileLinks() {
    if (!dir) return;
    [].forEach.call(document.querySelectorAll('a[href^="file:"]'), function (a) {
      var h = decodeURIComponent(a.getAttribute('href')), at = h.indexOf('/' + dir + '/');
      if (at < 0) return;
      a.setAttribute('href', '/page/' + h.slice(at + 1) + '?t=' + T);
      a.setAttribute('target', '_blank');
    });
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
    /* He asked to see the whole text: the post preview opens in full, with no "…more" to press. */
    [].forEach.call(document.querySelectorAll('details.li-details'), function (d) { d.open = true; });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', link); else link();
})();
