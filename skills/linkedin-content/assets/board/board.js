/* The week board. It draws the state the server gives it and sends actions back. It keeps no state of its
   own beyond what is open on screen, and talks to nothing but its own server. */
(function () {
'use strict';
var $ = function (s, r) { return (r || document).querySelector(s); };
var $$ = function (s, r) { return [].slice.call((r || document).querySelectorAll(s)); };
var esc = function (t) { return String(t == null ? '' : t).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };
var T = ($('meta[name="board-token"]') || {}).content || '';
var NAMES = { sun: 'Sunday', mon: 'Monday', tue: 'Tuesday', wed: 'Wednesday', thu: 'Thursday', fri: 'Friday', sat: 'Saturday' };
var ORDER = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
var MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
var WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
var READY = ['draft_ready', 'text_approved', 'visual_ready', 'ready', 'posted'];
var GO = 'Saved. Type go in Claude to start.';
var WAIT_MS = 4000;

var S = null;                 // the last state from the server
var UI = { week: 'next', panel: '', open: {}, moving: {}, adding: {}, answering: {}, saved: false, offline: false, seen: {}, told: {}, switching: false };
var es = null, retry = 0, lastAct = {}, focusId = '';

/* ---------- small helpers ---------- */
function morph(el, html) { if (window.Idiomorph) Idiomorph.morph(el, html, { morphStyle: 'innerHTML', ignoreActiveValue: true }); else el.innerHTML = html; }
function date(iso) { var p = String(iso).split('-'); return new Date(+p[0], +p[1] - 1, +p[2]); }
function dayNum(d) { return date(d.date).getDate(); }
function month(iso) { return MONTHS[date(iso).getMonth()]; }
function longDate(iso) { var d = date(iso); return WEEKDAYS[d.getDay()] + ' ' + d.getDate() + ' ' + MONTHS[d.getMonth()]; }
function days() { return (S && S.days) || []; }
function day(k) { return days().filter(function (d) { return d.key === k; })[0]; }
function find(id) { var r = null; days().forEach(function (d) { d.ideas.forEach(function (i) { if (i.id === id) r = { d: d, i: i }; }); }); return r; }
function pickOf(d) { return d.ideas.filter(function (i) { return i.state === 'picked'; })[0]; }
function waiting(kind, k, id) { return ((S && S.waiting) || []).filter(function (w) { return w.kind === kind && (!k || w.day === k) && (!id || w.idea_id === id); })[0]; }
function late(w) { return !w.taken && UI.seen[w.id] && Date.now() - UI.seen[w.id] >= WAIT_MS; }
function pageUrl(p) { return '/page/' + String(p).split('/').map(encodeURIComponent).join('/') + '?t=' + T; }
function toast(t) { var el = $('#toast'); el.textContent = t; el.classList.add('on'); clearTimeout(el._t); el._t = setTimeout(function () { el.classList.remove('on'); }, Math.max(2800, Math.min(7000, t.length * 60))); }

function stateOf(d) {
  var s = d.status;
  if (s === 'posted') return ['ready', 'Posted'];
  if (s === 'ready') return ['ready', 'Ready to post'];
  if (s === 'visual_ready') return ['ready', 'Visual ready'];
  if (s === 'text_approved') return ['ready', 'Text approved'];
  if (s === 'draft_ready') return ['ready', 'Draft ready'];
  if (s === 'writing') return ['work', 'Writing…'];
  if (waiting('more_ideas', d.key)) return ['work', 'New ideas…'];
  if (pickOf(d)) return ['picked', d.note === 'not finished' ? 'Not finished' : 'Picked'];
  return ['', 'To pick'];
}
function bandOf(d) {
  var s = d.status;
  if (s === 'posted') return 'Posted';
  if (s === 'ready') return 'Your pick · ready to post';
  if (s === 'visual_ready') return 'Your pick · visual ready';
  if (s === 'text_approved') return 'Your pick · text approved';
  if (s === 'draft_ready') return 'Your pick · draft ready';
  if (s === 'writing') return 'Your pick · writing…';
  return d.note === 'not finished' ? 'Your pick · not finished' : 'Your pick';
}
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
function status() {
  var w = (S.waiting || []);
  if (S.doing && S.doing.kind) return { busy: true, text: doingWords(S.doing) };
  if (w.some(late)) return { busy: false, go: true, text: GO };
  if (w.length) return { busy: true, text: 'Claude is starting…' };
  return { busy: false, text: 'Claude is waiting for you' };
}

/* ---------- drawing ---------- */
function cardHtml(d, i) {
  var picked = i.state === 'picked', any = !!pickOf(d), work = d.status === 'writing', id = esc(i.id), dis = work ? ' disabled' : '';
  if (any && !picked) return '<div class="alt" id="c' + id + '"><span>' + esc(i.hook) + '</span><button class="b b-quiet" id="pick-' + id + '" data-a="pick" data-id="' + id + '"' + dis + '>Pick this instead</button></div>';
  var isReady = picked && READY.indexOf(d.status) >= 0;
  var h = '<article class="card' + (picked ? ' picked' : '') + (isReady ? ' ready' : '') + '" id="c' + id + '" data-id="' + id + '">';
  if (picked) h += '<div class="band' + (work ? ' work' : '') + '">' + bandOf(d) + '</div>';
  var plainTag = i.own || i.changed || i.moved_from || !i.recommended;
  var tag = i.own ? 'Your idea' : i.changed ? 'Changed as you asked' : i.moved_from && NAMES[i.moved_from] ? 'Moved from ' + NAMES[i.moved_from] : i.recommended ? 'Recommended' : '';
  var open = !!UI.open[i.id];
  h += '<div class="tagrow"><span class="tag' + (plainTag ? ' plain' : '') + '">' + tag + '</span><button class="lk" id="why-' + id + '" data-a="open" data-id="' + id + '" aria-expanded="' + open + '">' + (open ? 'Hide' : 'Why this?') + '</button></div>';
  h += '<p class="hook">' + esc(i.hook) + '</p>';
  var src = /^https?:\/\//i.test(i.source_url || '') ? '<a href="' + esc(i.source_url) + '" target="_blank" rel="noopener noreferrer">' + esc(i.from || 'the source') + '</a>' : esc(i.from);
  var meta = [i.from || /^https?:/i.test(i.source_url || '') ? 'From ' + src : '', esc(i.format)].filter(Boolean).join(' · ');
  if (meta) h += '<p class="meta">' + meta + '</p>';
  if (i.answer) h += '<div class="answered">You answered: "' + esc(i.answer) + '". Saved for Claude.</div>';
  else if (UI.answering[i.id]) h += '<div class="ansbox"><div class="needs">' + esc(i.needs) + '</div><textarea id="ans-' + id + '" aria-label="Your answer" placeholder="One or two lines" maxlength="2000"></textarea><div class="acts"><button class="b b-primary" data-a="saveanswer" data-id="' + id + '">Save my answer</button><button class="b b-quiet" data-a="answer" data-id="' + id + '">Cancel</button></div></div>';
  else if (i.needs) h += '<div class="needs">' + esc(i.needs) + '<button class="b b-std" id="answer-' + id + '" data-a="answer" data-id="' + id + '">Answer</button></div>';
  if (open) {
    h += '<div class="more"><span class="why">' + esc(i.why) + '</span>' + (i.why_now ? '<b>Why now</b>' + esc(i.why_now) : '') + (i.you_add ? '<b>What you add</b>' + esc(i.you_add) : '');
    if (waiting('change_idea', null, i.id)) h += '<div class="loading chg">Claude is changing this idea…<div class="prog"><b></b></div></div>';
    else h += '<div class="chg"><textarea id="chg-' + id + '" aria-label="Tell Claude how to change this idea" placeholder="Change this idea: tell Claude how" maxlength="2000"' + dis + '></textarea><button class="b b-std" data-a="change" data-id="' + id + '"' + dis + '>Change this idea</button></div>';
    h += '</div>';
  }
  if (work && picked) h += '<div class="prog"><b></b></div>';
  if (UI.moving[i.id]) {
    h += '<div class="movebox"><span>Move this to</span>' + days().filter(function (x) { return x.key !== d.key; }).map(function (x) { return '<button class="b b-std" data-a="moveto" data-id="' + id + '" data-k="' + x.key + '">' + NAMES[x.key].slice(0, 3) + ' ' + dayNum(x) + '</button>'; }).join('') + '<button class="b b-quiet" data-a="move" data-id="' + id + '">Cancel</button></div>';
  } else if (picked) {
    h += '<div class="acts">' + (isReady && d.page ? '<a class="b b-ready" id="read-' + d.key + '" href="' + esc(pageUrl(d.page)) + '">Read the draft</a>' : '') +
      (d.status === 'ready' ? '<button class="b b-std" id="posted-' + d.key + '" data-a="posted" data-k="' + d.key + '">I posted it</button>' : '') +
      '<button class="b b-quiet" id="move-' + id + '" data-a="move" data-id="' + id + '"' + dis + '>Move</button><button class="b b-quiet" id="unpick-' + id + '" data-a="unpick" data-id="' + id + '"' + dis + '>Change my pick</button>' +
      (d.status === 'posted' ? '<button class="lk" id="notposted-' + d.key + '" data-a="notposted" data-k="' + d.key + '">Not posted after all</button>' : '') + '</div>';
  } else {
    h += '<div class="acts"><button class="b ' + (i.recommended && !i.moved_from ? 'b-primary' : 'b-std') + '" id="pick-' + id + '" data-a="pick" data-id="' + id + '">Pick</button><button class="b b-quiet" id="move-' + id + '" data-a="move" data-id="' + id + '">Move</button></div>';
  }
  return h + '</article>';
}
function laneHtml(d) {
  var st = stateOf(d), w = NAMES[d.key], work = d.status === 'writing', loading = waiting('more_ideas', d.key);
  var h = '<section class="lane" id="lane-' + d.key + '" data-k="' + d.key + '" aria-label="' + w + ' ' + dayNum(d) + '"><div class="lane-head"><span class="d">' + dayNum(d) + '</span><span class="w">' + w + '</span><span class="st ' + st[0] + '">' + st[1] + '</span></div>' + (d.theme ? '<p class="theme">' + esc(d.theme) + '</p>' : '');
  if (UI.adding[d.key]) h += '<div class="addbox"><textarea id="add-' + d.key + '" placeholder="For example: feature my webinar" data-add="' + d.key + '" aria-label="Your idea for ' + w + '" maxlength="2000"></textarea><div class="acts"><button class="b b-primary" data-a="saveadd" data-k="' + d.key + '">Add it to ' + w + '</button><button class="b b-quiet" data-a="add" data-k="' + d.key + '">Cancel</button></div></div>';
  else h += '<button class="b b-quiet own" id="own-' + d.key + '" data-a="add" data-k="' + d.key + '"' + (work ? ' disabled' : '') + '>+ My own idea</button>';
  h += '<div class="stack" id="stack-' + d.key + '" data-k="' + d.key + '">' + d.ideas.filter(function (i) { return i.state === 'picked'; }).concat(d.ideas.filter(function (i) { return i.state !== 'picked'; })).map(function (i) { return cardHtml(d, i); }).join('') + '</div>';
  if (!d.ideas.length && !loading) h += '<p class="none">No ideas yet. Add your own, or ask for three.</p>';
  if (loading) h += '<div class="loading">' + (late(loading) ? GO : 'Claude is writing three other ideas…') + '<div class="prog"><b></b></div></div>';
  else h += '<button class="b b-quiet more3" id="more-' + d.key + '" data-a="more" data-k="' + d.key + '"' + (work ? ' disabled' : '') + '>↻ Three other ideas</button>';
  return h + '</section>';
}
function radarLine() {
  var r = S.radar || {};
  if (!r.date) return 'No Radar digest was found in your radar folder.';
  return 'Your Radar digest is from ' + date(r.date).getDate() + ' ' + month(r.date) + (r.age_days != null ? ', ' + r.age_days + ' day' + (r.age_days === 1 ? '' : 's') + ' old' : '') + '.';
}
function panelHtml() {
  var cfg = S.settings, done = function (a) { return '<div class="end"><button class="b b-primary" data-a="' + a + '">Done</button></div>'; };
  if (UI.panel === 'days') {
    return '<div class="panel" id="panel"><div><h2>Which days do you post?</h2><div class="days">' + ORDER.map(function (k) { return '<button class="b b-std" id="day-' + k + '" aria-pressed="' + !!cfg.days[k] + '" data-a="toggleday" data-k="' + k + '">' + NAMES[k].slice(0, 3) + '</button>'; }).join('') + '</div></div><div><h2>The week starts on</h2><div class="days">' + ['sun', 'mon', 'sat'].map(function (k) { return '<button class="b b-std" id="start-' + k + '" aria-pressed="' + (cfg.week_start === k) + '" data-a="startday" data-k="' + k + '">' + NAMES[k] + '</button>'; }).join('') + '</div></div><div class="end"><p>Kept for every week.</p><button class="b b-primary" data-a="days">Done</button></div></div>';
  }
  if (UI.panel === 'sources') {
    var s = S.sources || {}, r = S.radar || {}, yes = '<span class="yes">found</span>', no = function (t) { return '<span class="no">' + t + '</span>'; };
    var li = '<li><span><b>Your Radar digest</b>' + (r.date ? ' of ' + date(r.date).getDate() + ' ' + month(r.date) + (r.age_days != null ? ', ' + r.age_days + ' day' + (r.age_days === 1 ? '' : 's') + ' old' : '') : '') + '</span> ' + (r.date ? yes : no('none in your radar folder')) + '</li>';
    li += '<li><span><b>Your inbox</b>: links and notes you saved for Claude. ' + (s.inbox ? s.inbox + ' item' + (s.inbox > 1 ? 's' : '') : 'Nothing new') + '</span></li>';
    li += '<li><span><b>Your bench</b>: drafts you did not use. ' + (s.bench ? s.bench + ' set' + (s.bench > 1 ? 's' : '') + ' kept' : 'Empty') + '</span></li>';
    li += '<li><span><b>Your course notes</b> (guidance folder)' + ((s.guidance || []).length ? ': ' + s.guidance.map(esc).join(', ') : '') + '</span> ' + ((s.guidance || []).length ? yes : no('no files found')) + '</li>';
    li += '<li><span><b>Other folders of yours</b>: course or training material Claude should read every week.' + ((s.linked || []).length ? '' : ' None linked yet.') + '</span> ' +
      (waiting('link_folder') ? '<span class="no">Claude is asking you in the chat…</span>' : '<button class="b b-std" id="link-folder" data-a="linkfolder"' + (S.read_only ? ' disabled' : '') + '>Link a folder</button>') + '</li>';
    if (s.settings_md) {
      li += (s.linked || []).map(function (f) { return '<li><span><b>Linked folder</b> ' + esc(f.path) + (f.note ? ': ' + esc(f.note) : '') + '</span> ' + (f.found ? yes : no('not found')) + '</li>'; }).join('');
      li += '<li><span><b>Your meeting notes</b> (Granola)</span> ' + (s.granola === 'connected' ? '<span class="yes">connected</span>' : no('not connected')) + '</li>';
    }
    return '<div class="panel" id="panel"><div class="grow"><h2>What Claude reads for your week</h2><ul class="srcs">' + li + '</ul></div>' + done('sources') + '</div>';
  }
  if (UI.panel === 'how') {
    return '<div class="panel" id="panel"><div class="grow"><h2>How it works, in your own steps</h2><ul class="how"><li><b>Listen</b><span>Your Radar digest, your inbox, your course folders. Listed under Sources.</span></li><li><b>Propose</b><span>This board: three ideas for each day you post. You pick, move, add your own.</span></li><li><b>Create</b><span>"Write my drafts": three drafts and a visual for every picked day, in one run.</span></li><li><b>Critique</b><span>A separate critic scores it against your scorecard. A separate fact checker reads every source.</span></li><li><b>Clean</b><span>The humanizer, every time, as its own step.</span></li><li><b>Publish</b><span>You read, change what you want, and post it yourself. Claude never opens LinkedIn.</span></li></ul><p class="how-end">You step in three times: picking, reading the draft, posting.</p></div>' + done('how') + '</div>';
  }
  return '';
}
function missedHtml(ds) {
  return ((S && S.missed) || []).map(function (m) {
    var k = m.key, w = NAMES[k] + ' ' + date(m.date).getDate();
    var h = '<div class="note missed" id="missed-' + k + '"><b>' + w + ' · not posted.</b> ' + (m.page ? 'The draft is still usable.' : 'Nothing was written for it yet.') +
      '<p class="hook">' + esc(m.hook) + '</p><div class="acts">';
    if (m.page) h += '<a class="b b-ready" id="missed-read-' + k + '" href="' + esc(pageUrl(m.page)) + '">Read the draft</a>';
    if (UI.moving['missed-' + k]) {
      h += ds.length ? '<span>Move it to</span>' + ds.map(function (x) { return '<button class="b b-std" data-a="missto" data-id="' + esc(m.idea_id) + '" data-k="' + x.key + '">' + NAMES[x.key].slice(0, 3) + ' ' + dayNum(x) + '</button>'; }).join('') : '<span>No posting day is left this week.</span>';
      h += '<button class="b b-quiet" data-a="missmove" data-k="' + k + '">Cancel</button>';
    } else {
      h += '<button class="b b-std" id="missed-move-' + k + '" data-a="missmove" data-k="' + k + '">Move it to another day</button><button class="b b-quiet" id="missed-drop-' + k + '" data-a="missdrop" data-k="' + k + '">Drop it</button>';
    }
    return h + '</div></div>';
  }).join('');
}
function mixLine(n) {
  var c = S.mix || { top: 0, middle: 0, bottom: 0 };
  if (n < 2) return '';
  var miss = ['top', 'middle', 'bottom'].filter(function (k) { return !c[k]; });
  return '<p class="mix">Mix of your picks: ' + c.top + ' top, ' + c.middle + ' middle, ' + c.bottom + ' bottom of funnel.' + (n >= 3 && miss.length ? ' <b>No ' + miss[0] + '-of-funnel post yet.</b>' : '') + '</p>';
}
function headHtml(ds, full) {
  var first = ds[0], last = ds[ds.length - 1], thisWeek = S.which === 'this', asked = UI.week === 'this';
  var title = thisWeek ? 'Rest of this week' : first ? 'Week of ' + dayNum(first) + ' ' + month(first.date) : 'Next week';
  var range = first ? NAMES[first.key] + ' ' + dayNum(first) + (month(first.date) !== month(last.date) ? ' ' + month(first.date) : '') + ' to ' + NAMES[last.key] + ' ' + dayNum(last) + ' ' + month(last.date) + ' · ' : '';
  var h = '<header class="bar">';
  if (UI.offline) h += '<div class="note amber" id="offline" role="alert"><b>The board is not connected.</b> Your picks are saved. Press "Open the week board" above the prompt.</div>';
  h += '<div class="bar-1"><div><h1>' + title + '</h1><p class="when">' + range + 'today is ' + longDate(S.today) + '</p></div><span class="sp"></span><div class="tools"><div class="seg2"><button class="b b-std" id="wk-this" aria-pressed="' + asked + '" data-a="week" data-k="this">This week</button><button class="b b-std" id="wk-next" aria-pressed="' + !asked + '" data-a="week" data-k="next">Next week</button></div><button class="b b-std" id="btn-how" data-a="how" aria-expanded="' + (UI.panel === 'how') + '">How it works</button><button class="b b-std" id="btn-sources" data-a="sources" aria-expanded="' + (UI.panel === 'sources') + '">Sources</button><button class="b b-std" id="btn-days" data-a="days" aria-expanded="' + (UI.panel === 'days') + '">Days</button><span class="ver">LinkedIn content ' + esc(S.version) + '</span></div></div>';
  if (full) {
    var st = status(), n = ds.filter(pickOf).length;
    var ready = ds.filter(function (d) { return READY.indexOf(d.status) >= 0 && pickOf(d); }).length;
    var todo = ds.filter(function (d) { return d.status === 'picked' && pickOf(d); }).length;
    var writing = ds.some(function (d) { return d.status === 'writing'; }) || (S.doing && /writ|draft/.test(S.doing.kind));
    var firstReady = ds.filter(function (d) { return READY.indexOf(d.status) >= 0 && d.status !== 'posted' && pickOf(d) && d.page; })[0];
    var main = writing ? '<button class="b b-lg b-primary" id="main" disabled>Writing…</button>' :
      waiting('write_drafts') ? '<button class="b b-lg b-primary" id="main" disabled>' + (st.go ? 'Waiting for Claude' : 'Starting…') + '</button>' :
      todo > 0 ? '<button class="b b-lg b-primary" id="main" data-a="prepare">Write my drafts (' + todo + ')</button>' :
      firstReady ? '<a class="b b-lg b-ready" id="main" href="' + esc(pageUrl(firstReady.page)) + '">Read ' + NAMES[firstReady.key] + '\'s draft</a>' :
      '<button class="b b-lg b-primary" id="main" disabled title="Pick an idea first">Write my drafts</button>';
    h += '<div class="bar-2"><p class="doing' + (st.busy ? ' busy' : '') + (st.go ? ' go' : '') + '" id="doing"><i></i>' + esc(st.text) + '</p>' + (st.busy ? '<p class="keep">Keep Claude open. You can do other things.</p>' : mixLine(n)) + '<span class="sp"></span>' +
      (!writing && ds.some(function (d) { return !pickOf(d) && d.ideas.length && d.status !== 'writing'; }) ? '<button class="b b-quiet" id="recs" data-a="recs">Pick the recommended ones</button>' : '') +
      '<p class="count">' + (n ? n + ' post' + (n > 1 ? 's' : '') + ' picked' : 'Nothing picked yet') + (ready ? ', ' + ready + ' ready to read' : '') + (UI.saved ? ' · <b>Saved ✓</b>' : '') + '</p>' + main + '</div>';
    h += '<nav class="strip" aria-label="Days">' + ds.map(function (d) { var s = stateOf(d); return '<button class="b b-quiet" id="jump-' + d.key + '" data-a="jump" data-k="' + d.key + '"><span class="dot ' + s[0] + '"></span>' + NAMES[d.key].slice(0, 3) + ' ' + dayNum(d) + ' · ' + s[1] + '</button>'; }).join('') + '</nav>';
  }
  if (S.radar && S.radar.warn) h += '<div class="warn" id="radar-warn"><span><b>Your Radar digest is ' + S.radar.age_days + ' days old.</b> These ideas may miss this week\'s news.</span><button class="b b-std" data-a="radar" data-k="run">Run my Radar first</button><button class="b b-quiet" id="radar-ok" data-a="radar" data-k="ok">Carry on</button></div>';
  (S.problems || []).forEach(function (p) { h += '<div class="warn" role="alert"><span><b>' + esc(p) + '</b>' + (S.read_only ? '' : ' Nothing of yours was changed.') + '</span></div>'; });
  return h + '</header>';
}
function emptyHtml(ds) {
  if (!ds.length) return '<div class="empty" id="empty"><h2>No posting days are left this week</h2><p>Today is ' + longDate(S.today) + '.</p><button class="b b-lg b-primary" id="go-next" data-a="week" data-k="next">Go to next week</button></div>';
  var w = waiting('plan_week'), st = status(), h = '<div class="empty" id="empty"><h2>No plan for ' + (S.which === 'this' ? 'this' : 'next') + ' week yet</h2><p>' + radarLine() + '</p>';
  if (S.doing && S.doing.kind) h += '<div class="loading">' + esc(st.text) + '<div class="prog"><b></b></div></div><p>Keep Claude open. You can do other things.</p>';
  else if (w && late(w)) h += '<p class="doing go" id="doing"><i></i>' + GO + '</p>';
  else if (w) h += '<div class="loading" id="doing">Claude is starting…<div class="prog"><b></b></div></div>';
  else h += '<button class="b b-lg b-primary" id="plan" data-a="plan"' + (S.read_only ? ' disabled' : '') + '>Plan my week</button>';
  return h + '</div>';
}
function render() {
  if (!S) { if (UI.offline) morph($('#board'), '<div class="empty"><div class="note amber" id="offline" role="alert"><b>The board is not connected.</b> Your picks are saved. Press "Open the week board" above the prompt.</div></div>'); return; }
  var ds = days(), np = S.not_picked || [];
  var blank = !ds.length || !ds.some(function (d) { return d.ideas.length; });
  var h = headHtml(ds, !blank) + panelHtml() + missedHtml(ds);
  if (blank) h += emptyHtml(ds);
  else h += '<div class="lanes" id="lanes" style="--n:' + ds.length + '">' + ds.map(laneHtml).join('') + '</div>';
  if (np.length && !blank) h += '<details class="np" id="np" open><summary>Ideas you did not pick (' + np.length + ')</summary><ul>' + np.map(function (x, n) { return '<li><span>' + esc(x.idea.hook) + '</span><button class="b b-quiet" data-a="putback" data-id="' + n + '">Put back on ' + (NAMES[x.day] || 'the board') + '</button></li>'; }).join('') + '</ul></details>';
  /* The drawing leaves the text of the element that has the focus as it was, so a pressed button would keep
     its old label ("Why this?" where it should read "Hide"). The focus is taken off and given back after. */
  var had = document.activeElement;
  if (had && had.tagName === 'BUTTON' && had.id && $('#board').contains(had)) { if (!focusId) focusId = had.id; had.blur(); }
  morph($('#board'), h);
  $$('#board .stack').forEach(function (el) {
    if (el._s || !window.Sortable) return;
    el._s = Sortable.create(el, { group: 'days', animation: 150, forceFallback: true, fallbackTolerance: 4, draggable: '.card', filter: 'button,a,textarea', preventOnFilter: false, ghostClass: 'sortable-ghost', dragClass: 'sortable-drag',
      onEnd: function (e) { var id = e.item.dataset.id, k = e.to.dataset.k; if (e.to !== e.from) moveTo(id, k); else render(); } });
  });
  ((S.waiting) || []).forEach(function (w) { if (late(w) && !UI.told[w.id]) { UI.told[w.id] = 1; toast(GO); } });
  if (focusId) { var f = document.getElementById(focusId); if (f) f.focus({ preventScroll: true }); focusId = ''; }
}

/* ---------- talking to the server ---------- */
function api(path, body) {
  var opt = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  return fetch(path + (path.indexOf('?') < 0 ? '?' : '&') + 't=' + T, opt).then(function (r) {
    return r.json().then(function (j) { return { status: r.status, body: j }; }, function () { return { status: r.status, body: null }; });
  });
}
function see(id) { if (!UI.seen[id]) { UI.seen[id] = Date.now(); setTimeout(render, WAIT_MS + 60); } }
function setState(s) {
  S = s; UI.switching = false;
  (s.waiting || []).forEach(function (w) { see(w.id); });
  render();
}
function send(action, okWords, after) {
  action.week = S.which;  // the week on screen, which is the one he means
  return api('/action', action).then(function (r) {
    if (r.status === 200 && r.body && r.body.ok) {
      UI.saved = true;
      if (r.body.event_id) see(r.body.event_id);
      if (after) after(r.body);
      if (okWords) toast(okWords);
      if (!es || es.readyState !== 1) load(); else render();
      return true;
    }
    toast((r.body && r.body.why) || (r.status === 403 ? 'This link to the board has expired. Press "Open the week board" in Claude.' : 'The board could not save that. Try again.'));
    render();
    return false;
  }, function () {
    setOffline(true);
    toast('Not saved: the board is not connected.');
    return false;
  });
}
function load() { return api('/state?week=' + UI.week).then(function (r) { if (r.status === 200) setState(r.body); }, function () { setOffline(true); }); }
function setOffline(v) { if (UI.offline !== v) { UI.offline = v; render(); } }
function connect() {
  if (es) es.close();
  clearTimeout(retry);
  es = new EventSource('/stream?week=' + UI.week + '&t=' + T);
  es.onmessage = function (e) { UI.offline = false; setState(JSON.parse(e.data)); };
  es.onerror = function () { setOffline(true); if (es.readyState === 2) retry = setTimeout(connect, 5000); };
}

/* ---------- what he does ---------- */
function moveTo(id, k) {
  var f = find(id), t = day(k);
  if (!f || !t) { render(); return; }
  UI.moving[id] = false; focusId = 'move-' + id;
  send({ type: 'move', idea_id: id, to_day: k }, 'Moved to ' + NAMES[k] + ' ' + dayNum(t) + '. Saved.');
}
function setDays(change) {
  var cfg = S.settings, d = {}, start = cfg.week_start;
  ORDER.forEach(function (k) { d[k] = !!cfg.days[k]; });
  change(d, function (s) { start = s; });
  send({ type: 'set_days', days: d, week_start: start });
}
function act(a, id, k) {
  if (!S) return;
  var now = Date.now(), f = id && a !== 'putback' ? find(id) : null, d = k && a !== 'week' && a !== 'radar' ? day(k) : f && f.d;
  if ((a === 'pick' || a === 'unpick') && d && now - (lastAct[d.key] || 0) < 450) return;
  if (a === 'open') { UI.open[id] = !UI.open[id]; focusId = 'why-' + id; }
  else if (a === 'pick') { lastAct[d.key] = now; focusId = 'unpick-' + id; send({ type: 'pick', day: d.key, idea_id: id }, NAMES[d.key] + ': picked. Saved.' + (READY.indexOf(d.status) >= 0 ? ' The draft written for the earlier pick is set aside.' : '')); return; }
  else if (a === 'unpick') { lastAct[d.key] = now; focusId = 'pick-' + id; send({ type: 'unpick', day: d.key }, NAMES[d.key] + ': pick removed. Saved.'); return; }
  else if (a === 'move') { UI.moving[id] = !UI.moving[id]; focusId = 'move-' + id; }
  else if (a === 'moveto') { moveTo(id, k); return; }
  else if (a === 'missmove') { UI.moving['missed-' + k] = !UI.moving['missed-' + k]; focusId = 'missed-move-' + k; }
  else if (a === 'missto') { var to = day(k); send({ type: 'move', idea_id: id, to_day: k }, 'Moved to ' + NAMES[k] + (to ? ' ' + dayNum(to) : '') + '. Saved.'); return; }
  else if (a === 'missdrop') { UI.moving['missed-' + k] = false; send({ type: 'unpick', day: k }, NAMES[k] + ': dropped. Saved.'); return; }
  else if (a === 'linkfolder') { send({ type: 'link_folder' }, 'Claude will ask you for the folder in the chat.'); return; }
  else if (a === 'add') { UI.adding[k] = !UI.adding[k]; focusId = UI.adding[k] ? 'add-' + k : 'own-' + k; }
  else if (a === 'saveadd') {
    var box = $('[data-add="' + k + '"]'), t = box ? box.value : '';
    if (!t.trim()) { toast('Type your idea first.'); return; }
    send({ type: 'own_idea', day: k, text: t }, 'Your idea is ' + NAMES[k] + '\'s pick. Saved.', function () { UI.adding[k] = false; focusId = 'own-' + k; });
    return;
  }
  else if (a === 'answer') { UI.answering[id] = !UI.answering[id]; focusId = UI.answering[id] ? 'ans-' + id : 'answer-' + id; }
  else if (a === 'saveanswer') {
    var av = ($('#ans-' + CSS.escape(id)) || {}).value || '';
    if (!av.trim()) { toast('Type your answer first.'); return; }
    send({ type: 'answer', idea_id: id, text: av }, 'Your answer is saved for Claude.', function () { UI.answering[id] = false; });
    return;
  }
  else if (a === 'change') {
    var cv = ($('#chg-' + CSS.escape(id)) || {}).value || '';
    if (!cv.trim()) { toast('Type how to change it first.'); return; }
    send({ type: 'change_idea', idea_id: id, text: cv });
    return;
  }
  else if (a === 'more') { send({ type: 'more_ideas', day: k }); return; }
  else if (a === 'recs') { focusId = 'main'; send({ type: 'pick_recommended' }, 'Recommended idea picked for every open day. Saved.'); return; }
  else if (a === 'putback') { var it = (S.not_picked || [])[+id]; send({ type: 'put_back', index: +id }, it ? 'Back on ' + (NAMES[it.day] || 'the board') + '.' : ''); return; }
  else if (a === 'days' || a === 'sources' || a === 'how') { UI.panel = UI.panel === a ? '' : a; focusId = 'btn-' + a; }
  else if (a === 'toggleday') { focusId = 'day-' + k; setDays(function (dd) { dd[k] = !dd[k]; }); return; }
  else if (a === 'startday') { focusId = 'start-' + k; setDays(function (dd, start) { start(k); }); return; }
  else if (a === 'week') { if (UI.week !== k) { UI.week = k; UI.panel = ''; UI.saved = false; UI.switching = true; connect(); } focusId = 'wk-' + k; }
  else if (a === 'radar') {
    if (k === 'run') { toast('Run your Radar as you do today, then press Plan my week again.'); return; }
    send({ type: 'radar_ok' }); return;
  }
  else if (a === 'jump') {
    var lane = document.getElementById('lane-' + k), L = $('#lanes');
    if (lane && L) { L.scrollTo({ left: lane.offsetLeft - L.offsetLeft - 16, behavior: 'smooth' }); $('#app').scrollTo({ top: 0, behavior: 'smooth' }); lane.classList.add('flash'); setTimeout(function () { lane.classList.remove('flash'); }, 900); }
    return;
  }
  else if (a === 'prepare') { send({ type: 'write_drafts' }); return; }
  else if (a === 'plan') { send({ type: 'plan_week' }); return; }
  else if (a === 'posted') { send({ type: 'posted', day: k }, NAMES[k] + ': marked as posted.'); return; }
  else if (a === 'notposted') { send({ type: 'not_posted', day: k }, NAMES[k] + ': not posted. Saved.'); return; }
  render();
}

$('#board').addEventListener('click', function (e) {
  var b = e.target.closest('[data-a]');
  if (!b || b.disabled) return;
  act(b.dataset.a, b.dataset.id, b.dataset.k);
});
$('#board').addEventListener('keydown', function (e) {
  if (e.key !== 'Enter' || e.shiftKey) return;
  var t = e.target;
  if (t.matches('textarea[data-add]')) { e.preventDefault(); act('saveadd', null, t.dataset.add); }
  else if (t.id && t.id.indexOf('ans-') === 0) { e.preventDefault(); act('saveanswer', t.id.slice(4)); }
  else if (t.id && t.id.indexOf('chg-') === 0) { e.preventDefault(); act('change', t.id.slice(4)); }
});
window.addEventListener('pageshow', function (e) { if (e.persisted) connect(); });
connect();
})();
