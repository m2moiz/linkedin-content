/* Added by the board server to each 1.8.0 page it serves. The page's buttons send to the board
   instead of the clipboard, and the first stage and the week title lead back to the week board. */
(function () {
  'use strict';
  var me = document.currentScript;
  var find = function (s) { var m = /[?&]t=([^&#]+)/.exec(s || ''); return m ? m[1] : ''; };
  var T = find(me && me.src) || find(location.search);
  var page = (me && me.getAttribute('data-page')) || decodeURIComponent(location.pathname.replace(/^\/page\//, ''));
  var home = '/?t=' + T;

  window.PC = window.PC || {};
  PC.can = 'available';
  PC.post = function (text, btn) {
    var label = btn ? ((btn.querySelector && btn.querySelector('.lbl')) || btn) : null;
    var say = function (words) {
      if (label) label.textContent = words;
      if (btn && btn.classList) btn.classList.add('copied');
    };
    fetch('/say?t=' + T, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: String(text), page: page })
    }).then(function (r) { return r.json(); }).then(function (j) {
      say(j && j.ok ? 'Sent to Claude' : (j && j.why) || 'Not sent. Copy it for the chat.');
    }, function () {
      say('Not sent: the board is not connected. Copy it for the chat.');
    });
  };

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
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', link); else link();
})();
