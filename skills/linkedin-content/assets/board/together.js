/* One post, written together with Claude: the text on the left, Claude's question or a source on the right.
   The server owns the post (GET and POST /live). This file draws it, and keeps only what is local: the line he has
   selected, the source he is reading and words he has not saved yet. */
window.Together = (() => {
  'use strict'
  let h // helpers of the board: root, api, esc, ext, byline, when, home, gone, next, hint
  let date = '', V = null, at = 0, turn = 0, lost = false
  let sel = null, src = null, telling = false, typing = null, noting = false, trouble = '', chain = Promise.resolve()
  let keys = {}, fresh = new Set(), docs = new Map(), copied = '', picture = false, heard = '', titled = '', faced = '', marks = false, asking = false, late = false
  let stands = '', shifted = { at: -1e6, was: [] }, wanted = '', questioned = '' // the question on the screen, what stood in the panel before it changed by itself, the picture he asked for under a question, what Claude asked about the picture
  let news = '', base = '', aim = '', came = '', noteWas = '', pressed = ['', 0] // where the focus goes after a click, where a source was opened from, the comment he began to change, the last click
  let went = '', left_ = '' // the day the post he had open went to, while another one stands here now, and the first line of the one he had open
  let sure = false, peek = false, big = -1, zoomed = null // he pressed Approve while facts are open; the better version stands in the place of his; the page of the picture he looks at in large, and the spot he zoomed in on
  let waits = 0, answered = -1e6, pressing = false, lifted = 0 // clicks on their way to the server, when the last one was answered, a finger on a button while a box has the focus
  let moved = [], theirs = '' // the lines the last change touched, and the line as it is now when somebody changed it while he was typing
  let other = false // another story was picked for this day while he had a post open here
  let along = '', going = false, hurry = false // the day his open post went to while he stayed in it, the page is on its way there, the next look at the server does not wait
  let prior = null, showing = false // the lines as they were before the last change, and he looks at what changed
  const BACK = 'The connection is back. Your last click did not arrive, so press it once more. Your words are still here.'
  let part = null, cutOff = 0, lostAt = 0 // the words he selected in a line, when a click did not arrive because the connection was gone, since when it is gone
  let nearly = false // it said "Almost here": it does not go back to seconds
  let story = '', high = [], placed = '', settled = 0, acted = 0 // the story in the editor, how far each step was, where the buttons on the right stand, when he last did something
  // What he began to type and has not sent, by story and box. A line is known by its words, so what he wrote for one line never lands
  // in another. Leaving the box, the post or the page never loses it.
  const STORE = 'half-typed', halves = new Map((() => { try { return JSON.parse(sessionStorage.getItem(STORE)) || [] } catch { return [] } })()), sending = new Set()
  const keep = (k, v, of = story) => { if (v === undefined) halves.delete(of + '|' + k); else halves.set(of + '|' + k, v); try { sessionStorage.setItem(STORE, JSON.stringify([...halves])) } catch { /* it still stays while the page is open */ } }
  const BOX = { say: () => 'say:' + V.ask, tell: () => 'tell:' + (line(sel) ? words(line(sel)) : ''), 't-note': () => 'note', 't-ask': () => 'ask', 't-pic': () => 'pic' }
  const half = (k) => halves.get(story + '|' + k)
  const forget = (k, of) => keep(k, undefined, of)
  const begun = (l) => (sending.has(words(l)) ? undefined : half('type:' + words(l)))
  const adrift = () => { // words for a line that reads differently now
    const mine = story + '|type:', now = new Set(V.lines.map(words))
    return V.here ? [...halves].filter(([k, v]) => k.startsWith(mine) && !now.has(v.base) && !sending.has(v.base) && !(typing && v.base === base)) : []
  }
  const $ = (q) => h.root.querySelector(q)
  const press = () => (isNarrow() || matchMedia('(pointer: coarse)').matches ? 'Tap' : 'Click')
  const btn = (act, label, cls = '', more = '') => '<button type="button" class="' + cls + '" data-act="' + h.esc(act) + '" ' + more + '>' + label + '</button>'
  const lines = (t) => h.esc(t).replace(/\n/g, '<br>')
  const gone = () => (performance.now() - at) / 1000
  const left = (s) => {
    const x = Math.max(0, s - gone())
    return x >= 90 ? 'about ' + Math.round(x / 60) + ' minutes' : x >= 15 ? 'about ' + Math.ceil(x / 10) * 10 + ' seconds' : x >= 8 ? 'about 10 seconds' : 'a few seconds'
  }
  function soon(label, secs) {
    nearly = secs - gone() < 1 || nearly && secs - gone() < 9
    return nearly ? (V.clock.slow ? 'A little longer than usual' : 'Almost here') : label + left(secs)
  }
  const words = (l) => l.segs.map((g) => g.x).join('')
  const line = (id) => V.lines.find((l) => l.id === id)
  const nameOf = (x) => [x.q, x.p || '', x.words || ''].join('|')
  function q() { // the question on the screen stays there until he has answered it, whatever comes in meanwhile
    if (['stopped', 'failed'].includes(V.state)) return undefined
    if (V.approved) return late ? V.queue.find((x) => ['claim', 'slips'].includes(x.q)) : undefined
    const all = V.queue.filter((x) => (x.q !== 'mine' || V.ask) && (x.q !== 'close' || V.closings.length))
    const pinned = all.find((x) => nameOf(x) === stands), isWrong = (x) => x?.q === 'claim' && claimed(x)?.c.state === 'differs'
    return pinned && !(pinned.q === 'claim' && !isWrong(pinned) && isWrong(all[0])) ? pinned : all[0] // what his own files contradict does not wait behind what nobody can prove
  }
  const isOpen = (c) => c && ['missing', 'differs'].includes(c.state)
  const doubts = () => V.lines.flatMap((l) => l.segs.map((g, n) => ({ p: l.id, l, n, words: g.x, c: g.c })).filter((y) => isOpen(y.c))) // facts nobody found a source for, asked about or not
  const hasSource = (c) => c && !!c.at
  const fromHim = (c) => c?.at?.[0] === 'Y' && !['wait', 'missing', 'differs'].includes(c.state) // what he told Claude himself: nothing to look up, so it is a line like any other
  const isRead = (c) => hasSource(c) && !fromHim(c)
  const isOwn = (g) => !!g.c && g.c.state === 'yours' && !g.c.at && /\d/.test(g.x) // a figure that stands on his word alone
  const isChanging = () => V.improving || V.lines.some((l) => l.busy)
  const isWaiting = (c) => ['wait', 'unread'].includes(c.state)
  const short = (t, most) => (t.length > most ? t.slice(0, most - 1).replace(/\s+\S*$/, '') + '…' : t)
  const asIs = () => (V.story.body.length || V.notes ? btn('story', V.notes ? 'Use my words as the post' : 'Use the story as the post') : '')
  const VISUAL = { post: 'image', carousel: 'carousel', infographic: 'infographic' }, KEY = /Mac/.test(navigator.platform) ? 'Cmd+' : 'Ctrl+', MOST = 3000

  /* ---------- the post ---------- */
  function seg(g, id, n) {
    const c = g.c
    const lit = src && src.id === id && src.x === g.x
    if (!c || fromHim(c) && !lit || ['view', 'yours'].includes(c.state) && !c.at && !isOwn(g)) return lines(g.x)
    return '<span class="src ' + (isOpen(c) ? 'none' : isWaiting(c) ? 'wait' : isOwn(g) ? 'his' : c.state === 'view' ? 'kept' : 'found') + (lit ? ' lit' : '') +
      '" data-act="line:' + id + ':' + n + '">' + lines(g.x) + '</span>'
  }
  function tools(l) {
    if (l.busy) return '<div class="tools"><span class="now"><span class="pulse"></span><span>' + (l.busy === 'fit' ? 'Claude is checking that this line fits the new hook' : 'Claude is rewriting this line') + '</span></span></div>'
    if (typing === l.id)
      return '<div class="tools">' + (theirs ? '<p class="fine was">The line now reads: ' + h.esc(theirs) + '</p>' : '') + btn('typed', 'Save', 'primary') + btn('untype', 'Cancel') + '<span class="fine keys">' + KEY + 'Enter saves too.</span></div>'
    if (telling)
      return '<div class="tools">' + (about() ? '<p class="fine was">About “' + h.esc(short(about(), 120)) + '”</p>' : '') + '<textarea id="tell" rows="2" maxlength="600" placeholder="What should change? For example: name the firm size" aria-label="What should change in ' + (about() ? 'these words' : 'this line') + '"></textarea>' +
        btn('told', 'Send to Claude', 'primary') + btn('untell', 'Cancel') + '</div>'
    const other = l.id === 'open' && !V.own ? btn('back:open', 'Other hooks') : l.id === 'close' && V.closings.length > 1 ? btn('back:close', 'Other endings') : ''
    return '<div class="tools">' + (l.segs.some((g) => isRead(g.c)) ? btn('see:' + l.id, 'Read the source', 'narrow') : '') + btn('line-shorter', 'Shorter') + btn('line-sharper', 'More direct') + other + btn('tell', 'Tell Claude', '', 'aria-label="Tell Claude about this line"') +
      btn('type', begun(l) ? 'Continue my text' : 'Edit it myself') + (V.lines.length > 1 ? btn('cut', 'Delete') : '') +
      (l.was ? '<p class="fine was">Before: ' + h.esc(l.was) + '</p>' : '') + l.segs.filter((g) => isOwn(g) && !g.c.at).map((g) => '<p class="fine was"><b>' + h.esc(g.x) + '</b> You wrote this. Claude found no source for it.</p>').join('') + l.segs.map((g, n) => (isOpen(g.c) ? doubt(l, g, n) : '')).join('') + '</div>'
  }
  const doubt = (l, g, n) => '<div class="doubt"><p class="fine"><b>' + h.esc(short(g.x, 90)) + '</b> ' + h.esc(g.c.why || 'Claude found no source for this.') + '</p>' + btn('sure:keep:' + l.id + ':' + n, 'It is right', 'link') + btn('sure:out:' + l.id + ':' + n, 'Take it out', 'link') + '</div>'
  const about = () => (telling && part && part.p === sel ? part.x : '')
  // What the last change did, in the text itself: what went is struck through and what came is marked
  function differs(was, now) {
    const a = was.match(/\S+\s*/g) || [], b = now.match(/\S+\s*/g) || [], same = (i, j) => a[i].trim() === b[j].trim()
    const long = Array.from({ length: a.length + 1 }, () => Array(b.length + 1).fill(0))
    for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--) long[i][j] = same(i, j) ? long[i + 1][j + 1] + 1 : Math.max(long[i + 1][j], long[i][j + 1])
    const kept = long[0][0], [less, more] = [a.length, b.length].sort((x, y) => x - y)
    if (kept * 5 < more * 2 && kept * 10 < less * 7) return '<del>' + lines(was) + '</del><br><ins>' + lines(now) + '</ins>' // little of it stayed: one after the other reads better
    let out = '', gone_ = '', came_ = ''
    const flush = () => { out += ((gone_ || came_) && out && !/\s$/.test(out) ? ' ' : '') + (gone_ && '<del>' + lines(gone_.trimEnd()) + '</del> ') + (came_ && '<ins>' + lines(came_.trimEnd()) + '</ins>' + (/\s$/.test(came_) ? ' ' : '')); gone_ = came_ = '' }
    for (let i = 0, j = 0; i < a.length || j < b.length;) {
      if (i < a.length && j < b.length && same(i, j)) { flush(); out += lines(b[j]); i++; j++ }
      else if (j >= b.length || i < a.length && long[i + 1][j] >= long[i][j + 1]) gone_ += a[i++]
      else came_ += b[j++]
    }
    flush()
    return out
  }
  const wentOut = () => (prior || []).filter((x) => !line(x.id) && !V.lines.some((l) => words(l) === x.x)) // lines that are not in the post any more
  const hasChange = () => !!prior && (touched().length > 0 || wentOut().length > 0)
  function was(l) { // the line as it was before, or nothing when it is the same
    const old = prior?.find((x) => x.id === l.id)
    return !showing || old?.x === words(l) || !old && prior.some((x) => x.x === words(l)) ? null : old ? old.x : ''
  }
  const struck = (after) => { // the lines that stood after this one and are gone
    if (!showing) return ''
    const gone_ = new Set(wentOut()), from = after === null ? -1 : prior.findIndex((x) => x.id === after), out = []
    if (after !== null && from < 0) return ''
    for (let n = from + 1; n < prior.length && gone_.has(prior[n]); n++) out.push(prior[n])
    return out.map((x) => '<div class="para went"><p><span class="unseen">Taken out: </span><del>' + lines(x.x) + '</del></p></div>').join('')
  }
  function post() {
    if (!V.here) {
      const head = V.openings[V.choice.open] || V.story.hook
      if (V.arriving.length)
        return V.arriving.map((t, n) => '<div class="para' + (n ? '' : ' hook') + '"><p>' + lines(t) + (n === V.arriving.length - 1 ? '<i class="caret"></i>' : '') + '</p></div>').join('')
      return '<div class="first"><p class="hook">' + lines(head) + '</p>' + (V.choice.said ? '<p class="mine">' + lines(V.choice.said) + '</p>' : '') +
        '<p class="fine">' + '<span class="now">' + (status()[2] ? '<span class="pulse"></span>' : '') + '<span>' + (V.notes ? 'Your notes. The post takes their place.' : V.story.body.length ? 'The story you picked. The post takes its place.' : 'The post appears here.') + '</span></span></p>' + V.story.body.map((t) => '<p>' + lines(t) + '</p>').join('') + '</div>'
    }
    if (peek && V.offer) return '<div class="better" tabindex="-1" role="region" aria-label="The better version"><div class="notice"><p><b>The version that scores ' + V.offer.total + '.</b> ' + (V.offer.text.some(([, isNew]) => isNew) ? 'Lines with a blue bar are different from yours.' : '') + '</p><div class="flex">' + btn('use', 'Use it', 'primary') + btn('peek', 'Back to mine') + '</div></div>' +
      V.offer.text.map(([t, isNew], n) => '<div class="para' + (n ? '' : ' hook') + (isNew ? ' new' : '') + '"><p>' + (isNew ? '<span class="unseen">Different: </span>' : '') + lines(t) + '</p></div>').join('') + '</div>'
    const now = q(), asked = src || !['claim', 'weak', 'echo'].includes(now?.q) ? [] : now.q === 'claim' ? unproven(now).map((x) => x.p) : [now.p]
    return struck(null) + V.lines.map((l, n) => {
      const on = sel === l.id, old = showing && was(l)
      const cls = ['para', n === 0 ? 'hook' : '', on ? 'on' : '', l.busy ? 'busy' : '', asked.includes(l.id) ? 'asked' : '', fresh.has(l.id) && !showing ? 'fresh' : ''].filter(Boolean).join(' ')
      return '<div class="' + cls + '"><p data-act="line:' + l.id + '" id="p-' + l.id + '" tabindex="0" role="button" aria-expanded="' + on + '" aria-label="' +
        h.esc(words(l).trim().replace(/([^.?!:…])$/, '$1.')) + ' Change this line' + (l.segs.some((g) => isRead(g.c)) ? ' or read its source' : '') + '">' +
        (l.busy && l.soft ? lines(l.soft) + '<i class="caret"></i>' : typeof old === 'string' ? (old ? differs(old, words(l)) : '<ins>' + lines(words(l)) + '</ins>') : l.segs.map((g, i) => seg(g, l.id, i)).join('')) + '</p>' + (on || l.busy ? tools(l) : begun(l) ? '<div class="tools begun"><span class="fine">You began to change this line.</span>' + btn('resume:' + l.id, 'Continue') + btn('discard:' + l.id, 'Discard', 'link') + '</div>' : '') + (V.said_at === l.id ? '<p class="notice from"><b>Claude:</b> ' + h.esc(V.said) + '</p>' : '') + '</div>' + struck(l.id)
    }).join('')
  }
  const file = (x) => h.esc(h.page(x) + '&v=' + encodeURIComponent(V.page))
  const kindNow = () => (isDrawing() ? (V.picture.show.length > 1 ? 'carousel' : 'image') : VISUAL[V.format] || 'image') // the one under the text, also while another kind is being made
  const save = (c) => '<a class="' + c + '" download href="' + file(V.picture.file) + '">Save the ' + kindNow() + '</a>'
  function media() { // under the text, where LinkedIn shows it
    const soon = V.job && V.job.state !== 'failed' && V.job.show?.length ? V.job.show : null
    if (soon) return '<figure class="shot soon"><div class="slides"' + (soon.length > 1 ? ' tabindex="0" role="group" aria-label="The first look at your ' + (VISUAL[V.format] || 'image') + ', ' + soon.length + ' pages"' : '') + '>' +
      soon.map((x, n) => '<div><img alt="' + (soon.length > 1 ? 'Page ' + (n + 1) + ' of ' + soon.length : 'The ' + (VISUAL[V.format] || 'image') + ' of this post') + '" src="' + file(x) + '"></div>').join('') + '</div><figcaption class="fine">A first look. Claude is still checking it.</figcaption></figure>'
    if (!V.picture) return ''
    const all = V.picture.show, kind = kindNow(), many = all.length > 1
    return '<figure class="shot' + (V.stale || isDrawing() ? ' old' : '') + '"><div class="slides"' + (many ? ' tabindex="0" role="group" aria-label="The ' + kind + ', ' + all.length + ' pages"' : '') + '>' +
      all.map((x, n) => btn('look:' + n, '<img alt="' + (many ? 'Page ' + (n + 1) + ' of ' + all.length : 'The ' + kind + ' of this post') + '" src="' + file(x) + '">', 'page', 'title="Make it larger"')).join('') +
      '</div><figcaption class="between fine"><span>' + (isDrawing() ? 'This is the one from before. The next one takes its place.' : V.stale ? 'It shows your earlier text.' : many ? all.length + ' pages. Scroll sideways to see them.' : '') + '</span>' + (isDrawing() ? '' : save('link')) + '</figcaption></figure>'
  }
  function below() {
    if (!V.here || peek && V.offer) return ''
    const segs = V.lines.flatMap((l) => l.segs), all = segs.filter((g) => !isOwn(g)).map((g) => g.c).filter(Boolean)
    const over = V.length > MOST ? '<p class="fine over">LinkedIn takes 3,000 characters. This post has ' + V.length.toLocaleString('en-GB') + '.</p>' : ''
    return media() + '<p class="fine legend">' + press() + ' any line to change it.' + (all.some((c) => isRead(c) && !isOpen(c) && !isWaiting(c) && c.state !== 'view') ? ' <span class="src found">Underlined</span> words have a source: ' + press().toLowerCase() + ' them to read it.' : '') +
      (segs.some(isOwn) ? ' <span class="src his">Thin underlined</span> words are your own, without a source.' : '') +
      (all.some(isOpen) ? ' <span class="src none">Dashed</span> words need a look from you.' : '') +
      (all.some((c) => c.state === 'wait') ? ' <span class="src wait">Dotted</span> is being checked.' : all.some((c) => c.state === 'unread') ? ' <span class="src wait">Dotted</span> could not be checked.' : '') + '</p>' + over +
      (noting
        ? '<div class="mail"><label for="t-note">First comment</label><textarea id="t-note" maxlength="1250" rows="4" placeholder="Type it here as it should stand under the post">' + h.esc(V.comment) + '</textarea><div class="flex">' + btn('noted', 'Save', 'primary') + btn('unnote', 'Cancel') + (V.approved || isChanging() || V.fitting ? '' : btn('comment', V.comment ? 'Let Claude write another one' : 'Let Claude write it', 'link')) + '</div></div>'
        : V.comment
          ? '<div class="mail"><div class="between"><b>First comment</b>' + btn('note', 'Change', 'link') + '</div><p>' + lines(V.comment) + '</p></div>'
          : '<div class="mail">' + btn('note', '+ Add a first comment', 'link') + '</div>')
  }

  function viewer() { // one page of the picture, as large as the window
    const all = V.picture?.show || []
    if (big < 0 || !all[big]) return ''
    const many = all.length > 1, kind = kindNow()
    return '<div class="viewer" role="dialog" aria-modal="true" aria-label="The ' + kind + ', larger"><div class="between"><b>' + (many ? 'Page ' + (big + 1) + ' of ' + all.length : 'The ' + kind) + '</b><div class="flex">' +
      (many ? btn('leaf:-1', '‹', '', 'aria-label="Previous page"' + (big ? '' : ' disabled')) + btn('leaf:1', '›', '', 'aria-label="Next page"' + (big < all.length - 1 ? '' : ' disabled')) : '') + (isDrawing() ? '' : btn('repage', many ? 'Change<span class="rest"> this page</span>' : 'Change it', '', many ? 'aria-label="Change this page"' : '')) + btn('unlook', 'Close', 'primary') + '</div></div>' +
      '<div class="leaf' + (zoomed ? ' large' : '') + '">' + btn('zoom', '<img alt="' + (many ? 'Page ' + (big + 1) + ' of ' + all.length : 'The ' + kind + ' of this post') + '" src="' + file(all[big]) + '">', 'sheet', 'title="' + (zoomed ? 'Fit it to the screen' : 'Zoom in') + '" aria-pressed="' + !!zoomed + '"') + '</div>' +
      '<p class="fine hintline">' + (zoomed ? press() + ' the picture to see all of it again.' : press() + ' the picture to zoom in.') + '</p></div>'
  }

  /* ---------- the source, as a page he can read ---------- */
  const used = () => V.lines.flatMap((l) => l.segs.filter((g) => hasSource(g.c) && !isWaiting(g.c)).map((g) => ({ id: l.id, x: g.x, ...g.c })))
  function current() { // the place he opened, found again after the text or the checks moved
    if (!src || src.doc) return src
    const here = line(src.id)?.segs.filter((g) => hasSource(g.c)) || []
    const g = here.find((g) => g.x === src.x) || here.find((g) => g.c.at === src.at) || here[0]
    return g ? { id: src.id, x: g.x, ...g.c } : null
  }
  const stampOf = (k) => k + (k === 'Y' ? V.told.length : '') + (V.opening.includes(k) ? '?' : '') + (V.docs[k]?.closed ? '!' : '')
  function fetchDoc(k) {
    const key = stampOf(k), mine = turn
    if (docs.has(key)) return docs.get(key)
    docs.set(key, null)
    h.api('/live-doc?date=' + date + '&doc=' + k).then((d) => docs.set(key, d), () => docs.set(key, { failed: true })).then(() => { if (mine === turn) draw() })
    return null
  }
  function marked(text, hit, isSpot = true) {
    if (!hit) return lines(text)
    return lines(text.slice(0, hit[0])) + '<mark' + (isSpot ? ' id="spot"' : '') + '>' + lines(text.slice(hit[0], hit[1])) + '</mark>' + lines(text.slice(hit[1]))
  }
  // The facts file notes where a fact came from in short codes ("C c60 m38, 29 Oct 2026; post-07, 13 Oct 2026"): here they are words
  const CODE = 'C c\\d+(?:[- ,]*(?:and )?m\\d+)*', POST = 'posts?[- ]\\d+(?:(?:, and |, | and )(?:post-)?\\d+\\b(?! [A-Z]))*'
  function origin(p) { // one part of such a note, or nothing when it says more than the codes
    const date = (t, of) => (!t ? '' : /^\d[^()]*\d{4}$/.test(t) ? of + t : null)
    if (/^assistant note\b/i.test(p)) return 'it is in Claude’s notes'
    if (/^profile /.test(p)) return 'it is in your profile'
    if (/^rules? R\d/.test(p)) return 'it is in your rules'
    if (/^`?meetings\//.test(p)) return 'it is in your meeting notes'
    const said = p.match(RegExp('^' + CODE + '(?:,? (.+))?$')), post = p.match(RegExp('^(' + POST + ')(?:,? (.+))?$'))
    const on = said ? date(said[1], ' on ') : post ? date(post[2], ' of ') : null
    return on === null ? '' : said ? 'you said it to Claude' + on : /[, ]/.test(post[1]) ? 'it is in your posts' : 'it is in ' + (on ? 'your post' + on : 'one of your posts')
  }
  function whence(c) {
    const all = [...new Set(c.split(/;\s*/).map((p) => origin(p.trim())))].sort((a, b) => b.startsWith('you') - a.startsWith('you'))
    if (all.every(Boolean)) return and(all.map((t, n) => (n ? t.replace(/^(you said it to Claude|it is) (?=on |in )/, '') : t.charAt(0).toUpperCase() + t.slice(1))))
    if (!/\bC c\d+|\bpost-\d+|\brules? R\d+/.test(c)) return c
    const said = c.replace(/\bC c\d+(?:(?:,| and|, and)? m\d+)+/g, 'you said it to Claude').replace(/\bposts?-\d+(?:(?:,| and|, and) (?:post-)?\d+\b(?! [A-Z]))*/g, (m) => (/[, ]/.test(m) ? 'your posts' : 'your post'))
      .replace(/\bprofile rules? R\d+(?:, R\d+)*/g, 'your profile').replace(/\b(?:C c\d+(?: m\d+(?:-m?\d+)?)*|rules? R\d+(?:(?:,| and) R\d+)*)/g, 'your notes')
    return said.charAt(0).toUpperCase() + said.slice(1)
  }
  const figure = (c) => /^[^a-zà-ÿ]*\d[^a-zà-ÿ]*$/i.test(c)
  function inCells(b, hit, said = '') { // [cell, its part of the found words]. Of a whole row, only the cell with his number
    let from = 0
    const all = (b.cells?.length ? b.cells : [b.x]).map((c) => {
      const at = Math.max(from, b.x.indexOf(c, from)), a = hit ? Math.max(hit[0], at) - at : 0, z = hit ? Math.min(hit[1], at + c.length) - at : 0
      from = at + c.length
      return [c, a < z ? [a, z] : null]
    })
    const numbers = said.match(/\d+(?:[.,]\d+)*/g) || [], isHis = ([c, part]) => part && numbers.some((x) => (c.match(/\d+(?:[.,]\d+)*/g) || []).includes(x))
    return all.filter(([, part]) => part).length > 1 && all.some(isHis) ? all.map((x) => (isHis(x) ? x : [x[0], null])) : all
  }
  // Rows of short cells are a table he can read as one; long rows (his facts) stay one under the other
  function table(all, n, spot) {
    const figures = (b) => (b.cells || []).filter(figure).length, across = Math.max(...all.map((b) => b.cells?.length || 1))
    const isHead = all[0].cells?.length > 1 && figures(all[0]) < figures(all[1])
    let marked_ = false
    const row = (b, i) => {
      const cells = inCells(b, n === i ? spot.hit : null, spot?.x)
      const html = cells.map(([c, hit]) => { const id = hit && !marked_; marked_ ||= !!hit; return (isHead && !i ? '<th scope="col">' : '<td' + (cells.length < 2 ? ' colspan="' + across + '"' : '') + (figure(c) ? ' class="num"' : '') + '>') + (hit ? marked(c, hit, id) : lines(c)) + (isHead && !i ? '</th>' : '</td>') }).join('')
      return '<tr' + (n === i ? ' class="hit"' + (cells.some(([, hit]) => hit) ? '' : ' id="spot"') : '') + '>' + html + '</tr>'
    }
    return '<div class="grid" tabindex="0" role="region" aria-label="Table"><table>' + (isHead ? '<thead>' + row(all[0], 0) + '</thead>' : '') + '<tbody>' + all.map((b, i) => (isHead && !i ? '' : row(b, i))).join('') + '</tbody></table></div>'
  }
  const COUNTS = { E: 'Engagement', 'R / C / RP': 'Reactions, comments, reposts' } // what the short names over a column of his Radar mean
  const host = (u) => { try { return new URL(u).hostname.replace(/^www\./, '') } catch { return 'the web' } }
  const refs = (b) => (b.links || []).map((u) => ' <a class="ref" target="_blank" rel="noopener noreferrer" href="' + h.esc(u) + '">' + h.esc(host(u)) + ' ↗</a>').join('') // the articles a paragraph of his Radar names
  function paper(blocks, spot, isWeb) {
    const n = spot ? Number(spot.at.slice(1)) : -1
    let out = '', list = false, who = null, rows = false, skip = 0, over = []
    blocks.forEach((b, i) => {
      if (i < skip) return
      if (isWeb && b.t === 'row') {
        let k = i
        while (blocks[k]?.t === 'row') k++
        const all = blocks.slice(i, k)
        const wide = all.filter((r) => r.cells?.length > 1) // a line across the whole table is part of it
        if (wide.length > 1 && wide.length * 2 > all.length && wide.every((r) => r.cells.every((c) => c.length < 60)) && wide.some((r) => r.cells.length > 2)) {
          if (list) { out += '</ul>'; list = false }
          out += table(all, n - i, spot)
          skip = k
          return
        }
      }
      const hit = i === n ? spot.hit : null
      const text = marked(b.x, hit)
      const near = i === n && !hit ? ' id="spot" class="near"' : ''
      if (list && b.t !== 'li') { out += '</ul>'; list = false }
      if (rows && b.t !== 'row') { out += '</div>'; rows = false }
      if (b.t !== 'say') who = null
      if (b.t === 'h') out += '<h3' + near + '>' + text + '</h3>'
      else if (b.t === 'li') { if (!list) { out += '<ul>'; list = true } out += '<li' + near + '>' + text + refs(b) + '</li>' }
      else if (b.t === 'row') {
        const parts = inCells(b, hit, spot?.x), cells = parts.map(([c]) => c), inside = parts.findIndex(([, part]) => part)
        if (!rows) over = b.cells || []
        const cell = (c, j) => {
          const is = isWeb ? null : COUNTS[over[j]]
          return (is && b.cells !== over && figure(c) ? is + ' ' : '') + (parts[j][1] ? marked(c, parts[j][1], j === inside) : lines(isWeb ? c : is && b.cells === over ? is : whence(c)))
        }
        const short = cells.length > 1 && cells[0].length <= 7
        if (!rows) { out += '<div class="rows">'; rows = true }
        out += '<div class="' + (i === n ? 'hit' : '') + (short ? '' : ' whole') + '"' + (i === n && inside < 0 ? ' id="spot"' : '') + '>' + (short ? '<span>' + cell(cells[0], 0) + '</span>' : '') +
          '<span>' + cells.map((c, j) => (short && !j || !c ? '' : '<span>' + cell(c, j) + '</span>')).join('') + '</span></div>'
      } else if (b.t === 'say') {
        if (b.who !== who) { out += '<p class="by"><b>' + h.esc(whence(b.who || '')) + '</b>' + (b.role ? ' <span>' + h.esc(b.role) + '</span>' : '') + (/^https?:/.test(b.url || '') ? ' <a target="_blank" rel="noopener noreferrer" href="' + h.esc(b.url) + '">Open it ↗</a>' : '') + '</p>'; who = b.who }
        out += '<p' + near + '>' + text + '</p>'
      } else out += '<p' + near + (b.strong ? ' class="strong"' : '') + '>' + text + refs(b) + '</p>'
    })
    return out + (list ? '</ul>' : '') + (rows ? '</div>' : '')
  }
  function original(d, spot) { // browsers scroll to these words on the original page and highlight them
    let mark = ''
    const n = spot?.hit && d.blocks ? Number(spot.at.slice(1)) : -1, b = d.blocks?.[n]
    if (b) {
      const inCell = b.cells?.length ? inCells(b, spot.hit, spot.x).filter(([, part]) => part).map(([c, part]) => c.slice(...part)).sort((a, b) => b.length - a.length)[0] : ''
      const said = (inCell || b.x.slice(spot.hit[0], spot.hit[1])).split('\n')[0]
      const w = said.split(/\s+/), enc = (t) => encodeURIComponent(t).replace(/-/g, '%2D')
      const isTwice = d.blocks.reduce((sum, x) => sum + x.x.split(said).length - 1, 0) > 1
      const before = isTwice ? (b.x.slice(0, spot.hit[0]).trim() || d.blocks[n - 1]?.x || '').replace(/ · /g, ' ').split(/\s+/).slice(-3).join(' ') : ''
      mark = '#:~:text=' + (before ? enc(before) + '-,' : '') + (w.length > 14 ? enc(w.slice(0, 5).join(' ')) + ',' + enc(w.slice(-5).join(' ')) : enc(said))
    }
    return d.url.split('#')[0] + mark
  }
  const because = (s) => (s.state === 'differs' ? 'The source says it differently. ' : '') + (s.why === 'This is where the line comes from.' ? '' : s.why || '')
  function source() {
    const s = current(), key = s.doc || s.at[0], d = V.docs[key] || (key === 'Y' ? { kind: 'your own words', title: 'What you told Claude', url: '' } : null)
    if (!d) return ''
    const all = used(), n = all.findIndex((u) => u.id === s.id && u.x === s.x)
    const whole = V.opening.includes(key) ? null : fetchDoc(key)
    const body = V.opening.includes(key) ? '<p class="now"><span class="pulse"></span><span>Claude is opening this page</span></p>'
      : !whole ? '<div class="skeleton"><span></span><span></span><span></span></div>'
        : whole.failed ? '<p>This source could not be shown. Go back and open it again.</p>'
          : whole.closed ? '<p>' + h.esc(whole.closed) + '</p><p>You can read it on its own site with the button below.</p>'
            : paper(whole.blocks, s.doc ? null : s, !!d.url) + (whole.more ? '<p class="fine">This is the first part of a long page. The rest is on its own site.</p>' : '')
    const meta = [d.by || d.site, d.date].filter(Boolean), article = key === 'R' && !s.doc && whole?.blocks?.[Number(s.at.slice(1))]?.links || []
    return '<aside class="panel doc" aria-label="Source"><div class="between bar">' + btn('shut', '‹ Back', 'link') +
      (n >= 0 && all.length > 1 ? '<div class="flex">' + btn('step:-1', '‹', '', 'aria-label="Previous source"') + '<span class="fine">' + (n + 1) + ' of ' + all.length + '</span>' + btn('step:1', '›', '', 'aria-label="Next source"') + '</div>' : '') +
      '</div><header>' + (d.url ? '<p class="fine">' + h.esc(d.kind.charAt(0).toUpperCase() + d.kind.slice(1)) + '</p>' : '') + '<h2 tabindex="-1">' + h.esc(d.title || d.site) + '</h2>' +
      (meta.length ? '<p class="meta">' + meta.map((x) => '<span>' + h.esc(x) + '</span>').join('') + '</p>' : '') +
      (s.doc ? '' : '<p class="because">In your post: <mark>' + h.esc(s.x.length > 90 ? s.x.slice(0, 88).replace(/\s+\S*$/, '') + '…' : s.x) + '</mark></p>' + btn('shut', 'Change this line', 'link narrow') + (because(s) ? '<p class="because">' + h.esc(because(s)) + '</p>' : '')) + '</header><div class="paper" tabindex="0" role="region" aria-label="' + h.esc(d.title || d.site) + '">' + body + '</div>' +
      (d.url ? '<a class="open" target="_blank" rel="noopener noreferrer" href="' + h.esc(original(whole?.blocks ? whole : d, s.doc ? null : s)) + '">Open the original on ' + h.esc(d.site || 'the web') + ' ↗</a>'
        : article.length ? article.slice(0, 2).map((u) => '<a class="open" target="_blank" rel="noopener noreferrer" href="' + h.esc(u) + '">Open the article on ' + h.esc(host(u)) + ' ↗</a>').join('')
          : key === 'R' ? '<p class="fine where">This is your Radar' + (whole?.file ? ', ' + h.esc(whole.file) + ' in your LinkedIn folder' : '') + '.</p>' : key === 'F' ? '<p class="fine where">This is your facts file, facts.md in your LinkedIn folder.</p>' : '') + '</aside>'
  }

  /* ---------- Claude's questions ---------- */
  const card = (title, why, body, foot) => '<div class="ask"><h2 tabindex="-1">' + title + '</h2>' + (why ? '<p class="fine why">' + why + '</p>' : '') + body + (foot ? '<div class="foot">' + foot + '</div>' : '') + '</div>'
  const pick = (act, on, label, tag = '', cls = '') => btn(act, '<span>' + label + '</span>' + (tag ? '<em>' + tag + '</em>' : ''), 'choice ' + cls, on === null ? '' : 'aria-pressed="' + on + '"')
  const step = (n, t) => (V.here ? '' : n + ' of 3, all optional. ') + t + (V.here && n < 3 ? ' Claude then makes the rest fit.' : '')
  const thinking = (t) => V.away ? '' : '<p class="now soon"><span class="pulse"></span><span>' + t + '</span></p>'
  function choices(what) {
    const isOpening = what === 'open', all = isOpening ? V.openings : V.closings, ready = isOpening ? V.asked.open : V.asked.questions
    const more = V.more.includes(what), isNew = (n) => (V.new[what] || []).includes(n) && !more
    return card(isOpening ? 'Which hook?' : 'How should it end?', isOpening ? step(1, 'Choose the one that would make you stop and read.') : step(3, 'Choose the one you would say yourself.'),
      (ready && more ? thinking('Claude is writing three more. They come in here, above these') : '') + all.map((t, n) => pick((isOpening ? 'opening:' : 'closing:') + n, (V.choice[what] ?? 0) === n, lines(t),
        isNew(n) ? 'New' : !isOpening ? '' : n === V.from_story && all.length > 1 ? 'The hook of the story' : ready && n === V.best && all.length > 1 ? 'Claude’s choice' + (V.reason ? ': ' + h.esc(V.reason) : '') : '', 'tagged')).join('') +
      (!ready ? thinking(!isOpening ? 'Claude is writing them' : all.length ? 'Claude is writing two more' : 'Claude is writing three hooks') : ''),
      (all.length ? btn('next:' + what, V.choice[what] === -1 ? 'Keep the one in the post' : 'Use this one', 'primary') : '') + (ready && !more ? btn('more:' + what, 'Show me others', 'link') : ''))
  }
  const claimed = (x) => { const l = line(x.p), n = l ? l.segs.findIndex((g) => g.x === x.words && isOpen(g.c)) : -1; return n < 0 ? null : { ...x, l, n, c: l.segs[n].c } }
  function unproven(x) { // every line nobody found a source for is asked about at once
    const first = claimed(x)
    return !first ? [] : first.c.state === 'differs' ? [first] : V.queue.filter((y) => y.q === 'claim').map(claimed).filter((y) => y && y.c.state !== 'differs')
  }
  const inPlace = (y) => h.esc(near(y.l, y.n, -1)) + lines(y.words) + h.esc(near(y.l, y.n, 1))
  function question(x) {
    if (x.q === 'open' || x.q === 'close') return choices(x.q)
    if (x.q === 'mine')
      return card(h.esc(V.ask), step(2, 'Only you can say this. It becomes one line in the post.'), V.options.map((o, n) => pick('mine:' + n, V.choice.mine === o.label, h.esc(o.label))).join(''),
        '<div class="row"><textarea id="say" rows="1" maxlength="600" placeholder="' + (V.options.length ? 'Or type your own answer' : 'Type your answer') + '" aria-label="Type your own answer"></textarea>' + btn('said', 'Add') + '</div>' + btn('skip:mine', 'Skip this question', 'link'))
    if (x.q === 'slips') {
      const all = x.all, many = all.length > 1
      return card(many ? count(all.length) + ' words look like typing slips' : 'One word looks like a typing slip', many ? 'They are in what you wrote yourself.' : 'It is in a line you wrote yourself.',
        '<ul class="slips">' + all.map(slip).join('') + '</ul>',
        btn('slips:fix', many ? 'Correct them' : 'Correct it', 'primary') + btn('slips:keep', many ? 'Leave them' : 'Leave it', 'link'))
    }
    if (x.q === 'echo') {
      const quote = (t) => '<blockquote>' + lines(short(t, 260)) + '</blockquote>'
      return x.story
        ? card('You told this story before', 'It is in your post of ' + h.esc(x.day) + ', which begins like this:', '<blockquote class="said">' + lines(short(x.said, 260)) + '</blockquote>',
          btn('echo:leave', 'Tell it again', 'primary') + btn('others', 'Pick another story', 'link'))
        : card('Two of your posts say this', 'A reader who follows you sees both.', '<p class="fine">This post</p>' + quote(x.words) + '<p class="fine">Your post of ' + h.esc(x.day) + '</p><blockquote class="said">' + lines(short(x.said, 260)) + '</blockquote>',
          btn('echo:other', 'Say it differently here', 'primary') + btn('echo:leave', 'Leave it', 'link'))
    }
    if (x.q === 'weak') {
      const l = line(x.p), s = l.segs.find((g) => hasSource(g.c))
      const gate = V.score && !V.score.passes && V.score.gate
      return card('This line could be better', h.esc(x.why) + ' Choose a better one, or keep it.' + (gate ? '</p><p class="fine why">' + h.esc(gate) : ''), '<blockquote>' + lines(words(l)) + '</blockquote>' + x.better.map((t, n) => pick('weak:' + n, null, lines(t))).join(''),
        btn('weak:keep', 'Keep this line', 'link') + (s ? btn('see:' + x.p, 'See the source', 'link') : ''))
    }
    const all = unproven(x), g = all[0]
    if (!g) return ''
    if (g.c.state === 'differs')
      return card('The source says it differently', h.esc(g.c.why), '<p class="fine">Your post</p><blockquote>' + lines(x.words) + '</blockquote>' + (g.c.quote ? '<p class="fine">The source</p><blockquote class="said">' + lines(short(g.c.quote.split(' · ').map(whence).join('\n'), 240)) + '</blockquote>' : '') +
        pick('claim:fix', null, g.c.fix ? lines(g.c.fix) : 'Correct it to match the source', g.c.fix ? 'Use this' : '') + pick('claim:out', null, 'Take it out') + pick('claim:keep', null, 'Keep it as it is'),
        hasSource(g.c) ? btn('see:' + x.p + ':' + g.n, 'See the source', 'link') : '')
    if (all.length > 1)
      return card('Are these lines right?', (all.every((y) => y.c.why && y.c.why === g.c.why) ? h.esc(g.c.why) : 'Claude found no source for them.') + shutPages(), all.map((y, n) => '<blockquote class="each"><span>' + inPlace(y) + '</span>' + btn('claim:out:' + n, 'Take it out', 'link', 'aria-label="Take it out: ' + h.esc(y.words) + '"') + '</blockquote>').join(''),
        btn('claim:keep', 'Yes, they are right', 'primary'))
    return card(g.c.his ? 'Is this true for you?' : /(?:^|[\s(€$£+~-])\d/.test(x.words) ? 'Is this number right?' : 'Is this right?', h.esc(g.c.why || 'Claude found no source for this.') + shutPages(), '<blockquote>' + inPlace(g) + '</blockquote>' +
      pick('claim:keep', null, 'Yes, it is right') + pick('claim:out', null, 'No, take it out'))
  }

  const catches = () => doubts().length + V.slips.length + V.twice.length // what a reader would stumble over
  const slip = (y) => '<li><s>' + h.esc(y.wrong) + '</s> <span aria-hidden="true">→</span><span class="unseen"> becomes </span> <b>' + h.esc(y.right) + '</b></li>'
  function really() { // he approves, and something in the text would embarrass him: he sees what before it is done
    const all = doubts(), n = catches(), only = all.length === n
    return '<aside class="panel">' + card(n > 1 ? count(n) + (only ? ' facts' : ' things') + ' in it still need a look' : only ? 'One fact in it still needs a look' : V.slips.length ? 'One word looks like a typing slip' : 'One sentence stands in it twice',
      !only ? '' : n > 1 ? 'A reader may ask you about them.' : 'A reader may ask you about it.',
      all.slice(0, 5).map((y) => '<blockquote class="each"><span>' + inPlace(y) + '<small class="fine">' + h.esc(y.c.state === 'differs' ? 'The source says it differently.' : y.c.why || 'Claude found no source for this.') + '</small></span></blockquote>').join('') +
      (V.slips.length ? (n > V.slips.length ? '<p class="fine">' + (V.slips.length > 1 ? 'These look' : 'This looks') + ' like typing slips' + ':</p>' : '') + '<ul class="slips">' + V.slips.map(slip).join('') + '</ul>' + (all.length ? btn('slips:fix', V.slips.length > 1 ? 'Correct the slips' : 'Correct the slip') : '') : '') +
      V.twice.map((t, i) => '<blockquote class="each"><span>' + h.esc(short(t, 160)) + '<small class="fine">This stands in the text twice.</small></span>' + btn('again:' + i, 'Show me', 'link') + '</blockquote>').join('') + (V.twice.length && n > V.twice.length && !V.slips.length ? btn('slips:fix', V.twice.length > 1 ? 'Take the repeats out' : 'Take the second one out') : ''),
      (all.length ? btn('claims', all.length > 1 ? 'Look at them' : 'Look at it', 'primary') : btn('slips:yes', (V.slips.length ? (V.slips.length + V.twice.length > 1 ? 'Correct them' : 'Correct it') : V.twice.length > 1 ? 'Take the repeats out' : 'Take the second one out') + ' and approve', 'primary')) + btn('anyway', 'Approve it as it is', 'link')) + '</aside>'
  }
  function offer() { // Claude wrote a better one beside it: he sees what changed and what it scores, and decides
    const o = V.offer
    if (!o || !V.score) return ''
    return '<div class="offer"><h3 tabindex="-1">A version that scores ' + o.total + ' is ready</h3><p>' + (peek ? 'Yours scores ' : 'The one you see scores ') + V.score.total + '.' + (!o.passes ? '' : V.score.total < o.total && V.score.passes ? ' Both reach the target.' : ' The new one reaches the target.') + (o.fixes.length ? ' What changed:' : '') + '</p>' +
      (o.fixes.length ? '<ul>' + o.fixes.map((f) => '<li>' + h.esc(f) + '</li>').join('') + '</ul>' : '') +
      '<div>' + btn('peek', peek ? 'Back to mine' : 'Read it first', 'link', 'aria-pressed="' + peek + '"') + '</div>' +
      '<div class="flex">' + btn('use', 'Use it', 'primary') + btn('leave', peek ? 'Keep mine' : 'Keep this one') + '</div><p class="fine">Undo brings your text back.</p></div>'
  }

  /* ---------- the panel on the right ---------- */
  const count = (n) => ['', 'One', 'Two', 'Three', 'Four', 'Five'][n] || String(n)
  const shutPages = () => Object.values(V.docs).filter((d) => d.closed && d.url).map((d) => ' Claude could not open ' + h.ext(d.url, d.site || 'one of your sources') + '. The answer may be there.').join('')
  function near(l, n, way) { // a bare "2027" says nothing in a list: it comes with the words around it
    if (l.segs[n].x.length > 14) return ''
    const rest = l.segs.slice(way < 0 ? 0 : n + 1, way < 0 ? n : undefined).map((g) => g.x).join('').replace(/\s+/g, ' ')
    const all = rest.split(' '), some = way < 0 ? all.slice(-5) : all.slice(0, 5)
    return (way < 0 && all.length > 5 ? '…' : '') + some.join(' ') + (way > 0 && all.length > 5 ? '…' : '')
  }
  const holds = (l, n) => /\d|\S\s+[A-ZÀ-Þ][\wÀ-ÿ]/.test(l.segs[n].x) || n > 0 && /^[A-ZÀ-Þ][\wÀ-ÿ]/.test(l.segs[n].x) && !/[.!?:]["”’]?\s*$/.test(l.segs[n - 1].x) // a number or a name
  function listed() { // every fact once. His own words count when they name something
    const seen = new Set(), all = []
    for (const l of V.lines) l.segs.forEach((g, n) => {
      const key = g.x.toLowerCase() + (g.c?.at || '') + (g.c?.state || '')
      if (!(hasSource(g.c) || isOpen(g.c) || g.c?.state === 'yours' && holds(l, n)) || seen.has(key)) return
      seen.add(key)
      all.push({ id: l.id, n, x: g.x, before: near(l, n, -1), after: near(l, n, 1), ...g.c })
    })
    return all
  }
  const BUT = /\b(?:but|whereas|although|though|however|while)\b|\band (?:your|the) [\w ]{2,30} (?:says?|gives?|has|have|names?)\b/i // another source of his says something else
  function checks() {
    const all = listed(), shut = shutPages().replaceAll(' The answer may be there.', '').trim()
    if (!all.length) return V.clock.all ? '' : '<aside class="panel"><p class="fine">There are no facts in this text that need a source.' + (shut && ' ' + shut) + '</p></aside>'
    const name = (s) => { if (s.state === 'view') return s.why; const d = s.at && (s.at[0] === 'Y' ? { short: 'what you told Claude' } : V.docs[s.at[0]]); return s.from ? (s.at[0] === 'F' || s.at[0] === 'Q' ? '' : d.short.charAt(0).toUpperCase() + d.short.slice(1) + ' · ') + whence(s.from) : d ? [d.short.charAt(0).toUpperCase() + d.short.slice(1), d.date].filter(Boolean).join(' · ') : s.state === 'yours' ? 'You wrote this. Claude found no source for it.' : 'No source yet' }
    return '<aside class="panel"><h3>Facts in this post</h3><ul class="list">' + all.map((s) => '<li class="' + (isOpen(s) ? 'none' : '') + '">' + btn('fact:' + s.id + ':' + s.n,
      '<span class="n' + (['wait', 'unread'].includes(s.state) ? ' ring' : '') + '" aria-hidden="true">' + (isOpen(s) ? '!' : ['wait', 'unread'].includes(s.state) ? '' : !s.at || s.state === 'view' ? '–' : '✓') + '</span><span>' + h.esc(s.before) + '<b>' + h.esc(s.x) + '</b>' + h.esc(s.after) + '<small>' + h.esc(s.state === 'wait' ? 'Claude is checking this now' : s.state === 'unread' ? 'Claude could not check this' : name(s)) + '</small>' + (s.state === 'found' && BUT.test(s.why || '') ? '<small class="but">' + h.esc(s.why) + '</small>' : '') + '</span>') + '</li>').join('') + '</ul>' + (shut && '<p class="fine">' + shut + '</p>') + '</aside>'
  }
  const isFinal = () => V.here && !src && !q() && !['failed', 'stopped'].includes(V.state)
  const soonIn = (job) => { const kind = VISUAL[V.format] || 'image'; return job.slow ? 'This takes longer than usual' : job.left - gone() < 2 ? 'Almost here' : kind.charAt(0).toUpperCase() + kind.slice(1) + ' in ' + left(job.left) }
  function visual() {
    const job = V.job, kind = VISUAL[V.format], minutes = (s) => (s > 1 ? s + ' minutes' : '1 minute')
    if (job && job.state !== 'failed') {
      const so = Math.floor((job.gone + (job.gone ? gone() : 0)) / 60)
      if (job.left) return '<div class="notice"><div class="between"><span class="now"><span class="pulse"></span><span>' + h.esc(job.step) + '</span></span>' + btn('nojob', 'Stop', 'link') + '</div>' +
        (job.titles.length > 1 ? '<ol class="pages">' + job.titles.map((t) => '<li>' + h.esc(t) + '</li>').join('') + '</ol>' : '') +
        '<p class="fine"><b data-pic></b>. ' + (V.approved ? 'You can copy the text now.' : 'You can go on with the text or another day.') + '</p></div>'
      return '<div class="notice"><div class="between"><span class="now"><span class="pulse"></span><span>' + (job.asking ? 'Claude needs your permission. Open Claude and answer the question there.' : h.esc(job.step || 'Claude is making the ' + (kind || 'image'))) + '</span></span>' + btn('nojob', 'Stop', 'link') + '</div><p class="fine">' + (so ? minutes(so) + ' so far. ' : '') + (job.usual ? 'It usually takes about ' + minutes(Math.max(1, Math.round(job.usual / 60))) + '. ' : 'This takes a few minutes. ') + (V.approved ? 'You can copy the text now, or work on another day.' : 'You can work on another day.') + '</p></div>'
    }
    const again = job ? '<p class="fine">' + h.esc(job.why || 'Claude stopped before the ' + (kind || 'image') + ' was ready.') + '</p>' : ''
    const other = btn('picture', V.picture ? 'Change the ' + (kind || 'image') : 'More options', 'link')
    if (V.page && V.stale && !picture && (kind || V.picture))
      return '<div class="warn">' + again + '<p>The ' + (kind || 'image') + ' shows your earlier text.</p><div class="flex">' + btn('visual:' + (kind ? V.format : 'post'), 'Make it again') + (V.picture ? btn('fits', 'Keep this ' + (kind || 'image')) : '') + other + '</div><p class="fine">' + h.ext(h.page(V.page), 'See the earlier one') + '</p></div>'
    if (V.page && !picture && (kind || V.picture)) return again + (V.picture ? '<p>The ' + (kind || 'image') + ' is under the text.</p>' + (V.remark ? '<p class="fine">Claude would still improve this: ' + h.esc(V.remark) + ' ' + btn('redraw', 'Let Claude do that', 'link') + '</p>' : '') : '') + '<div class="flex">' + (V.picture ? btn('look', 'Look at it') : h.ext(h.page(V.page), 'See the post with its ' + kind)) + other + '</div>'
    const named = V.wants && Object.keys(VISUAL).find((k) => V.wants.toLowerCase().includes(VISUAL[k])), first = named || V.format
    if (picture && V.picture && !V.wants) { // he has one: what he types changes that one, and another kind is a choice of its own
      const have = kind ? V.format : 'post'
      const n = Math.max(0, Math.min(V.picture.show.length, Number(/^On page (\d+): /.exec(half('pic') || '')?.[1] || 1)) - 1)
      return '<div class="tellall"><label for="t-pic">' + (V.pic_ask ? h.esc(V.pic_ask) : 'What should change on the ' + VISUAL[have] + '?') + '</label><div class="besides"><img class="small" alt="" src="' + file(V.picture.show[n]) + '"><textarea id="t-pic" rows="2" maxlength="500" placeholder="' + (V.pic_ask ? 'Type it here' : 'For example: make the title ' + (V.picture.show.length > 1 ? 'of page 2 ' : '') + 'shorter') + '"></textarea></div><div class="flex">' + btn('repic', 'Send to Claude', 'primary') + btn('unpicture', 'Cancel') + '</div>' +
        '<p class="fine">Or take something else instead:</p><div class="flex">' + Object.entries(VISUAL).filter(([k]) => k !== have).map(([k, t]) => btn('visual:' + k, t.charAt(0).toUpperCase() + t.slice(1))).join('') + btn('visual:text', 'No picture') + '</div></div>'
    }
    if (picture) return '<div class="tellall"><label for="t-pic">' + (V.wants ? 'You asked for this picture:' : V.picture ? 'What should change?' : 'What should the picture show?') + '</label><textarea id="t-pic" rows="2" maxlength="500" placeholder="' + (V.picture ? 'For example: make the title ' + (V.picture.show.length > 1 ? 'of page 2 ' : '') + 'shorter' : 'You can leave this empty, or say for example: the three numbers side by side') + '"></textarea><p class="fine">Choose one and Claude starts:</p><div class="flex">' + Object.entries(VISUAL).map(([k, t]) => btn('visual:' + k, t.charAt(0).toUpperCase() + t.slice(1), k === first ? 'primary' : '')).join('') + '</div><div class="flex">' + (V.picture ? btn('visual:text', 'No ' + (kind || 'image') + ' in this post', 'link') : '') + btn('unpicture', 'Cancel', 'link') + '</div></div>'
    if (kind) return again + '<div class="flex">' + btn('visual:' + V.format, (job ? 'Try the ' : 'Make the ') + kind + (job ? ' again' : '')) + other + '</div>'
    return again + '<div>' + btn('picture', '+ Add an image, carousel or infographic', 'link') + '</div>'
  }
  const and = (all) => (all.length > 1 ? all.slice(0, -1).join(', ') + ' and ' + all[all.length - 1] : all[0])
  const took = () => (V.took.length ? '<p class="notice">Claude chose for you: ' + h.esc(and(V.took)) + '. ' + (V.undo ? btn('undo', 'Undo', 'link') : '') + '</p>' : '')
  const touched = () => moved.filter((id) => line(id))
  const said = () => (other ? '<div class="notice"><p>Another story was picked for this day in the meantime, and this is its post. The one you had open is kept with the stories of this day.</p></div>' : '') + (went ? '<div class="notice"><p>The post you had open is on ' + h.esc(h.when(went)) + ' now. This is the one for ' + h.esc(h.when(date)) + '.</p>' + btn('there', 'Go to it', 'link') + '</div>' : '') + (along ? '<div class="notice"><p>This post is on ' + h.esc(h.when(along)) + ' now. You are still in it.</p></div>' : '') +
    (V.said && !line(V.said_at) && !(V.pic_ask && V.picture) ? '<div class="notice"><p>' + h.esc(V.said) + '</p>' + (V.changed && hasChange() && !isChanging() ? btn('changed', (showing ? 'Hide' : 'See') + (touched().length + wentOut().length > 1 ? ' the changes' : ' the change'), 'link', 'aria-pressed="' + showing + '"') : '') + '</div>' : '') +
    (V.ruled ? '<div class="notice"><p>Later posts follow this rule too.</p>' + btn('norule', 'Only for this post', 'link') + '</div>' : '') +
    (V.correct ? '<div class="notice"><p>Your facts file says ' + h.esc(V.correct.was) + '. Should later posts say ' + h.esc(V.correct.now) + ' too?</p><div class="flex">' + btn('correct:all', 'Yes, from now on') + btn('correct:here', 'No, only here', 'link') + '</div></div>' : '')
  const lapsed = () => (V.lapsed && V.here && !V.approved ? '<p class="notice">You approved this before. ' + (V.lapsed === 'image' ? 'The ' + (VISUAL[V.format] || 'image') + ' is new' : V.lapsed === 'text' ? 'The text changed after that' : 'Something changed after that') + ', so it waits for your approval again.</p>' : '')
  const early = () => (V.early ? '<p class="notice">Two more hooks are here. ' + btn('back:open', 'Look at them', 'link') + '</p>' : '')
  function reading() {
    const order = ['W', 'X', 'Z', 'R', 'F'].filter((k) => V.docs[k])
    const isIn = V.arriving.length > 0, isEarly = !isIn && (!V.asked.open || !V.asked.questions), work = isEarly && !V.auto ? [] : V.work
    const dated = (k, d) => (d.title || d.site) + (k === 'R' && d.date ? ', ' + d.date.replace(/ \d{4}$/, '') : '')
    return '<aside class="panel"><h2 tabindex="-1">' + (isIn ? 'The post is arriving' : V.auto ? 'Claude decides the rest' : isEarly ? 'A question for you is coming' : 'No more questions') + '</h2><p>' + (V.away ? 'This continues when Claude is open again.' : isIn ? 'You can read it while it comes in.' : 'The post is here in <span data-left>' + left(V.clock.text) + '</span>. ' +
      (V.auto ? 'Claude chooses for you. You can change everything when it is here.' : isEarly ? 'You can wait here or work on another day.' : 'Your choices go in as you made them.')) + '</p>' + early() +
      (work.length ? '<h3>' + (isIn ? 'What Claude fixed' : 'What Claude is fixing') + '</h3><ul class="work">' + work.map(([t, was]) => [t, was || isIn]).map(([t, isDone]) => '<li class="' + (isDone ? 'done' : '') + '"><span aria-hidden="true">' + (isDone ? '✓' : '') + '</span><span>' + h.esc(t.charAt(0).toUpperCase() + t.slice(1)) + '<span class="unseen">' + (isDone ? ', done' : ', now') + '</span></span></li>').join('') + '</ul>' : '') +
      (order.length ? '<h3>Read the sources</h3><div>' + order.map((k) => pick('doc:' + k, null, h.esc(dated(k, V.docs[k])), V.opening.includes(k) ? 'Opening' : 'Read ›')).join('') + '</div>' : '') + '</aside>'
  }
  const scores = () => (marks && V.score?.marks.length ? '<p class="fine">Another Claude, which did not write the post, gives these marks.</p><ul class="marks">' + V.score.marks.map(([k, v]) => '<li><span>' + h.esc(k) + '</span><span class="bar"><i style="width:' + v * 10 + '%"></i></span><b>' + v + '</b></li>').join('') + '</ul>' : '')
  function why() { // the strip says what it scores while he is still being asked something: the reason is one click away
    const s = V.score, point = s && !s.passes && (s.gate || s.holds)
    return point && q()?.q !== 'weak' ? '<div>' + btn('marks', marks ? 'Hide the scores' : 'Why it scores ' + s.total, 'link', 'aria-expanded="' + marks + '"') + (marks ? '<p>' + h.esc(point) + '</p>' + scores() : '') + '</div>' : ''
  }
  function wish() { // one box for the whole post
    return (V.later.length ? '<p class="fine">After this change: ' + V.later.map((t) => '“' + h.esc(short(t, 120)) + '”').join(', then ') + '</p>' : '') + (asking
      ? '<div class="tellall"><label for="t-ask">What should Claude change in the whole post?</label><textarea id="t-ask" rows="3" maxlength="3000" placeholder="For example: make it about pricing, or cut it to half"></textarea><div class="flex">' +
        btn('asked', 'Send to Claude', 'primary') + btn('unask', 'Cancel') + '</div></div>'
      : '<div>' + btn('ask', 'Tell Claude what to change in the post', 'link') + '</div>')
  }
  const isAsked = () => !!V.wants && picture // he asked for a picture in the box under a question: that comes first now
  const isDrawing = () => !!V.job && V.job.state !== 'failed'
  function also() { // a question never keeps him from asking for something else
    if (!V.here || V.approved) return ''
    return '<div class="also">' + why() + wish() + (isAsked() ? '' : visual()) + (V.queue.some((x) => ['open', 'mine', 'close', 'slips', 'echo'].includes(x.q)) || V.queue.length > 1 ? '<div>' + btn('quiet', 'Skip all questions', 'link') + '</div>' : '') + named() + onward() + '</div>'
  }
  function ready() {
    const s = V.score, lines_ = V.lines.some((l) => l.busy), busy = isChanging() || V.fitting, done = V.state === 'ready', over = V.length - MOST
    if (V.approved) {
      const next = h.next(date), shows = V.picture && !V.stale && !isDrawing()
      return '<aside class="panel"><h2 tabindex="-1" class="picked"><span class="tick" aria-hidden="true">✓</span>Approved</h2><p>' + (V.copied ? 'The text is copied. Now paste it into LinkedIn' : 'Copy the text, then paste it into LinkedIn') + (shows ? ' and add the ' + (VISUAL[V.format] || 'image') : '') + '.' + '</p><div class="actions stack">' +
        btn('copy:post', copied === 'post' ? 'Copied ✓' : V.copied ? 'Copy the text again' : 'Copy the text', 'primary') + (V.comment ? btn('copy:comment', copied === 'comment' ? 'Copied ✓' : 'Copy the first comment') : '') + (shows ? save('button') : '') + '</div><p class="fine">Is it on LinkedIn? ' + btn('posted', 'I posted it', 'link') + '</p>' +
        (V.after.length ? '<div class="warn"><p>You approved this before the check was done. ' + V.after.map(h.esc).join(' ') + '</p>' + (V.slips.length ? btn('slips:fix', V.slips.length > 1 ? 'Correct them' : 'Correct it') : '') + '</div>' : '') +
        (V.late ? '<div class="warn"><p>' + (V.late > 1 ? count(V.late) + ' facts in it still need' : 'One fact in it still needs') + ' a look.</p>' + btn('late', V.late > 1 ? 'Look at them' : 'Look at it') + '</div>' : '') + said() + visual() +
        '<div class="between">' + btn('revoke', 'Undo approval', 'link') + (next ? btn('next-day', next.label + ' ›', 'link') : '') + '</div></aside>'
    }
    const open = V.late, facts = listed(), isRaw = typeof V.raw === 'string', alone = facts.filter((c) => c.state === 'view').length, his = facts.filter((c) => c.state === 'yours').length
    const title = V.away && (busy || V.auto) ? 'Claude is closed' : V.improving && !lines_ ? (V.asks ? 'Claude is reading your question' : V.wish ? 'Claude is changing the post' : 'Claude is trying a better version') : lines_ ? 'Claude is changing ' + busyLines() : V.answering ? 'Claude is working your answer in' : V.fitting ? 'Claude makes the rest fit' : V.auto ? 'Claude is finishing it for you'
      : V.lapsed ? 'Approve it again' : done ? 'Ready for your approval' : 'You can approve it now'
    const about = V.away && !done ? 'Claude continues when you open it.' + (busy ? '' : ' You can approve the post as it is.')
      : busy ? (V.improving ? (V.asks ? 'The answer is here in ' + left(V.clock.change) + '.' : V.wish ? 'The new text is here in ' + left(V.clock.change) + '. You can go on in the meantime: what you change yourself stays.' : 'It takes the place of yours only if it scores better. You know in ' + left(V.clock.change) + '.') + ' You can approve it then.' : V.answering ? 'It goes where it fits best, and the lines around it follow. You can approve it in ' + left(V.clock.change) + '.' : V.fitting ? 'It reads the post with your change and corrects what no longer fits. You can approve it in ' + left(V.clock.change) + '.' : 'You can approve it in a few seconds.')
      : V.auto ? 'Claude may still change a line. This usually takes under a minute.'
        : (V.lapsed === 'image' ? 'The ' + (VISUAL[V.format] || 'image') + ' is new. Look at it, then approve the post with it. ' : V.lapsed === 'text' ? 'The text changed after you approved it. ' : V.lapsed ? 'Something changed after you approved it. ' : '') +
          (!done ? 'Claude is still ' + (isChecking() ? 'checking the facts' : 'scoring it') + '. If Claude has a question, you see it here.'
            : (isRaw ? 'Claude could not improve this text. ' + (V.raw ? V.raw + ' ' : '') : '') + (V.unchecked ? 'Claude could not check every fact. ' : facts.length ? (facts.length > 1 ? 'The facts are checked' : 'The one fact in it is checked') + (alone ? ', and you kept ' + (alone > 1 ? alone + ' as they are' : 'one as it is') : '') + '. ' + (his ? (his > 1 ? count(his) + ' of them have' : his === facts.length ? 'It has' : 'One of them has') + ' no source except you. ' : '') : '') +
              (!s ? (V.unchecked ? '' : 'Claude could not score this text. ') + (V.trouble && V.trouble !== V.raw ? V.trouble + ' ' : '') + 'You can approve it as it is.'
                : 'Claude scores the text ' + s.total + ' out of 10. The target is ' + V.bar + '.' + (s.passes || V.offer ? '' : V.second === 'trying' ? ' You can approve it as it is.' : (V.second === 'no' ? ' Claude tried another version, and it was not better.' : '') + ' You can approve it as it is, or let Claude ' + (isRaw ? 'try again.' : V.second === 'no' ? 'try once more.' : 'improve it.'))))
    const point = done && s && !s.passes ? s.gate || s.holds : ''
    const isTrying = V.second === 'trying' && done && !V.away
    return '<aside class="panel"><h2 tabindex="-1">' + title + '</h2><p class="about">' + h.esc(about) + '</p>' + (done ? offer() : '') + (isTrying ? thinking('Claude is writing a better version. This one stays until you say so') : '') + (V.question ? '<p class="warn">The text still has an open note in square brackets. Fill it in or delete it before you approve.</p>' : '') +
      (over > 0 ? '<div class="warn"><p><b>The post is too long for LinkedIn.</b> It takes 3,000 characters, and this has ' + V.length.toLocaleString('en-GB') + '.</p>' + (busy ? '' : btn('fitin', 'Let Claude shorten it')) + '</div>' : '') +
      (open && !busy && done ? '<div class="between point"><span>' + (open > 1 ? count(open) + ' facts still need' : 'One fact still needs') + ' a look from you.</span>' + btn('claims', open > 1 ? 'Look at them' : 'Look at it', 'link') + '</div>' : '') +
      '<div class="actions stack">' + btn('approve', V.auto && !busy ? 'Approve it as it is' : V.offer ? (peek ? 'Approve mine' : 'Approve this one') : 'Approve', V.auto || V.offer ? '' : 'primary', busy ? 'disabled' : '') + (done && !isTrying && !V.offer && (isRaw || s && !s.passes) ? btn('stronger', isRaw ? 'Try again' : V.second === 'no' ? 'Let Claude try once more' : 'Let Claude improve it') : '') +
      (done && (V.unchecked || !s && V.unscored) ? btn('go', V.unchecked ? 'Check the facts again' : 'Score it again') : '') + '</div><p class="fine">Approving does not post anything.</p>' + took() + said() +
      (point ? '<div class="point"><p>' + h.esc(point) + '</p>' + (s.weak ? btn('weakest', 'Show me the weakest line', 'link') : '') + (s.marks.length ? btn('marks', marks ? 'Hide the scores' : 'See the scores', 'link', 'aria-expanded="' + marks + '"') : '') + '</div>'
        : done && s?.marks.length ? '<div>' + btn('marks', marks ? 'Hide the scores' : 'See the scores', 'link', 'aria-expanded="' + marks + '"') + '</div>' : '') +
      (done ? scores() : '') +
      named() + wish() + visual() + onward() + '</aside>'
  }
  function named() { // Claude wrote what he would do or thinks, and no source of his says it. It is his name under the post
    return V.names.length && V.state === 'ready' && !V.offer ? '<div class="named"><h3>Claude wrote this in your name</h3>' + V.names.map((x, n) => '<blockquote class="each"><span>' + lines(x.words) + '</span><div class="flex">' + btn('name:keep:' + n, 'That is me', 'link', 'aria-label="That is me: ' + h.esc(x.words) + '"') + btn('name:out:' + n, 'Take it out', 'link', 'aria-label="Take it out: ' + h.esc(x.words) + '"') + '</div></blockquote>').join('') + '</div>' : ''
  }
  function onward() { // he may leave this one as it is and go on
    const next = V.away || V.offer ? null : h.next(date)
    return next ? '<div class="onward">' + btn('next-day', next.label + ' ›', 'link') + '</div>' : ''
  }
  function side() {
    if (src && current()) return source()
    if (sure && catches()) return really()
    if (V.state === 'failed')
      return '<aside class="panel"><h2 tabindex="-1">Claude stopped</h2><p>' + h.esc(V.why) + ' Your ' + (V.here ? 'text' : 'story') + ' is saved.</p><div class="actions stack">' + btn('go', 'Try again', 'primary') + (V.here ? '' : asIs() + btn('others', 'Pick another story')) + '</div></aside>'
    if (V.state === 'stopped')
      return '<aside class="panel"><h2 tabindex="-1">Stopped</h2><p>' + (V.here ? 'Your text is saved. You can change it and approve it without Claude.' : 'Your story and your choices are saved.') + (V.trouble ? ' ' + h.esc(V.trouble) : '') + '</p><div class="actions stack">' +
        btn('go', 'Continue', 'primary') + (V.here ? (V.approved ? btn('copy:post', 'Copy the text') : btn('approve', 'Approve')) : asIs()) + '</div></aside>'
    const x = q()
    if (x) {
      const more = V.approved ? 1 : V.queue.length
      const isRaw = typeof V.raw === 'string'
      const off = V.here && V.trouble && !V.said && (V.unchecked || V.unscored || isRaw) ? '<p class="notice">' + (isRaw ? 'Claude could not improve this text. ' : '') + h.esc(V.trouble) + ' You can still change the text and approve it.</p>' : ''
      return '<aside class="panel">' + off + lapsed() + said() + (isAsked() ? '<div class="first-this">' + visual() + '</div>' : '') + question(x) + (x.q === 'open' ? '' : early()) + (V.here && more > 1 ? '<p class="fine">There is more to look at after this. All of it is optional.</p>' : '') + also() + (V.second === 'trying' && !V.away && !V.offer ? '<p class="fine">Claude is also writing a better version. This one stays until you say so.</p>' : '') + offer() + '</aside>' // the better version comes last: nothing he is about to press moves
    }
    return V.here ? ready() : reading()
  }

  /* ---------- what Claude is doing ---------- */
  const isChecking = () => (V.clock.doing ? V.clock.doing === 'facts' : V.clock.bars[1][1] < 1)
  function status() {
    if (lost) return ['This page lost its connection. It tries again by itself.', '', false]
    if (V.state === 'failed') return ['Claude stopped. Your ' + (V.here ? 'text' : 'story') + ' is saved.', '', false]
    if (V.state === 'stopped') return ['Stopped. Everything so far is saved.', '', false]
    if (V.away) return ['Open Claude to continue. Open your LinkedIn project in Claude, and this continues by itself.', '', false]
    const slow = V.clock.slow ? 'This takes longer than usual. ' : '', eta = V.here ? '' : soon('Post in ', V.clock.text)
    if (!V.here) {
      if (V.arriving.length) return ['The post is arriving', 'Almost here', true]
      if (V.again_try) return ['Claude is trying again', eta, true]
      if (V.opening.length && !V.clock.bars[0][1]) return ['Claude is reading the sources', eta, true]
      return [slow + (V.fixes.length && q() ? 'Claude is fixing: ' + short(V.fixes[V.fixes.length - 1], 110) : 'Claude is writing your post'), eta, true]
    }
    const rest = V.clock.slow ? 'Still working' : 'Done in ' + left(V.clock.all)
    if (V.lines.some((l) => l.busy)) return [slow + (V.lines.some((l) => l.busy === 'correct') ? 'Claude is correcting this line and what follows from it' : 'Claude is changing ' + busyLines()), rest, true]
    if (V.improving) return [V.asks ? 'Claude is reading your question' : V.wish ? 'Claude is changing the post' : 'Claude is trying a better version', soon(V.asks ? 'Answer in ' : V.wish ? 'New text in ' : 'Done in ', V.clock.change), true]
    if (V.fitting) return [V.answering ? 'Claude is working your answer in' : 'Your change is in. Claude makes the rest fit', rest, true]
    if (V.again_try) return ['Claude is trying again', rest, true]
    if (V.auto) return [V.again ? 'Claude changed a line and checks it again' : 'Claude is finishing it for you', 'Usually under a minute', true]
    if (V.again && V.clock.all) return [slow + 'Claude is checking your change', rest, true]
    if (V.clock.bars[1][1] < 1) return [slow + 'You can read it. Claude is checking the facts', rest, true]
    if (V.clock.bars[2][1] < 1) return [slow + 'The facts are checked. Claude is scoring it', rest, true]
    if (V.offer) return ['A version that scores ' + V.offer.total + ' is ready', 'Your turn', false]
    const parts = [V.own ? 'Your own words' : 'Written', V.unchecked ? '' : 'checked', V.score ? 'scored ' + V.score.total + ' out of 10' : ''].filter(Boolean)
    return [V.approved ? 'Approved. You post it on LinkedIn yourself.' : typeof V.raw === 'string' ? 'Written, not improved' : and(parts), V.approved ? '' : 'Your turn', false]
  }
  const busyLines = () => { const n = V.lines.filter((l) => l.busy).length; return n > 1 ? count(n).toLowerCase() + ' lines' : 'one line' }
  const isLong = () => lost && performance.now() - lostAt > 25000 // by itself it is back within seconds, or not at all
  const isOffer = () => !!V.offer && !!V.score && !V.approved && !status()[2] && !lost && !V.away
  function strip() {
    const [now, eta, run] = status()
    if (lost || V.away)
      return '<div class="warn halt"><p><b>' + (lost ? 'This page lost its connection.' : 'Open Claude to continue.') + '</b> <span data-now class="unseen">' + h.esc(now) + '</span>' +
        (lost ? 'It tries again by itself' + (isWriting() ? ', and what you typed stays.' : '.') + (isLong() ? ' If this stays, ' + (isWriting() ? 'copy the words you are typing. Then open' : 'open') + ' the page again from your LinkedIn project in Claude.' : '') : 'Open your LinkedIn project in Claude, and this continues by itself.') + '</p>' +
        (lost || V.state !== 'writing' ? '' : '<div class="flex">' + (V.here ? '' : asIs()) + btn('stop', 'Stop', 'link') + '</div>') + '</div>'
    const asks = !run && V.here && eta === 'Your turn' // on a phone the post comes first, and this leads to the question under it
    const none = (n) => (n === 0 && typeof V.raw === 'string' && !run ? 'Not improved' : n === 1 && V.unchecked && !run ? 'Not checked' : n === 2 && V.unscored ? 'No score' : '')
    return '<div class="between' + (eta ? '' : ' alone') + '"><p class="now">' + (run ? '<span class="pulse" aria-hidden="true"></span>' : '') + (isOffer() ? btn('offered', '<span data-now>' + h.esc(now) + '</span>', 'link') : '<span data-now>' + h.esc(now) + '</span>') + '</p><div class="flex"><b data-eta' + (asks ? ' class="wide"' : '') + '>' + h.esc(eta) + '</b>' + (asks ? btn('turn', 'Your turn ↓', 'link narrow') : '') + (run ? btn('stop', 'Stop', 'link') : '') + '</div></div><ol class="track' + (V.own ? ' two' : '') + '">' +
      V.clock.bars.map(([name, x, far], n) => V.own && !n ? '' : '<li class="' + (none(n) ? 'none' : x >= 1 ? 'done' : x > 0 ? 'on' : '') + '"><span class="bar"><i data-bar="' + n + '" style="width:' + far * 100 + '%"></i></span>' + (none(n) || (n === 1 ? '<span class="long">' + name + '</span><span class="brief">Facts</span>' : name)) + '<span class="unseen">' + (none(n) ? '' : x >= 1 ? ', done' : x > 0 ? ', now' : ', to come') + '</span></li>').join('') + '</ol>'
  }
  function top() {
    const asks = !V.approved && !V.auto && (V.queue.length || !V.here) && !['failed', 'stopped'].includes(V.state)
    const inPanel = !src && !q()
    const move = (act, label, can, keys, short) => btn(act, label, '', (can ? '' : 'disabled ') + 'title="' + KEY + short + '" aria-keyshortcuts="' + keys + '"')
    return '<div class="trail top"><div class="flex from">' + btn('home', '‹ Week', 'link') + (V.approved ? '' : '<div class="flex steps">' + move('undo', 'Undo', V.undo, 'Control+Z Meta+Z', 'Z') + move('redo', 'Redo', V.redo, 'Control+Shift+Z Meta+Shift+Z', 'Shift+Z') + '</div>') + '</div><h1>' + h.when(date) + '</h1><div class="flex does">' + (asks ? btn('auto', 'Finish it for me') : '') +
      (V.here && !V.approved && !['stopped', 'failed'].includes(V.state) ? btn('approve', V.offer ? (peek ? 'Approve mine' : 'Approve this one') : 'Approve', (q() || V.offer ? '' : 'primary') + (inPanel ? ' narrow' : ''), isChanging() || V.fitting ? 'disabled' : '') : '') + '</div></div>'
  }

  /* ---------- drawing: only the part that changed, so a half-typed line, the focus and the scroll stay ---------- */
  function put(id, html, key = html) {
    if (keys[id] === key) return false
    keys[id] = key
    const box = $('#' + id), was = box.contains(document.activeElement) ? document.activeElement : null
    const field = was && BOX[was.id] ? [was.id, was.value, was.selectionStart] : null
    const act = was?.dataset?.act, para = was?.id, scroll = box.querySelector('.paper')?.scrollTop, title = box.querySelector('.doc h2')?.textContent
    box.innerHTML = html
    for (const x of box.querySelectorAll('input[id],textarea[id]')) { // what he typed there before
      const old = BOX[x.id] && half(BOX[x.id]())
      if (old !== undefined) x.value = old
      if (x.value && x.matches('textarea')) grow(x)
    }
    const again = field ? $('#' + field[0]) : para && $('#' + CSS.escape(para)) || act && box.querySelector('[data-act="' + CSS.escape(act) + '"]')
    if (field && again) { again.value = field[1]; again.focus({ preventScroll: true }); again.setSelectionRange(field[2], field[2]) }
    else if (was) (again || box.querySelector('h2') || $('h2') || h.root).focus({ preventScroll: true })
    const paper = box.querySelector('.paper')
    if (paper && scroll !== undefined && title === box.querySelector('.doc h2')?.textContent) paper.scrollTop = scroll
    return true
  }
  // When the panel changes by itself, a click that was already on its way must not press what now stands there
  const standing = () => [...$('#t-side').querySelectorAll('button')].map((b) => { const r = b.getBoundingClientRect(); return [b.dataset.act, r.left, r.top, r.right, r.bottom] })
  function settle(isNew, was) {
    if (!isNew) return
    const from = $('.pair').getBoundingClientRect().top, now = [...$('#t-side').querySelectorAll('button')].map((b) => b.dataset.act + '@' + Math.round(b.getBoundingClientRect().top - from)).join()
    const isHis = waits > 0 || performance.now() - Math.max(answered, acted) < 300 // the panel answers his own click
    if (placed && now !== placed && !src && !isHis) {
      shifted = { at: performance.now(), was }
      $('.beside').classList.add('settling')
      clearTimeout(settled)
      settled = setTimeout(() => $('.beside')?.classList.remove('settling'), 600)
    }
    placed = now
  }
  function isOther(b, e) { // the button he aimed at is gone, and this one took its place
    const since = performance.now() - shifted.at
    if (!e.detail || since > 600 || !b.closest('#t-side')) return false
    const was = shifted.was.find(([, l, t, r, u]) => e.clientX >= l && e.clientX <= r && e.clientY >= t && e.clientY <= u)
    return was ? was[0] !== b.dataset.act : since < 250 // where nothing stood before he can only mean what he sees, and nobody is faster than that
  }
  function around() { // while he writes in one line, the others go on being drawn around it
    const mine = $('#p-' + CSS.escape(typing))?.parentElement, html = post()
    if (!mine || keys['t-around'] === html) return
    keys['t-around'] = html
    const next = document.createElement('div')
    next.innerHTML = html
    const all = [...next.children], n = all.findIndex((x) => x.querySelector('#p-' + CSS.escape(typing)))
    if (n < 0) return
    for (const x of [...mine.parentElement.children]) if (x !== mine) x.remove()
    mine.before(...all.slice(0, n))
    mine.after(...all.slice(n + 1))
  }
  // A panel that is taller than the window moves with the page until its end shows, and back until its heading shows. Otherwise its last buttons were out of reach
  let way = '', seenAt = 0
  function slide(isNew) {
    const b = $('.beside')
    if (!b) return
    const by = scrollY - seenAt, set = (to, all) => { way = to; for (const k of ['top', 'bottom', 'marginTop', 'marginBottom', 'alignSelf']) b.style[k] = all[k] || '' }
    seenAt = scrollY
    const edge = parseFloat(getComputedStyle(b).getPropertyValue('--edge')), end = innerHeight - b.offsetHeight - 12
    if (isNew || isNarrow() || end >= edge) return way && set('', {})
    const to = by > 0 ? 'down' : by < 0 ? 'up' : way
    if (!to) return
    const r = b.getBoundingClientRect(), all = b.parentElement.getBoundingClientRect() // it goes on from where it stands: down it hangs from above, up from below
    if (to === 'down') set(to, { top: end + 'px', marginTop: to === way ? b.style.marginTop : r.top - all.top + 'px' })
    else set(to, { top: 'auto', bottom: innerHeight - b.offsetHeight - edge + 'px', alignSelf: 'end', marginBottom: to === way ? b.style.marginBottom : all.bottom - r.bottom + 'px' })
  }
  const onScroll = () => { if (h && V && big < 0) slide() }
  function draw() {
    if (!V || !h || h.held(draw)) return
    if (!$('#t-top')) {
      keys = {}
      h.root.innerHTML = '<div class="write"><div id="t-top"></div><div id="t-strip" class="strip"></div><div id="t-say" role="alert"></div><div class="reading pair"><article class="box">' + h.byline() +
        '<div id="t-post" class="post"></div><div id="t-below"></div></article><div class="beside"><div id="t-side"></div><div id="t-facts"></div></div></div><div id="t-big"></div><div id="t-spoken" class="unseen" role="status" aria-live="polite"></div></div>'
    }
    if (src && !current()) src = null
    if (big >= 0 && !V.picture?.show?.[big]) big = -1
    h.layer(!!src || big >= 0)
    bar()
    put('t-big', viewer())
    put('t-top', top())
    const [now, eta, run] = status()
    put('t-strip', strip(), [run, eta === 'Your turn', isOffer(), lost, isLong(), lost && isWriting(), V.away, V.unscored, V.unchecked, typeof V.raw, ...V.clock.bars.map((b) => Math.ceil(b[1] >= 1 ? 2 : b[1]))].join())
    if ($('[data-now]').textContent !== now) $('[data-now]').textContent = now
    if ($('[data-eta]') && $('[data-eta]').textContent !== eta) $('[data-eta]').textContent = eta
    h.root.querySelectorAll('[data-bar]').forEach((x) => { x.style.width = V.clock.bars[x.dataset.bar][2] * 100 + '%' })
    put('t-say', (trouble ? '<div class="warn between"><span>' + h.esc(lost && cutOff ? 'Your last click was not saved. Your words are still here.' : trouble) + '</span>' + btn('hush', 'Close', 'link') + '</div>' : '') + adrift().map(([, v], n) => '<div class="warn"><p>You began to change a line, and that line ' + (v.id && line(v.id) ? 'is different now' : 'is no longer in the post') + '. These are your words:</p><blockquote>' + lines(v.text) + '</blockquote><div class="flex">' + (V.approved ? '' : btn('mywords:' + n, v.id && line(v.id) ? 'Use my words instead' : 'Put my words in the post')) + btn('unsaved:' + n, 'Discard them', 'link') + '</div></div>').join(''))
    if (typing) around()
    else put('t-post', post())
    put('t-below', below())
    const was = standing(), ask = q()
    if (stands !== (stands = ask ? nameOf(ask) : '')) keep('q', stands || undefined)
    const isNew = [put('t-side', side()), put('t-facts', isFinal() ? checks() : '')].includes(true)
    $('.pair').classList.toggle('post-first', V.here && !V.approved)
    $('.write').classList.toggle('runs', status()[2])
    settle(isNew, was)
    if ($('[data-left]')) $('[data-left]').textContent = left(V.clock.text)
    if ($('[data-pic]')) $('[data-pic]').textContent = V.away ? 'Waiting for Claude' : soonIn(V.job)
    const spot = $('#spot'), sheet = $('.paper'), row = spot?.closest('.rows > div'), from = row?.previousElementSibling || row || spot
    const isSpot = spot && sheet && src && src.shown !== src.id + src.x
    if (isSpot) {
      src.shown = src.id + src.x
      const box = isLow() && !isSheet() ? $('.panel.doc') : sheet // in a low window the whole panel scrolls, not the paper in it
      box.scrollTop = from.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop - (box !== sheet ? 60 : row ? 0 : Math.min(110, sheet.clientHeight / 3))
    }
    const at = src?.id && src.id + src.x
    if (at && at !== faced) $('#p-' + src.id)?.scrollIntoView({ block: isSheet() ? 'start' : 'nearest' }) // the sheet covers the lower half: his line stays in sight above it
    faced = at || ''
    if (isSpot && !(isLow() && !isSheet())) { // part of the panel is below the edge: the words come first
      const r = spot.getBoundingClientRect()
      if (r.top < 64 || Math.min(r.bottom, r.top + 80) > innerHeight - 8) spot.scrollIntoView({ block: r.height > innerHeight / 2 ? 'start' : 'center' })
    }
    const title = ($('#t-side h2')?.textContent || '').replace('✓', '')
    slide(title !== titled)
    const stage = now.replace(/Claude is fixing: .*/, 'Claude is writing your post')
    if (stage !== heard || title !== titled || news) {
      const all = [stage !== heard && stage, stage !== heard && V.state === 'failed' && V.why, news && 'Your line now reads: ' + news, title !== titled && !stage.startsWith(title) && title]
      heard = stage; titled = title; news = ''
      $('#t-spoken').textContent = all.filter(Boolean).map((t) => t.trim().replace(/([^.?!:…])$/, '$1.')).join(' ')
    }
    const name = h.when(date) + ', your post'
    if (document.title !== name) document.title = name
  }

  /* ---------- the server ---------- */
  const number = (v) => Number(v.slice(v.lastIndexOf(':') + 1)), keyOf = (v) => v.slice(0, v.lastIndexOf(':'))
  function glow(ids) {
    ids.forEach((id) => fresh.add(id))
    setTimeout(() => ids.forEach((id) => fresh.delete(id)), 2600)
  }
  function resume() { // he was typing when the post went away or the page closed: the box is open again with his words
    if (!V.here || V.approved || !['ready', 'writing'].includes(V.state)) return
    const at = V.lines.find((l) => !l.busy && half('tell:' + words(l)))
    if (at) { sel = at.id; telling = true }
    else if (half('ask')) asking = true
    else if (half('pic')) picture = true
    if (half('note')) { noting = true; noteWas = half('note-was') ?? V.comment }
  }
  function take(v, since = 0) { // since: when this was asked for. An answer that was on its way already does not show that the connection is back
    if (going) return
    const to = v.gone ? v.to : v.moved
    if (to && V && !v.far) { follow(to, v); return }
    if (v.gone) { const { busy, why, posted } = v, said = trouble; close(); h.gone(busy, why || said, posted); return }
    if (V && keyOf(V.v) === keyOf(v.v) && number(v.v) < number(V.v)) return
    const before = V?.here && V.v && keyOf(V.v) === keyOf(v.v) || V?.here && v.story.hook === V.story.hook ? new Set(V.lines.map(words)) : null, now = []
    const isMore = V && ['open', 'close'].some((x) => V.more.includes(x) && v.new[x]), had = V?.story.hook || ''
    if (!v.here && V?.here) high = []
    const old = before && V.lines.map((l) => ({ id: l.id, x: words(l) })), isLess = !!old && old.some((x) => !v.lines.some((l) => words(l) === x.x))
    if (sure && V.digest !== v.digest) { sure = false; trouble = 'Not approved yet: the text changed while you were about to approve it. Read it, then press Approve again.' }
    if (cutOff && since > cutOff) { cutOff = 0; if (trouble) { trouble = BACK; setTimeout(() => { if (V && trouble === BACK) { trouble = ''; draw() } }, 12000) } }
    const isFirst = !V
    V = v
    story = v.story.hook
    if (trouble.startsWith('Claude is still') && !isChanging() && !v.fitting) trouble = ''
    if (isFirst) { stands = half('q') || ''; resume() } // the page was loaded again: the same question stands there
    v.clock.bars.forEach((b, n) => { b[2] = high[n] = b[1] < 1 ? Math.max(b[1], Math.min(.96, high[n] || 0)) : 1 }) // a step that starts again never falls back
    at = performance.now()
    lost = false
    if (before) for (const l of v.lines) if (!before.has(words(l)) && !l.busy) { now.push(l.id); news = words(l) }
    if (now.length || isLess && !v.lines.some((l) => l.busy)) { moved = now; prior = old; showing = false }
    else if (!before) { moved = []; prior = null; showing = false }
    if (now.length) glow(now)
    if (sel && !line(sel)) { sel = null; telling = false }
    if (!v.approved) late = false
    if (v.approved || !catches()) sure = false
    if (!v.offer) peek = false
    if (v.replaced) other = true
    if (v.moved) { went = v.moved; left_ = had }
    else if (v.story.hook === left_) went = left_ = '' // the one he had open stands here again
    if (!v.wants) wanted = ''
    else if (v.wants !== wanted) { wanted = v.wants; picture = true; keep('pic', v.wants) } // he asked for a picture under a question: the box is open with his words
    const isAsking = v.pic_ask && v.pic_ask !== questioned && v.picture && !v.wants // nothing is drawn yet: the box stays open under the question, and what he types is the answer
    questioned = v.pic_ask
    if (isAsking) { picture = true; if (v.pic_left || waits > 0) keep('pic', v.pic_left || undefined) }
    draw()
    if (isAsking && waits > 0) $('#t-pic')?.focus({ preventScroll: true })
    if (now.length === 1 && !src && !typing && !isNarrow()) $('#p-' + now[0])?.scrollIntoView({ block: 'nearest' }) // more than one: the page stays where he reads
    const card = isMore && $('.ask')
    if (card && card.getBoundingClientRect().top < 60) card.scrollIntoView({ block: 'start' }) // the new ones are on top
  }
  async function follow(to, v) { // the post he has open went to another day, from the week or from the chat: he stays in it, with everything he typed
    const mine = turn
    going = true
    const isIn = await h.follow(to).catch(() => false)
    if (mine !== turn) return
    going = false
    if (!isIn) return take({ ...v, far: true }) // no week on the board shows that day yet
    date = along = to
    went = left_ = ''
    hurry = true
    draw()
  }
  const view = (seen, wait) => h.api('/live?date=' + date + '&seen=' + encodeURIComponent(seen) + '&wait=' + wait)
  async function watch(mine) {
    let misses = 0
    while (mine === turn) {
      if (document.hidden) { await new Promise((go) => document.addEventListener('visibilitychange', go, { once: true })); continue }
      try {
        const busy = V && (V.state === 'writing' || V.job)
        if (going) { await new Promise((go) => setTimeout(go, 60)); continue }
        const on = date, since = performance.now(), v = await view(V?.v || '', V ? (lost || hurry ? 0 : busy ? 2 : 15) : 0)
        if (mine !== turn) return
        if (on !== date) continue // it is about the day he was on before
        hurry = false
        misses = 0
        take(v, since)
      } catch (e) {
        if (mine !== turn) return
        if (!V) { trouble = e.message; close(); h.gone(false, e.message); return }
        if (++misses > 1 && !lost) { lost = true; lostAt = performance.now(); draw() }
        await new Promise((go) => setTimeout(go, Math.min(4000, 700 * misses)))
      }
    }
  }
  function send(body) { // one after the other, so two quick clicks arrive in the order he made them
    const mine = turn
    trouble = along = ''
    other = showing = false
    cutOff = 0
    waits++
    const seen = V.v // it is meant for this post, wherever that stands when the click arrives
    const job = chain.then(async () => {
      const out = await h.api('/live', { date, seen, ...body })
      if (mine === turn) take(await view(seen, 0))
      return out
    })
    chain = job.catch(() => {}).then(() => { waits = Math.max(0, waits - 1); answered = performance.now() })
    return job.catch(async (e) => {
      if (mine !== turn) return null
      cutOff = e.message === 'Failed to fetch' ? performance.now() : 0
      trouble = cutOff ? 'Your last click was not saved, because this page lost its connection. Your words are still here.' : e.message
      const since = performance.now()
      try { take(await view(seen, 0), since) } catch { /* the loop above says that the board is gone */ }
      draw()
      return null
    })
  }

  /* ---------- his clicks ---------- */
  const first = (id) => { const all = line(id).segs, n = all.findIndex((g) => isRead(g.c)); return n < 0 ? all.findIndex((g) => hasSource(g.c)) : n }
  function openSource(id, n) {
    const g = line(id)?.segs[n]
    src = g && hasSource(g.c) ? { id, x: g.x, at: g.c.at } : null
  }
  function type() {
    const p = $('#p-' + sel), l = line(sel), mine = begun(l)
    typing = sel
    src = null
    base = words(l)
    p.textContent = mine ? mine.text : words(l)
    p.parentElement.classList.add('typing')
    p.contentEditable = 'plaintext-only'
    p.removeAttribute('aria-expanded')
    p.setAttribute('role', 'textbox')
    p.setAttribute('aria-multiline', 'true')
    p.setAttribute('aria-label', 'Your line')
    p.parentElement.querySelector('.tools')?.remove()
    p.insertAdjacentHTML('afterend', tools(l))
    p.focus()
    getSelection().selectAllChildren(p)
    getSelection().collapseToEnd()
  }
  // What stands in the line he types in. A dictation tool puts every new line in a box of its own, and those are line breaks too.
  function written(at) {
    let out = ''
    for (const n of at.childNodes) {
      if (n.nodeType === 3) out += n.data
      else if (n.nodeName === 'BR') out += '\n'
      else out += (/^(DIV|P)$/.test(n.nodeName) && out && !out.endsWith('\n') ? '\n' : '') + written(n)
    }
    return out
  }
  function endTyping(isSaving) {
    const id = typing, p = $('#p-' + id), now = p && written(p).trim(), was = base, key = 'type:' + was, of = story
    if (!id) return
    typing = null
    theirs = ''
    keys['t-post'] = ''
    sel = null
    if (isSaving && p && now !== was) {
      keep(key, { text: now, base: was, id })
      sending.add(was)
      send({ do: 'type', p: id, text: now, was }).then((ok) => { // refused: his words stay, also when he has left the post by now
        sending.delete(was)
        if (ok) forget(key, of)
        if (!V || story !== of) return
        if (!ok && !typing && line(id) && !V.approved) {
          forget(key)
          theirs = words(line(id))
          keep('type:' + words(line(id)), { text: now, base: words(line(id)), id }) // Save once more puts them in the place of the line as it is now
          sel = id
          draw()
          type()
        }
        draw()
      })
    } else if (isSaving) forget(key)
    draw()
    $('#p-' + id)?.focus({ preventScroll: true })
    if (isSaving) $('#p-' + id)?.scrollIntoView({ block: 'nearest' })
  }
  function grow(x) { // a box is as tall as what he typed, up to a third of the window
    x.style.height = ''
    if (x.scrollHeight > x.clientHeight + 1) x.style.height = Math.min(x.scrollHeight + x.offsetHeight - x.clientHeight, Math.max(120, innerHeight / 3)) + 'px'
  }
  const onInput = (e) => {
    const box = BOX[e.target.id]
    if (e.target.matches('textarea')) grow(e.target)
    if (box && e.target.value.trim()) { keep(box(), e.target.value); if (e.target.id === 't-note') keep('note-was', noteWas) }
    else if (box) forget(box())
    else if (typing && e.target.id === 'p-' + typing) keep('type:' + base, written(e.target).trim() === base ? undefined : { text: written(e.target), base, id: typing })
  }
  // A box closes when Claude has the words. If they do not arrive, it is open again with them.
  function empty(box) { // nothing to send yet: the box says so, and the cursor is in it
    $(box).placeholder = 'Type here first, then send it.'
    aim = box
  }
  function hand(key, body, reopen) {
    const of = story
    return send(body).then((ok) => { if (ok) forget(key, of); else if (V && story === of) { reopen(); draw() } })
  }
  async function copy(what) {
    const out = await send({ do: 'copy', what, text: V.digest })
    if (!out) return
    try {
      await navigator.clipboard.writeText(out.text)
      copied = what
      draw()
      setTimeout(() => { copied = ''; draw() }, 2500)
    } catch {
      h.clip(out.text)
    }
  }
  const ACT = {
    home: () => { close(); h.home() }, others: () => { const day = date; close(); h.others(day) }, 'next-day': () => { const n = h.next(date); close(); h.open(n.date) },
    line(id, n) {
      if (!V.here || line(id)?.busy) return
      telling = false
      aim = came = '#p-' + id
      if (n === undefined && sel === id) { sel = src = null; return }
      sel = id
      if (n !== undefined && hasSource(line(id).segs[n]?.c)) openSource(id, n)
      else if (n !== undefined && isOpen(line(id).segs[n]?.c)) src = null // these words have no source: what is wrong with them stands under the line
      else if (isNarrow()) src = null // on a phone the source would cover what he can do with the line: Read the source stands first there
      else openSource(id, line(id).segs.findIndex((g) => isRead(g.c)))
    },
    fact(id, n) { sel = id; openSource(id, Number(n)); came = '[data-act="fact:' + id + ':' + n + '"]'; aim = src ? '.doc h2' : '#p-' + id },
    see(id, n) { sel = sel === id && isNarrow() ? id : null; openSource(id, n === undefined ? first(id) : Number(n)); came = '[data-act="see:' + id + (n === undefined ? '' : ':' + n) + '"]'; aim = '.doc h2' },
    doc(k) { src = { doc: k }; came = '[data-act="doc:' + k + '"]'; aim = '.doc h2' }, shut() { src = null; if (!isNarrow()) sel = null; telling = false; aim = came },
    step(by) { const all = used(), s = current(), n = all.findIndex((u) => u.id === s.id && u.x === s.x), t = all[(n + Number(by) + all.length) % all.length]; src = { id: t.id, x: t.x, at: t.at }; sel = t.id; came = '#p-' + t.id },
    opening: (n) => choose('opening', V.openings, 'open', n), closing: (n) => choose('closing', V.closings, 'close', n),
    next: (x) => send({ do: 'next', q: x }),
    back(x) { sel = src = null; send({ do: 'back', q: x }).then((ok) => { if (!ok || !V) return; stands = nameOf({ q: x }); draw(); if (isNarrow()) $('#t-side').scrollIntoView({ block: 'start' }); $('#t-side h2')?.focus({ preventScroll: true }) }) }, skip: (x) => send({ do: 'skip', q: x }), more: (x) => send({ do: 'more', what: x }),
    mine: (n) => send({ do: 'mine', n: Number(n), text: V.options[n].label, option: true }), said() { const v = $('#say').value.trim(); if (v) hand(BOX.say(), { do: 'mine', text: v }, () => {}); else empty('#say') },
    weak: (n) => send(n === 'keep' ? { do: 'weak' } : { do: 'weak', n: Number(n), text: q().better[n] }), weakest: () => send({ do: 'weakest' }),
    claim(how, n = 0) { const all = unproven(q()).map((y) => ({ p: y.p, words: y.words })); send({ do: 'claim', ...all[n], how, ...(how === 'keep' && all.length > 1 ? { also: all.slice(1) } : {}) }) },
    'line-shorter': () => change('shorter'), 'line-sharper': () => change('sharper'),
    tell() { telling = true; aim = '#tell' }, untell() { forget(BOX.tell()); telling = false; aim = '#p-' + sel }, told() { const v = $('#tell').value.trim(); if (v) change('tell', v, about()); else empty('#tell') },
    type, typed: () => endTyping(true), untype() { trouble = ''; forget('type:' + base); endTyping(false) }, unsaved: (n) => forget('type:' + adrift()[n][1].base),
    mywords(n) { // over the line as it is now, or back where the line stood
      const v = adrift()[n][1], l = v.id && line(v.id)
      sending.add(v.base)
      hand('type:' + v.base, l ? { do: 'type', p: l.id, text: v.text, was: words(l) } : { do: 'put', text: v.text.trim(), was: v.base }, () => {}).then(() => { sending.delete(v.base); draw() })
    },
    echo(how) { const x = q(); send({ do: 'echo', how, on: x.on, words: x.words }) },
    posted: () => send({ do: 'posted' }),
    quiet() { src = sel = null; send({ do: 'quiet' }) },
    claims() { // the question about them, whatever else is open
      const first = doubts()[0]
      sure = false
      if (['stopped', 'failed'].includes(V.state)) { sel = first?.p || null; aim = '#p-' + sel; return }
      send({ do: 'claims' }).then(() => { const x = V?.queue.find((y) => y.q === 'claim'); if (!x) return; stands = nameOf(x); draw(); if (isNarrow()) $('#t-side').scrollIntoView({ block: 'start' }); $('#t-side h2')?.focus({ preventScroll: true }) })
    }, slips(how) { sure = false; send({ do: 'slips', how: how === 'yes' ? 'fix' : how }).then((ok) => { if (ok && how === 'yes' && V && !catches() && !isChanging() && !V.fitting) ACT.anyway(); draw() }) },
    again(n) { const l = V.lines.filter((x) => words(x).includes(V.twice[n])).pop(); sure = false; if (!l) return; sel = l.id; src = null; draw(); $('#p-' + l.id)?.scrollIntoView({ block: 'center' }); aim = '#p-' + l.id },
    turn() { $('#t-side').scrollIntoView({ block: 'start' }); aim = '#t-side h2' },
    offered() { src = sel = null; draw(); $('.offer')?.scrollIntoView({ block: 'center' }); aim = '.offer h3' },
    changed() { // it stays until he does something else
      showing = !showing
      sel = src = null; peek = false
      draw()
      if (showing) $('.post del, .post ins')?.closest('.para').scrollIntoView({ block: 'center' })
      aim = '[data-act="changed"]'
    }, correct: (how) => send({ do: 'correct', how }),
    there() { const to = went; close(); h.open(to) },
    sure(how, id, n) { const g = line(id).segs[n]; sel = src = null; aim = '#p-' + id; send({ do: 'claim', p: id, words: g.x, how }) },
    use() { aim = '#t-side h2'; send({ do: 'use' }).then((ok) => { if (ok && V && hasChange()) { ACT.changed(); draw() } }) }, peek() { peek = !peek; sel = src = null; draw(); if (peek || isNarrow()) $(peek ? '.better' : '.offer')?.scrollIntoView({ block: peek ? 'start' : 'center' }); aim = peek ? '.better' : '.offer [data-act="peek"]' }, leave() { aim = '#t-side h2'; send({ do: 'leave' }) },
    fits: () => send({ do: 'visual', format: 'keep' }), redraw: () => send({ do: 'visual', format: 'better' }), fitin: () => send({ do: 'stronger', text: 'Cut the post to under 2,900 characters. Keep the hook, the strongest example and the closing question.' }),
    hush() { trouble = '' }, resume(id) { sel = id; src = null; draw(); type() }, discard: (id) => forget('type:' + words(line(id))),
    cut() { const p = sel, n = V.lines.findIndex((l) => l.id === p); aim = '#p-' + (V.lines[n + 1] || V.lines[n - 1])?.id; sel = src = null; send({ do: 'cut', p }) },
    undo() { sel = src = null; send({ do: 'undo' }) }, redo() { sel = src = null; send({ do: 'redo' }) },
    note() { noting = true; noteWas = half('note') === undefined ? V.comment : half('note-was') ?? V.comment; aim = '#t-note' }, unnote() { forget('note'); noting = false },
    noted() { const text = $('#t-note').value; noting = false; hand('note', { do: 'comment', text, was: noteWas }, () => { noteWas = V.comment; keep('note', text); keep('note-was', noteWas); noting = true }) }, // refused: Save once more puts his words in the place of the comment as it is now
    comment() { forget('note'); noting = false; send({ do: 'stronger', text: 'Write ' + (V.comment ? 'another' : 'a') + ' first comment for this post. Leave the post as it is.' }) },
    name(how, n) { const x = V.names[n]; if (x) send({ do: 'name', how, words: x.words }) },
    zoom() { // the spot he pressed stays under his finger
      zoomed = zoomed ? null : spotOf
      aim = '.leaf .sheet'
      draw()
      const box = $('.leaf')
      if (zoomed) { box.scrollLeft = box.scrollWidth * zoomed[0] - box.clientWidth / 2; box.scrollTop = box.scrollHeight * zoomed[1] - box.clientHeight / 2 }
    },
    look(n = 0) { zoomed = null; big = Number(n); came = '[data-act="' + (n ? 'look:' + n : 'look') + '"]'; aim = '.viewer .primary' }, unlook() { big = -1; aim = $(came) ? came : '[data-act="look:0"]' }, leaf(by) { if (zoomed) zoomed = [0, 0]; big = Math.min(Math.max(0, big + Number(by)), V.picture.show.length - 1); aim = '[data-act="leaf:' + by + '"]:not(:disabled)' },
    repage() { const n = big; big = -1; sel = src = null; picture = true; if (V.picture.show.length > 1 && !half('pic')) keep('pic', 'On page ' + (n + 1) + ': '); aim = '#t-pic' },
    repic() { if ($('#t-pic').value.trim()) ACT.visual(VISUAL[V.format] ? V.format : 'post'); else empty('#t-pic') }, picture() { if (V.pic_left && half('pic') === undefined) keep('pic', V.pic_left); picture = true; aim = '#t-pic' }, unpicture() { forget('pic'); picture = false; if (V.wants) send({ do: 'visual', format: 'later' }) },
    visual(format) { const text = format === 'text' ? '' : $('#t-pic')?.value.trim(), was = picture; picture = false; questioned = ''; hand('pic', { do: 'visual', format, ...(text ? { text } : {}) }, () => { picture = was }) },
    marks() { marks = !marks }, late() { late = true },
    ask() { asking = true; aim = '#t-ask' }, unask() { forget('ask'); asking = false }, asked() {
      const text = $('#t-ask').value.trim()
      if (!text) { empty('#t-ask'); return }
      asking = false
      hand('ask', { do: 'stronger', text }, () => { asking = true })
      if (isNarrow()) $('#t-side').scrollIntoView({ block: 'start' }) // the box is far down on a phone, and what Claude says to it stands on top
    },
    nojob: () => send({ do: 'visual', format: 'stop' }),
    auto() { src = sel = null; send({ do: 'auto' }) }, stronger: () => send({ do: 'stronger' }), stop: () => send({ do: 'stop' }), norule: () => send({ do: 'norule' }), go: () => send({ do: 'go' }), story: () => send({ do: 'story' }),
    approve() {
      sel = src = null; telling = false
      if (catches() && !sure) { sure = true; draw(); aim = '#t-side h2'; if (isNarrow()) $('#t-side').scrollIntoView({ block: 'start' }); return }
      ACT.anyway()
    },
    anyway() { sure = false; sel = src = null; send({ do: 'approve', text: V.digest }).then(() => { if (V?.approved && $('#t-side')) $('#t-side').scrollIntoView({ block: 'nearest' }) }) }, revoke: () => send({ do: 'revoke', text: V.digest }), copy,
  }
  let spotOf = [0, 0] // where on the picture he pressed, from 0 to 1
  function choose(what, all, name, n) { // shown at once; his click carries the words, for the list can move while it travels
    V.choice[name] = Number(n)
    send({ do: what, n: Number(n), text: all[n] })
  }
  function change(how, text, about_ = '') {
    const p = sel, body = { do: 'line', p, how, ...(text ? { text: about_ ? 'About “' + about_ + '”: ' + text : text } : {}) }
    telling = false
    sel = src = null
    aim = '#p-' + p
    if (text) hand('tell:' + words(line(p)), body, () => { if (line(p) && !sel) { sel = p; telling = true } })
    else send(body)
  }
  function onClick(e) {
    if (!V || e.target.isContentEditable) return
    const b = e.target.closest('[data-act]')
    if (!b || b.disabled) return
    const [act, ...rest] = b.dataset.act.split(':'), isKey = !e.detail, now = performance.now()
    if (act === 'line' && e.detail === 2 && V.here && !line(rest[0])?.busy) { // a double click on a line: he wants to write in it
      pressed = [b.dataset.act, now]
      acted = now
      if (typing) endTyping(true)
      telling = false
      sel = rest[0]
      src = null
      draw()
      type()
      return
    }
    const cut = act === 'line' && !isKey && V.here ? chosen(rest[0]) : ''
    if (cut) { // he marked some words with the mouse: what he says next is about them
      if (typing) endTyping(true)
      sel = rest[0]
      src = null
      telling = true
      showing = false
      part = { p: rest[0], x: cut }
      acted = now
      draw()
      $('#tell')?.focus()
      $('.para.on .tools')?.scrollIntoView({ block: 'nearest' })
      return
    }
    const isAgain = ['line', 'step', 'undo', 'redo', 'leaf'].includes(act)
    if (b.dataset.act === pressed[0] ? now - pressed[1] < 400 && !isAgain : e.detail > 1 && act !== 'line') return // the second half of a double click, also when another button came under it
    if (isOther(b, e)) return
    if (act === 'zoom') { const r = b.getBoundingClientRect(); spotOf = isKey ? [0, 0] : [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height] }
    pressed = [b.dataset.act, now]
    acted = now
    shifted.at = -1e6
    $('.beside').classList.remove('settling')
    aim = ''
    if (!['approve', 'anyway', 'claims'].includes(act)) sure = false
    if (typing && !['typed', 'untype'].includes(act)) endTyping(true)
    if (['line', 'fact', 'see', 'step', 'claims', 'weakest'].includes(act)) peek = false // he goes on with his own text
    if (!['changed', 'use', 'marks'].includes(act)) showing = false
    if (act !== 'told') part = null
    ACT[act](...rest)
    if (!V) return
    draw()
    if (['line', 'shut', 'untell'].includes(act) && !isSheet()) $('.para.on .tools')?.scrollIntoView({ block: 'nearest' }) // what he can do with the line is in sight
    if (['line', 'see'].includes(act) && src && (act === 'see' && isKey || isSheet())) aim = '.doc h2'
    else if (act === 'line' && isKey && sel) aim = '.para.on .tools button' + (isNarrow() ? '' : ':not(.narrow)')
    const to = aim && $(aim), isAdrift = !document.activeElement || document.activeElement === document.body
    if (to && !typing) {
      to.focus({ preventScroll: !to.matches('input,textarea') })
      to.setSelectionRange?.(to.value.length, to.value.length) // he goes on after the words that are there
      to.closest('.tellall')?.scrollIntoView({ block: 'nearest' }) // the box with its buttons, not the first half of it
    }
    else if (isAdrift) ($('#t-side h2') || h.root).focus({ preventScroll: true })
  }
  function chosen(id) { // the words he marked in this line, when he did
    const s = getSelection(), p = $('#p-' + CSS.escape(id)), x = s && !s.isCollapsed && p?.contains(s.anchorNode) && p.contains(s.focusNode) ? s.toString().trim() : ''
    return x.length > 1 ? x : ''
  }
  let finger = null
  function onTouch(e) { // a swipe in the large picture turns the page
    const t = e.changedTouches[0]
    if (big < 0 || zoomed || !e.target.closest?.('.leaf')) { finger = null; return }
    if (e.type === 'touchstart') { finger = e.touches.length === 1 ? [t.clientX, t.clientY] : null; return }
    const by = finger ? [t.clientX - finger[0], t.clientY - finger[1]] : [0, 0]
    finger = null
    if (Math.abs(by[0]) < 48 || Math.abs(by[0]) < Math.abs(by[1]) * 1.5) return
    e.preventDefault()
    ACT.leaf(by[0] < 0 ? 1 : -1)
    draw()
  }
  function onKey(e) {
    if (!V) return
    acted = performance.now()
    if (e.key !== 'Enter' && e.key !== ' ') pressed = ['', 0] // a key in between: the next click on the same button is meant
    if (e.target.isContentEditable) {
      if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); endTyping(true) } // Enter alone makes a new line, as in every text box
      return
    }
    if (big >= 0 && !zoomed && ['ArrowLeft', 'ArrowRight'].includes(e.key)) ACT.leaf(e.key === 'ArrowLeft' ? -1 : 1)
    else if (big >= 0 && e.key === 'Tab') { // the page under it is covered: Tab stays in it
      const all = [...$('.viewer').querySelectorAll('button:not(:disabled)')], at = all.indexOf(document.activeElement)
      e.preventDefault()
      all[(at + (e.shiftKey ? -1 : 1) + all.length) % all.length].focus()
      return
    }
    else if (e.key === 'Enter' && !e.shiftKey && e.target.id === 'say') { e.preventDefault(); ACT.said() }
    else if (e.key === 'Enter' && !e.shiftKey && e.target.id === 'tell') { e.preventDefault(); ACT.told() }
    else if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('.para p')) { e.preventDefault(); e.target.click(); return }
    else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z' && !e.target.matches('input,textarea') && (e.shiftKey ? V.redo : V.undo) && !V.approved) { e.preventDefault(); ACT[e.shiftKey ? 'redo' : 'undo']() }
    else if (e.key === 'Tab' && isSheet()) { // the page under the sheet is covered: Tab stays in it
      const all = [...$('.doc').querySelectorAll('h2,button,a[href],[tabindex="0"]')], at = all.indexOf(document.activeElement)
      if (e.shiftKey ? at > 0 : at >= 0 && at < all.length - 1) return
      e.preventDefault()
      all[e.shiftKey ? all.length - 1 : 0].focus()
      return
    }
    else return
    draw()
  }
  const isLow = () => matchMedia('(max-height: 480px)').matches
  const isNarrow = () => getComputedStyle($('.beside')).display === 'contents'
  const isSheet = () => { const d = $('.panel.doc'); return !!d && getComputedStyle(d).position === 'fixed' }
  const isWriting = () => !!typing || [...h.root.querySelectorAll('input,textarea')].some((x) => BOX[x.id] && x.value.trim())
  function bar() { // on a phone the bar with Undo and Approve makes room for the keyboard, and stays away while his finger is on Send
    const on = document.activeElement, isIn = !!on && h.root.contains(on) && (on.matches('input,textarea') || on.isContentEditable)
    $('.write')?.classList.toggle('inbox', pressing || isIn)
  }
  function onPress(e) {
    clearTimeout(lifted)
    pressing = !!$('.write.inbox') && e.type === 'pointerdown'
    if (e.type !== 'pointerdown' && $('.write.inbox')) { pressing = true; lifted = setTimeout(() => { pressing = false; if (h && V) bar() }, 350) }
  }
  const onFocus = () => setTimeout(() => { if (h && V && $('.write')) bar() }, 0)
  function back() { // the browser's Back: a source or a page that is open closes, and the post stays
    if (big < 0 && !src) return
    const to = came
    if (big >= 0) big = -1
    else { src = null; if (!isNarrow()) sel = null }
    draw()
    ;(to && $(to) || $('#t-side h2') || h.root).focus({ preventScroll: true })
  }
  const isReading = () => !!src || big >= 0
  function escape() { // closes what is open here and nothing else. Begun words are kept
    const inBox = document.activeElement?.matches('#say') && $('#say').value.trim()
    if (big >= 0) { ACT.unlook(); draw(); $(aim)?.focus({ preventScroll: true }) }
    else if (peek) { ACT.peek(); $(aim)?.focus({ preventScroll: true }) }
    else if (sure) { sure = false; draw(); ($('#t-side h2') || h.root).focus({ preventScroll: true }) }
    else if (typing) endTyping(false) // the line says that his words are kept
    else if (inBox) $('#t-side h2').focus({ preventScroll: true })
    else if (telling || src || sel || noting || asking || picture) {
      const back = $(src ? came : '#p-' + sel) ? (src ? came : '#p-' + sel) : noting ? '[data-act="note"]' : asking ? '[data-act="ask"]' : picture ? '[data-act="picture"]' : ''
      telling = noting = asking = picture = false
      src = sel = null
      draw()
      ;(back && $(back) || $('#t-side h2') || h.root).focus({ preventScroll: true })
    }
  }
  function onBlur(e) { // a click elsewhere keeps what he typed
    if (typing && e.target.id === 'p-' + typing && !e.relatedTarget?.closest?.('.tools')) setTimeout(() => { if (typing) endTyping(true) }, 0)
  }

  const PRESSES = [['pointerdown', onPress], ['pointerup', onPress], ['pointercancel', onPress], ['focusin', onFocus], ['focusout', onFocus], ['touchstart', onTouch], ['touchend', onTouch]]
  function open(helpers, day) {
    close()
    h = helpers
    date = day
    const mine = ++turn
    h.root.innerHTML = '<p class="notice">Opening your post…</p>'
    h.root.addEventListener('click', onClick)
    h.root.addEventListener('keydown', onKey)
    h.root.addEventListener('focusout', onBlur)
    h.root.addEventListener('input', onInput)
    for (const [what, f] of PRESSES) h.root.addEventListener(what, f)
    addEventListener('scroll', onScroll, { passive: true })
    watch(mine)
    clock = setInterval(() => { if (V && !document.hidden) draw() }, 1000)
  }
  let clock = 0
  function close() {
    turn++
    clearInterval(clock)
    if (h) {
      h.root.removeEventListener('click', onClick)
      h.root.removeEventListener('keydown', onKey)
      h.root.removeEventListener('focusout', onBlur)
      h.root.removeEventListener('input', onInput)
      for (const [what, f] of PRESSES) h.root.removeEventListener(what, f)
      removeEventListener('scroll', onScroll)
    }
    way = ''
    V = sel = src = typing = null
    stands = wanted = ''
    shifted = { at: -1e6, was: [] }
    questioned = ''
    telling = noting = picture = lost = marks = asking = late = false
    nearly = other = going = hurry = showing = false
    cutOff = 0
    prior = part = null
    along = ''
    trouble = copied = heard = titled = faced = news = aim = came = noteWas = placed = theirs = went = left_ = ''
    sure = pressing = peek = false
    big = -1
    zoomed = null
    waits = 0
    moved = []
    high = []
    keys = {}
    fresh = new Set()
    docs = new Map()
    chain = Promise.resolve()
  }
  return { open, close, escape, back, isReading, whence }
})()
