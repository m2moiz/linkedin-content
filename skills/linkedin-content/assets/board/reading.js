/* The server owns the week, dates, stories and jobs. Navigation and unsaved form text are local. */
;(() => {
  'use strict'
  const $ = (q) => document.querySelector(q)
  const token = $('meta[name=board-token]').content
  const pageToken = $('meta[name=page-token]').content
  const esc = (v) =>
    String(v ?? '').replace(
      /[&<>"']/g,
      (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
    )
  const btn = (k, t, cl = '', attrs = '') =>
    '<button type="button" class="' + cl + '" data-do="' + esc(k) + '" ' + attrs + '>' + t + '</button>'
  const link = (k, t) => btn(k, t, 'link')
  const ext = (url, t) =>
    '<a target="_blank" rel="noopener noreferrer" href="' + esc(url) + '">' + esc(t) + ' ↗</a>'
  const flash = (x, c = 'notice') => '<div class="' + c + '">' + x + '</div>'
  const date = (v, fmt) => new Date(v + 'T12:00:00').toLocaleDateString('en-GB', fmt)
  const NAMES = { mon: 'Monday', tue: 'Tuesday', wed: 'Wednesday', thu: 'Thursday', fri: 'Friday', sat: 'Saturday', sun: 'Sunday' }
  const wd = (d) => date(d, { weekday: 'long' }),
    num = (d) => Number(d.slice(-2))
  const short = (d) => date(d, { weekday: 'short' }) + ' ' + num(d)
  const stamp = (d) => (d ? date(d, { day: 'numeric', month: 'short' }) : '')
  const when = (d) => wd(d) + ' ' + stamp(d)
  const fmt = { post: 'Post + image', carousel: 'Carousel', infographic: 'Infographic', text: 'Text only' }
  const apiUrl = (path) => path + (path.includes('?') ? '&' : '?') + 't=' + encodeURIComponent(token)
  const postUrl = (p) =>
    '/page/' + p.split('/').map(encodeURIComponent).join('/') + '?t=' + encodeURIComponent(pageToken)
  function urlOK(value) {
    try {
      return ['http:', 'https:'].includes(new URL(value).protocol)
    } catch {
      return false
    }
  }
  async function api(path, body) {
    const res = await fetch(
      apiUrl(path),
      body
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
        : { cache: 'no-store' },
    )
    if (res.status === 403) throw Error('This link is too old. Open your week again from your LinkedIn project in Claude.')
    const data = await res.json()
    if (!res.ok || data.ok === false) throw Error(data.why || 'This change was not saved. Try again.')
    return data
  }
  let state,
    week = 'this',
    mode = 'home',
    current = '',
    id = '',
    msg = '',
    back = 'home',
    saving = false,
    offline = false,
    slide = 0,
    seq = 0
  let visible = [],
    original = '',
    reviewKey = '',
    earlier = { posts: [], days: [] },
    past = 0,
    moved = null, // the move he just made, for the Undo beside the word that it happened
    outed = '', // the post he just marked as posted, the same way
    typo = null, // the posted post he is putting a word right in
    fixed = null, // the text as it was before that, for the Undo beside the word that it is saved
    ready = [] // what was finished while he was looking: it says so where its countdown stood
  // What he typed and has not sent. A reload or a closed tab does not lose it
  const KEPT = 'typed-in-the-week'
  class Typed extends Map {
    set(k, v) { super.set(k, v); return this.keep() }
    delete(k) { const had = super.delete(k); this.keep(); return had }
    keep() { try { localStorage.setItem(KEPT, JSON.stringify([...this].filter(([, v]) => v).slice(-20))) } catch { /* it still stays while the page is open */ } return this }
  }
  const buffers = new Typed((() => { try { return JSON.parse(localStorage.getItem(KEPT)) || [] } catch { return [] } })())
  const MOST = 3000 // what LinkedIn takes in one post
  const HOLIDAYS = { '01-01': 'New Year’s Day', '12-25': 'Christmas Day', '12-26': 'Boxing Day' }
  const day = (iso) => state.days.find((x) => x.date === iso)
  const selected = (d) => d.ideas.find((x) => x.state === 'picked')
  const here = () => day(current),
    idea = () => here()?.ideas.find((x) => x.id === id)
  const todayList = () => state.days.filter((x) => visible.includes(x.date))
  const ownWords = (x) => (x.hook || '') + (x.story ? '\n' + x.story : '')
  const ofBefore = (x) => x.own && /^Your post of /.test(x.from || '')
  const letter = (d, x) => {
    if (!x.own) return String.fromCharCode(65 + d.ideas.filter((a) => !a.own).indexOf(x))
    if (ofBefore(x)) return x.from
    const mine = d.ideas.filter(a => a.own && !ofBefore(a))
    return mine.length > 1 ? 'Your idea ' + (mine.indexOf(x) + 1) : 'Your idea'
  }
  const doing = (d) => state.jobs.find((j) => j.date === d.date && j.state !== 'failed')
  // Only work on this post holds it. New stories for the day keep the pick and the finished post.
  const working = (d) =>
    state.jobs.filter((j) => j.date === d.date && j.state !== 'failed' && ['write_drafts', 'page_says', 'fix_post'].includes(j.kind))
  const writing = (d) => working(d).length > 0
  const pictureOf = (d) => ({ carousel: 'carousel', infographic: 'infographic' })[(d?.idea || d && selected(d))?.format] || 'image'
  const jobName = (j) =>
    ({
      write_drafts: 'Preparing post',
      page_says: 'Updating post',
      fix_post: j.visual ? 'Claude is making the ' + pictureOf(day(j.date)) : j.only_check ? 'Claude is checking this post' : 'Claude is fixing this post',
      more_ideas: j.secs === undefined ? 'Refreshing stories' : 'Three stories',
      plan_week: 'Planning',
      change_idea: 'Updating story',
    })[j.kind] || 'Claude'
  // The name and headline come from brand.md. Without them the preview says whose post it is and no more.
  function byline(extra) {
    const name = state.author?.name || 'Your post'
    const initials = name.split(/\s+/).map((part) => part[0]).join('').slice(0, 2).toUpperCase()
    return (
      '<div class="flex"><div class="avatar" aria-hidden="true">' + esc(initials) + '</div><div><b>' + esc(name) +
      '</b><div class="fine">' + [state.author?.headline, extra].filter(Boolean).map(esc).join(' · ') + '</div></div></div>'
    )
  }
  const editedKey = (kind) =>
    kind === 'typo' ? 'typo|' + typo.date : [kind, current, kind === 'own' ? '' : id, kind === 'edit' ? reviewKey : ''].join('|')
  const action = (d, type, more = {}) => api('/action', { type, week: d.week, ...more })
  const pane = (title, body) =>
    '<div class="page spaced"><div>' +
    link('home', '‹ Week') +
    '</div><h2>' +
    esc(title) +
    '</h2>' +
    body +
    '</div>'
  const forms = (choices) => '<div class="actions">' + choices + '</div>'
  function advise(t) {
    $('#hint').innerHTML = flash(esc(t), 'warn')
  }
  const isWhole = (d) => d.review?.approved || d.status === 'posted' || d.status === 'ready' && !d.copy_problem && doing(d)?.kind !== 'page_says'
  function pageLink(d) { // the page of a draft shows an older text than the editor, so it is offered only when there is no editor
    return d.page && (isWhole(d) || !d.live)
      ? ext(
          postUrl(d.page),
          isWhole(d)
            ? 'See the post' + ({ post: ' with its image', carousel: ' with its carousel', infographic: ' with its infographic' }[(d.idea || selected(d))?.format] || ' on its own page')
            : 'Open written draft',
        )
      : ''
  }
  function digestLabel() {
    let r = state.radar
    if (!r.file) return 'Radar · No digest'
    const version = r.revision
    return 'Radar · ' + stamp(r.date) + (version ? ' · V' + version : '')
  }
  const radar = (label = digestLabel()) => (state.radar.file ? ext(apiUrl('/digest'), label) : '')
  const span = () =>
    (state.start.slice(0, 7) === state.end.slice(0, 7) ? num(state.start) : stamp(state.start)) + ' to ' + date(state.end, { month: 'long', day: 'numeric' })
  function header() {
    return (
      '<div class="between heading"><div><h1>Your LinkedIn week</h1><p class="meta">Today is ' +
      date(state.today, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).replace(
        ',',
        '',
      ) +
      (mode === 'earlier' ? '' : ' · ' + span()) + '</p></div><div class="seg">' +
      btn('earlier', 'Earlier', '', 'aria-pressed="' + (mode === 'earlier') + '"') +
      ['This week', 'Next week']
        .map((t, j) =>
          btn(
            'week:' + (j ? 'next' : 'this'),
            t,
            '',
            'aria-pressed="' + (mode !== 'earlier' && week === (j ? 'next' : 'this')) + '"',
          ),
        )
        .join('') +
      '</div></div>'
    )
  }
  function elapsedTime(started) {
    const minutes = Math.floor((Date.now() - started) / 60000)
    return minutes > 0 ? ' · ' + minutes + ' min' : ''
  }
  function jobLines(only = (j) => !j.date || visible.includes(j.date)) {
    // Several days in one line: every day counts down in its own column already.
    const looking = state.jobs.filter((j) => only(j) && j.secs !== undefined && j.state !== 'failed'),
      many = looking.length > 1 ? looking : []
    return (many.length ? flash('<div class="between job"><span><b>Stories for ' + (many.length > 3 ? many.length + ' days' : names(many.map((j) => wd(j.date)))) + '</b> · ' +
      esc(many.find((j) => j.step)?.step.replace(/^(Writing|Reading).*/, 'Claude is writing them').replace(/^Choosing.*/, 'Claude shares out the subjects') || 'Claude starts') +
      ' · <span data-jobs>all ready in ' + left(Math.max(...many.map((j) => j.secs))) + '</span></span>' + link('stopall', 'Stop all') + '</div>', 'notice') : '') + state.jobs
      .filter((j) => only(j) && !many.includes(j))
      .map((j) => {
        const label = (j.date ? short(j.date) + ' · ' : '') + jobName(j)
        const started = Date.parse(j.started_at || j.queued_at)
        const failure = j.state === 'failed',
          text = failure
            ? j.why || 'Stopped'
            : j.asking
              ? 'Claude needs your permission. Open Claude and answer the question there.'
              : j.step || (j.state === 'queued' ? 'Waiting for Claude' : j.kind === 'fix_post' ? 'Claude is reading your post' : 'Working')
        const own = !failure && !j.asking && j.secs !== undefined && !(day(j.date)?.ideas || []).some((x) => !x.own) // its column says the same, where he pressed the button
        return flash(
          '<div class="between job"><span><b>' +
            esc(label) +
            '</b> · ' +
            esc(text) +
            (!failure && j.secs !== undefined
              ? j.state === 'queued' ? '' : ' · <span data-job="' + j.id + '">ready in ' + left(j.secs) + '</span>'
              : !failure && Number.isFinite(started)
              ? '<span data-started="' + started + '">' + elapsedTime(started) + '</span>' : '') +
            '</span>' +
            (failure
              ? btn('retry:' + j.id, 'Try again')
              : link('cancel:' + j.id, j.state === 'queued' ? 'Cancel' : 'Stop')) +
            '</div>',
          failure || j.asking ? 'warn' : 'notice' + (own ? ' inlane' + (j.date === current ? ' today' : '') : ''),
        )
      })
      .join('')
  }
  const isStories = (j) => j.kind === 'more_ideas' && j.secs !== undefined && j.state !== 'failed'
  function readyLines() {
    const all = ready.filter((r) => day(r.date) && visible.includes(r.date)), stories = state.jobs.some(isStories) ? [] : all.filter((r) => !r.kind)
    const line = (text, button, r) => flash('<div class="between job"><span>' + text + '</span>' + button + '</div>', 'success done' + (r.lane ? ' inlane' + (r.date === current ? ' today' : '') : ''))
    return (stories.length > 1 ? line('<b>The stories for ' + (stories.length > 3 ? stories.length + ' days' : names(stories.map((r) => wd(r.date)))) + ' are ready.</b>', link('seen', 'Close'), {})
      : stories.map((r) => line('<b>' + esc(short(r.date)) + ' · Three stories are ready.</b>', link('day:' + r.date, 'See them'), r)).join('')) +
      all.filter((r) => r.kind).map((r) => line('<b>' + esc(short(r.date)) + ' · The ' + r.kind + ' is ready.</b>', link('review:' + r.date, 'Open post'), r)).join('')
  }
  function farLines() { // the other week is being prepared while he looks at this one
    const all = (state.other_jobs || []).filter(isStories), other = week === 'this' ? 'next' : 'this'
    if (all.length) return flash('<div class="between job"><span><b>Stories for ' + other + ' week</b> · ' + (all.length > 1 ? all.length + ' days' : wd(all[0].date)) + ' · <span data-far>ready in ' + left(Math.max(...all.map((j) => j.secs))) + '</span></span>' + link('week:' + other, 'See ' + other + ' week') + '</div>')
    return ready.some((r) => r.far) ? flash('<div class="between job"><span><b>The stories for ' + other + ' week are ready.</b></span>' + link('week:' + other, 'See ' + other + ' week') + '</div>', 'success done') : ''
  }
  function finished(old) { // the countdown is over and the thing is really there
    const over = (was, now) => (was || []).filter((j) => j.state !== 'failed' && !(now || []).some((n) => n.id === j.id))
    for (const j of over(old.jobs, state.jobs)) {
      const d = day(j.date), was = old.days.find((x) => x.date === j.date)
      if (!d || !was) continue
      if (isStories(j) && d.ideas.some((x) => !x.own && !was.ideas.some((y) => y.id === x.id && y.hook === x.hook))) ready.push({ date: j.date, lane: !was.ideas.some((x) => !x.own) })
      if (j.kind === 'fix_post' && j.visual && d.page && d.page !== was.page) ready.push({ date: j.date, kind: pictureOf(d) })
    }
    const far = (all) => (all || []).filter(isStories)
    if (!far(state.other_jobs).length && over(far(old.other_jobs), state.other_jobs).some((j) => !state.jobs.some((n) => n.id === j.id))) ready.push({ far: true })
  }
  const left = (s) => (s >= 90 ? 'about ' + Math.round(s / 60) + ' minutes' : s >= 15 ? 'about ' + Math.ceil(s / 10) * 10 + ' seconds' : 'a few seconds')
  const pulse = '<span class="pulse" aria-hidden="true"></span>'
  const tick = '<span class="tick" aria-hidden="true">✓</span>', isOut = '<span class="out" aria-hidden="true">✓</span>' // approved, and out on LinkedIn
  const dot = '<span class="dot" aria-hidden="true"></span>'
  const needLook = (n) => (n ? '<small class="twin">' + (n > 1 ? (['', '', 'Two', 'Three', 'Four', 'Five'][n] || n) + ' facts in it still need' : 'One fact in it still needs') + ' a look</small>' : '')
  const stillOpen = (d) => needLook(d.live.here ? d.live.late : 0) + (d.live.more ? '<small class="twin quiet">' + d.live.more + '</small>' : '')
  const unproven = (d) => (d.review?.missing || []).filter(([what]) => what.startsWith('“')).length // a post from before the editor
  const whereItIs = (d) => (d.status === 'posted' ? '<b class="picked">' + isOut + 'Posted' : isDone(d) || d.review?.approved ? '<b class="picked">' + tick + 'Approved' : unproven(d) ? '<b class="over">' + dot + 'Needs a look' : '<b class="picked">' + dot + 'Ready for you') + '</b>'
  function liveLine(d) {
    const w = d.live, what = [w.score && w.score + ' of 10', w.picture].filter(Boolean).join(' · '), marks = what ? ' <span class="fine">' + what + '</span>' : ''
    if (d.review?.approved) return '<b class="picked">' + tick + 'Approved</b>' + marks
    if (w.state === 'failed') return '<b class="over">Claude stopped</b>'
    if (w.state === 'stopped') return '<b>Stopped</b>'
    if (w.state === 'changing' && !w.away) return pulse + '<span>Claude is changing it</span>'
    if (w.checking) return pulse + '<span>Claude is checking it</span>'
    if (w.here) return '<b class="' + (w.late ? 'over' : 'picked') + '">' + dot + (w.lapsed ? 'Approve it again' : w.late ? 'Needs a look' : 'Ready for you') + '</b>' + marks
    if (w.away) return '<b class="over">Open Claude to continue</b>'
    return pulse + '<span data-week="' + d.date + '">Ready in ' + left(w.secs) + '</span>'
  }
  // A picked story opens in the editor, and so does a post that was finished before. What the editor cannot open keeps the review screen.
  const canWrite = (d) => !!d.live || (!d.read_only && !writing(d) && !selected(d)?.private_warning && (
    d.status === 'picked' && !d.post_dir ? !selected(d)?.unfinished && !state.agents_only : !!d.post_dir && !!d.review?.post && d.status !== 'posted'))
  // The card carries the story he picked until there is a text, and then the post's own first lines.
  const names = (all) => (all.length > 1 ? all.slice(0, -1).join(', ') + ' and ' + all[all.length - 1] : all[0])
  const mark = (is) => (is ? ' <span aria-hidden="true">✓</span><span class="unseen">, picked</span>' : '')
  const isDone = (d) => d.status === 'posted' || !!d.review?.approved
  const isReady = (d) => (d.live ? d.live.here && !d.live.checking && !['stopped', 'failed', 'changing'].includes(d.live.state) : !!d.review?.post && !d.review.busy)
  // The same signs as on the cards: a tick is approved, a dot waits for him, a ring is picked and not written yet
  const dayMark = (d) => (!selected(d) ? '' : isDone(d) ? ' <span class="mark' + (d.status === 'posted' ? ' out' : '') + '" aria-hidden="true">✓</span><span class="unseen">, ' + (d.status === 'posted' ? 'posted' : 'approved') + '</span>'
    : isReady(d) ? ' <span class="dot mark" aria-hidden="true"></span><span class="unseen">, ready for you</span>' : ' <span class="dot ring mark" aria-hidden="true"></span><span class="unseen">, picked</span>')
  const cut = (t) => (t.length > 46 ? t.slice(0, 45).replace(/\s+\S*$/, '') + '…' : t)
  const brief = (t) => (t.length > 170 ? t.slice(0, 168).replace(/\s+\S*$/, '') + '…' : t) // a dictated idea is one long first line
  const heading = (d, x) => (x.kept ? written(x, x.kept.post).hook : selected(d) === x && d.review?.post && (d.live?.here || d.post_dir && !d.live) ? d.review.post.split('\n\n')[0] : x.hook)
  function card(d, x) {
    const picked = selected(d) === x,
      label = x.own
        ? letter(d, x)
        : x.topic || (x.needs && !x.answer ? 'Needs your input' : fmt[x.format] || x.format) || 'Story ' + letter(d, x)
    if (picked && d.live)
      return btn('review:' + d.date, '<strong>' + esc(heading(d, x)) + '</strong><span class="going"><span class="now">' + liveLine(d) + '</span><span class="read">Open post ›</span></span>' + (d.live.told ? '<small class="twin">You told this in your post of ' + esc(d.live.told) + '</small>' : '') + stillOpen(d),
        'story ' + (d.live.away || d.live.state === 'failed' ? 'waits' : 'chosen'), 'aria-label="Open the post for ' + esc(when(d.date)) + ' · ' + esc(heading(d, x)) + '"')
    if (picked && d.review?.post && !d.review.busy)
      return btn('review:' + d.date, '<strong>' + esc(heading(d, x)) + '</strong><span class="going"><span class="now">' + whereItIs(d) + (d.review.score ? ' <span class="fine">' + d.review.score + ' of 10</span>' : '') + '</span><span class="read">Open post ›</span></span>' + (isDone(d) ? '' : needLook(unproven(d))), 'story chosen', 'aria-label="Open the post for ' + esc(when(d.date)) + ' · ' + esc(heading(d, x)) + '"')
    return btn(
      'read:' + d.date + ':' + x.id,
      '<strong>' +
        esc(heading(d, x)) +
        '</strong><span class="between"><span class="' +
        (picked || x.kept ? 'picked' : '') +
        '">' +
        (picked ? (d.status === 'posted' ? isOut + 'Posted' : '<span class="dot ring" aria-hidden="true"></span>Picked') : x.kept ? tick + 'Your post is kept' : esc(label)) +
        '</span><span class="read">Read ›</span></span>' + (x.told && !picked ? '<small class="twin">You told this in your post of ' + esc(x.told) + '</small>' : x.twin && !picked ? '<small class="twin">Same source as ' + (/\d/.test(x.twin) ? 'your post of ' + esc(x.twin) : esc(x.twin) + '’s post') + '</small>' : ''),
      'story' + (picked ? ' chosen' : ''),
      'aria-label="Read ' + esc(short(d.date) + ' ' + letter(d, x) + ' · ' + heading(d, x)) + '"',
    )
  }
  // Where a post that has not passed stands, in one line. The same line heads its review.
  function standing(review) {
    if (!review.checked) return 'Not checked yet.'
    return 'Scored ' + review.score + ' out of 10. ' + (review.score < 8 ? 'The target is 8.' : 'Something is still open.')
  }
  function column(d) {
    const picked = selected(d),
      closed = d.read_only || d.status === 'posted',
      job = working(d)[0],
      fresh = d.ideas.filter((x) => !x.own),
      own = d.ideas.filter((x) => x.own),
      first = picked ? [picked] : [], // what he picked leads its day
      moved = picked?.moved_from && (NAMES[picked.moved_from] === wd(d.date) ? 'another week' : NAMES[picked.moved_from])
    return (
      '<section class="lane ' +
      (current === d.date ? 'active ' : '') +
      (d.ideas.length === 3 ? 'three' : '') + (picked ? ' has' : '') +
      '" data-day="' +
      d.date +
      '"><div class="day"><div class="between"><h2>' +
      wd(d.date) +
      ' ' +
      num(d.date) +
      '</h2>' +
      (d.ideas.length > 1 ? link('compare:' + d.date, 'Compare') : '') +
      '</div><div class="label">' +
      esc(moved ? 'Moved from ' + moved : picked?.own ? 'Your own idea' : d.theme || (picked ? 'Your pick' : d.ideas.length ? 'Pick one' : 'No story yet')) +
      '</div>' + (!picked && d.went ? '<div class="label">Your post for this day is on ' + short(d.went) + ' now</div>' : '') + (HOLIDAYS[d.date.slice(5)] ? '<div class="label holiday">' + HOLIDAYS[d.date.slice(5)] + ', a public holiday</div>' : '') + '</div>' +
      first.map((x) => card(d, x)).join('') +
      (fresh.length
        ? fresh.filter((x) => x !== picked).map((x) => card(d, x)).join('')
        : doing(d) || d.preparation
          ? '<div class="notice between"><span>' + (doing(d)?.secs === undefined ? 'Waiting for stories…' : /^Open Claude/.test(doing(d).step) ? '<b class="over">' + esc(doing(d).step) + '</b>'
            : pulse + ' ' + esc(doing(d).step || 'Three stories') + ', <span data-job="' + doing(d).id + '">ready in ' + left(doing(d).secs) + '</span>') + '</span>' +
            (doing(d)?.secs !== undefined ? link('cancel:' + doing(d).id, 'Stop') : '') + '</div>'
          : closed || picked
            ? ''
            : btn('refresh:' + d.date, 'Get three stories')) +
      own.filter((x) => x !== picked).map((x) => card(d, x)).join('') +
      (closed ? '' : btn('own:' + d.date, buffers.get(['own', d.date, '', ''].join('|'))?.trim() ? 'Continue my own idea' : '+ My own idea', 'own')) +
      (fresh.length && !picked && !closed && !doing(d) ? link('refresh:' + d.date, 'Three other stories') : '') +
      (d.copy_problem && !d.review ? flash(esc(d.copy_problem), 'warn') : '') +
      (picked && job ? '<p class="fine">' + esc(jobName(job)) + '…</p>' : '') +
      (picked && !job && !closed && !d.live && d.review?.as_is && !d.review.approved
        ? '<p class="fine">' + standing(d.review) + '</p>'
        : '') +
      (picked
        ? '<div class="between">' +
          (d.live || d.review?.post && !d.review.busy ? '' : d.review ? btn('review:' + d.date, 'Open post') : pageLink(d) || link('review:' + d.date, 'Open post')) + // else his card is the way in

          (closed
            ? '<span class="fine">' + (d.status === 'posted' ? 'Posted' : 'Read only') + '</span>'
            : '<span class="flex apart">' + (job ? '' : link('move:' + d.date, 'Move')) + link('undo:' + d.date, 'Undo pick') + '</span>') +
          '</div>' +
          (d.review && pageLink(d) ? '<div class="fine">' + pageLink(d) + '</div>' : '')
        : '') +
      '</section>'
    )
  }
  const texts = () => todayList().filter((d) => selected(d) && d.review?.post && (!d.live || d.live.here))
  function all() { // his whole week, one post under the other, the way his followers get to read it
    return '<div class="between trail">' + link('home', '‹ Week') + '<b>' + (week === 'next' ? 'All posts of next week' : 'All posts of this week') + '</b></div><div class="all"><div class="between">' +
      btn('copyall', 'Copy all texts') + '<span class="fine">Each post is also a text file in your LinkedIn folder, under posts.</span></div>' +
      texts().map((d) => '<article class="box spaced"><div class="between"><b>' + when(d.date) + '</b><span class="flex"><span class="going"><span class="now">' +
        (d.live && !isDone(d) ? liveLine(d) : whereItIs(d)) + '</span></span>' +
        btn('review:' + d.date, 'Open post', '', 'aria-label="Open the post for ' + esc(when(d.date)) + '"') + '</span></div>' + copy(reviewCopy(d, selected(d))) + '</article>').join('') + '</div>'
  }
  function board() {
    const list = todayList(),
      picks = list.filter(selected),
      empty = list.every((d) => !d.ideas.length)
    let h =
      header() +
      '<div class="toolbar between"><div class="meta">' +
      (radar() || esc(digestLabel())) +
      '</div><div class="actions">' +
      (texts().length > 1 ? link('all', 'Read all posts') : '') +
      link('days', 'Choose days') +
      link('refresh', 'Refresh stories') +
      '</div></div>'
    if (state.latest && state.latest !== state.version)
      h += flash(
        'Version ' + esc(state.latest) + ' available. Finish your current work before updating in Claude.',
      )
    if (!state.radar.file)
      h += flash(
        '<b>No digest in LinkedIn / radar.</b> Check the folder or start with your own idea. ' +
          btn('reload', 'Check folder again'),
        'warn',
      )
    else if (state.radar.age_days > 10)
      h += flash(
        'The newest Radar is dated ' +
          stamp(state.radar.date) +
          '. Check the dates before using these stories. ' +
          radar('See the Radar'),
        'warn',
      )
    if (state.problems.length) h += flash(esc(state.problems.join(' ')), 'warn')
    if (offline)
      h += flash(
        'Connection lost. Your last saved stories are still readable. ' + btn('reload', 'Reconnect'),
        'warn gone',
      )
    h += jobLines() + readyLines() + farLines()
    const preparing = state.days.filter(d => d.preparation && !doing(d))
    for (const d of preparing) {
      h += flash('<div class="between job"><span><b>' + esc(short(d.date)) +
        ' · Preparing post</b> · ' + esc(d.preparation) + '</span></div>')
    }
    if (state.day_after && week === 'this')
      h += flash('<div class="between"><span><b>' + esc(short(state.day_after.date)) +
        ' · Approved.</b> Still here if you want to post it today.</span>' + btn('dayafter', 'Open post') + '</div>')
    const open = list.filter((d) => d.ideas.length && !selected(d) && !d.read_only && d.status !== 'posted').map((d) => wd(d.date)),
      due = picks.filter((d) => d.status !== 'posted' && !d.read_only && !d.review?.approved),
      stopped = due.filter((d) => ['stopped', 'failed'].includes(d.live?.state)),
      ready = due.filter((d) => !stopped.includes(d) && isReady(d)),
      changing = due.filter((d) => d.live?.state === 'changing'),
      checked = due.filter((d) => d.live?.checking),
      coming = due.filter((d) => !stopped.includes(d) && !ready.includes(d)),
      first = [...ready, ...stopped, ...coming][0],
      isToday = ready[0]?.date === state.today,
      many = (n) => ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six'][n] || n,
      waits = isToday ? 'Today’s post waits for your approval' + (ready.length > 1 ? ', and ' + many(ready.length - 1).toLowerCase() + (ready.length > 2 ? ' others do' : ' other does') + ' too.' : '.')
        : ready.length > 1 ? many(ready.length) + ' posts wait for your approval.' : 'One post waits for your approval.',
      without = list.filter((d) => !d.ideas.length && !selected(d) && !d.read_only && d.status !== 'posted'),
      bare = without.length > 0,
      coming_ = without.filter((d) => doing(d)?.secs !== undefined),
      none = without.filter((d) => !coming_.includes(d)),
      rest = (coming_.length ? ' New stories come for ' + names(coming_.map((d) => wd(d.date))) + '.' : '') + (none.length ? ' ' + names(none.map((d) => wd(d.date))) + (none.length > 1 ? ' have' : ' has') + ' no story yet.' : ''),
      halted = stopped.length ? ' ' + names(stopped.map((d) => wd(d.date))) + ' stopped.' : ''
    const off = state.days.filter((d) => d.rests && !list.includes(d)).map((d) => short(d.date) + ' is ' + holiday(d) + ', so it has no post.').join(' ') // a day left out is said, never just missing
    if (!empty && (open.length || picks.length))
      h +=
        '<div class="between notice"><div>' +
        (open.length && !ready.length
          ? '<b>Pick a story for ' + (open.length > 3 && open.length === list.length ? 'each day' : names(open)) + '.</b> Claude starts writing at once.' + halted
          : due.length
            ? '<b>' + (ready.length ? waits : bare ? 'Your next post is on its way.' : 'Every day has a story.') + '</b>' + halted +
              (coming.some((d) => d.live && !d.live.away && !changing.includes(d) && !checked.includes(d)) ? ' Claude is writing for ' + names(coming.filter((d) => d.live && !changing.includes(d) && !checked.includes(d)).map((d) => wd(d.date))) + '.' : '') +
              (checked.length ? ' Claude is checking ' + names(checked.map((d) => wd(d.date))) + '’s post.' : '') +
              (changing.length ? ' Claude is changing ' + names(changing.map((d) => wd(d.date))) + '’s post.' : '') + (open.length ? ' ' + names(open) + (open.length > 1 ? ' still need' : ' still needs') + ' a story.' : '') + (ready.length ? rest : '')
            : picks.every((d) => d.status === 'posted' || d.read_only)
              ? '<b>' + (picks.length > 1 ? 'These posts are' : 'This post is') + ' out.</b> Nothing waits for you.'
              : '<b>' + (picks.length > 1 ? (bare ? 'These posts are approved.' : 'Every post is approved.') : 'This post is approved.') + '</b> ' + (bare ? rest.trim() : 'Open one to copy it.')) +
        '</div><span class="flex">' + (first && (ready.length || !open.length) ? btn('review:' + first.date, 'Open ' + (isToday ? 'today' : wd(first.date)) + '’s post', 'primary') : '') +
        (open.length ? btn('best', 'Let Claude pick' + (ready.length ? (open.length > 1 ? ' stories' : ' a story') : '')) : '') + '</span></div>'
    if (msg) h += flash(moved || outed ? '<div class="between"><span>' + esc(msg) + '</span>' + link(moved ? 'unmove' : 'notposted:' + outed, 'Undo') + '</div>' : esc(msg), 'success')
    if (empty && !state.jobs.length && !preparing.length)
      h +=
        '<div class="empty spaced"><h2>No stories for ' + (week === 'next' ? 'next week' : 'these days') + ' yet</h2><p>Claude finds three for each day in your Radar and your facts. You read them and pick one a day.</p><p class="fine">' +
        list.map(d => short(d.date)).join(' · ') + '. ' + (off ? off + ' ' : '') + link('days', 'Change the days') + '</p>' +
        forms(btn('plan', 'Get the stories', 'primary') + btn('own:' + current, 'My own idea')) +
        '</div>'
    else
      h +=
        '<div class="tabdays">' +
        list
          .map((d) =>
            btn(
              'day:' + d.date,
              short(d.date) + dayMark(d),
              '',
              'aria-pressed="' + (current === d.date) + '"',
            ),
          )
          .join('') +
        '</div><div class="board">' +
        list.map(column).join('') +
        '</div>'
    return (
      h +
      '<div class="between pad fine"><span>' +
      (off && !empty ? off + ' ' + link('days', 'Change the days') : 'You can change every pick at any time.') +
      '</span><span class="flex">' +
      link('saved', 'Saved stories') +
      '</span>' +
      '</div>'
    )
  }
  function copy(x) {
    let body = x.story || [x.why, x.why_now, x.you_add].filter(Boolean).join('\n\n')
    return (
      '<div class="copy"><h2>' +
      esc(x.hook) +
      '</h2>' +
      body
        .split('\n\n')
        .map((s) => '<p>' + esc(s) + '</p>')
        .join('') +
      '</div>'
    )
  }
  function citation(x) {
    const from = /^(facts\.md|your own facts)$/i.test(x.from || '') ? 'Your facts file' : x.from
    const label = [from && from.charAt(0).toUpperCase() + from.slice(1), stamp(x.source_date)].filter(Boolean).join(' · ') || 'Source not recorded'
    return urlOK(x.source_url) ? ext(x.source_url, label) : esc(label)
  }
  const ORDER = /^(Check|Confirm|Verify|Make sure|Use only|Drop this|Skip this|(Do not|Don['’]t) (post|use|quote|publish|name))\b|\b(for you to confirm|until you confirm|if you posted|did not run)\b/
  const sentences = (t) => t.match(/[^.!?]+(?:[.!?]+(?=\s|$)["”’)]*|[.!?]+(?=\S)|$)+\s*/g) || [t]
  const told = (t) => sentences(t || '').filter((s) => !ORDER.test(s.trim())).join('').trim() // what he should know, not what somebody should do
  function place(x) { // the words of the Radar or of his facts it stands on
    const said = told(String(x.locator || '').replace(/^[A-Z]\d* · /, '').replace(/(?: · (?:Text|Image|Carousel|Infographic|\d+(?:[.,]\d+)?))+$/, '').replace(/\s*Post idea\b[^:]{0,30}:[\s\S]*$/, ''))
    if (!said) return ''
    return esc(window.Together.whence(said) + (x.locator.length > 150 && !/[.!?"”)]$/.test(said) ? '…' : ''))
  }
  function digestSource(x) {
    const radar = state.radar
    if (!x.digest_ref) return ''
    if (!radar.file || x.digest_ref !== radar.file) return '<p class="fine">' + esc(x.digest_ref) + '</p>'
    const query = new URLSearchParams({ file: radar.file, revision: radar.revision || 0 })
    const label = stamp(radar.date) + ' Radar' + (radar.revision ? ' V' + radar.revision : '')
    return '<p>' + ext(apiUrl('/digest?' + query), label) + (place(x) ? ' · ' + place(x) : '') + '</p>'
  }
  function evidence(x) {
    return (
      '<h3>Where this came from</h3><p>' +
      citation(x) +
      '</p>' +
      digestSource(x) +
      (x.digest_ref !== state.radar.file && place(x) ? '<p>' + place(x) + '</p>' : '') +
      (told(x.why) && x.story ? '<p class="fine">' + esc(told(x.why)) + '</p>' : '') +
      (told(x.why_now) && x.story ? '<p class="fine">' + esc(told(x.why_now)) + '</p>' : '') +
      (x.digest_ref && x.digest_ref === state.radar.file || !state.radar.file ? '' : '<p>' + radar('See the Radar') + '</p>')
    )
  }
  function choose(x) {
    let d = here()
    if (selected(d) === x) return btn('review:' + current, 'Open post', 'primary')
    if (d.read_only || d.status === 'posted') return ''
    return btn('pick:' + x.id, x.kept ? 'Use this post again' : selected(d) ? 'Pick this instead' : 'Pick for ' + wd(current), 'primary') +
      (x.told ? '<span class="twin">You told this in your post of ' + esc(x.told) + '.</span>' : '') +
      (x.twin ? '<span class="twin">' + esc(x.twin) + '’s post stands on the same source.</span>' : '') +
      (x.kept || selected(d) || x.private_warning || x.unfinished || state.agents_only ? '' : '<span class="fine">' + (x.own && x.story && x.from_notes !== 'yes' ? 'Your text stays as it is. Claude checks it and scores it.' : 'Claude starts writing at once.') + '</span>')
  }
  function ask(x) {
    if (here().read_only || here().status === 'posted') return ''
    if (x.private_warning) return flash('Radar marks part of this story as private. Remove that passage or choose another story.', 'warn')
    if (!x.needs && x.optional_note && !x.answer)
      return '<details><summary>Optional detail</summary><p>' + esc(x.optional_note) +
        '</p><label for="answer">Add a detail or continue as written</label><textarea id="answer" maxlength="2000">' +
        esc(buffers.get(editedKey('answer'))) + '</textarea>' + btn('answer', 'Save answer') + '</details>'
    if (!x.needs || x.answer) return x.answer ? flash('Your answer · ' + esc(x.answer), 'success') : ''
    return flash(
      '<label for="answer">' +
        esc(x.needs) +
        '</label><textarea id="answer" maxlength="2000">' +
        esc(buffers.get(editedKey('answer'))) +
        '</textarea>' +
        btn('answer', 'Save answer'),
      'warn',
    )
  }
  function reader() {
    const d = here(),
      x = idea(),
      items = d.ideas,
      idx = items.indexOf(x),
      n = items.length,
      lock = d.read_only || d.status === 'posted' || writing(d)
    const open = (j) => 'read:' + current + ':' + items[(j + n) % n].id
    const label = x.kept ? 'Your post, as you left it' : ofBefore(x) ? x.from : x.own ? 'Your idea' : !x.story ? 'Story outline' : 'Story ' + letter(d, x)
    return (
      '<div class="reader"><div class="between trail">' +
      link('home', '‹ Week') +
      '<b>' +
      when(current) +
      '</b>' +
      link('compare:' + current, 'Compare all') +
      '</div>' +
      '<div class="between"><div class="seg">' +
      items
        .map((y, j) =>
          btn(
            open(j),
            letter(d, y) + mark(selected(d) === y),
            '',
            'aria-pressed="' + (x === y) + '"',
          ),
        )
        .join('') +
      '</div>' +
      (n > 1
        ? '<div class="nextline">' +
          link(open(idx - 1), '‹ Previous') +
          link(open(idx + 1), 'Next story ›') +
          '</div>'
        : '') +
      '</div>' +
      (msg ? flash(esc(msg), 'success') : '') +
      '<div class="reading"><article class="spaced"><div class="no">' +
      label +
      (x.topic ? ' · ' + esc(x.topic) : '') +
      '</div>' +
      copy(x.kept ? written(x, x.kept.post, x.kept.comment) : x) +
      (!lock && !x.story && !x.own && (!x.needs || x.answer)
        ? flash(
            'This older idea has no draft yet. ' +
              link('expand', selected(d) === x ? 'Write this story' : 'Write this story without picking it'),
            'warn',
          )
        : '') +
      ask(x) +
      (selected(d) === x ? pageLink(d) : '') +
      '<div class="actions decide">' + choose(x) + '</div>' +
      (lock ? '' : forms(link('edit', 'Edit text') + link('own:' + current, 'My own idea'))) +
      '</article>' +
      '<aside>' +
      evidence(x) +
      (x.hook_reason || x.you_add ? '<hr><h3>Hook</h3><p>' + esc(x.hook_reason || x.you_add) + '</p>' : '') +
      (x.alt_hook && x.alt_hook !== x.hook && !lock
        ? '<details><summary>Try another hook</summary><p>' +
          esc(x.alt_hook) +
          '</p>' +
          btn('hook', 'Use this hook') +
          '</details>'
        : '') +
      (lock
        ? ''
        : '<hr><details ' +
          (x.private_note ? 'open' : '') +
          '><summary>A note for Claude</summary><label class="fine" for="note">What should change in this draft?</label><textarea id="note" maxlength="2000">' +
          esc(buffers.get(editedKey('note')) ?? x.private_note) +
          '</textarea>' +
          btn('note', 'Save note') +
          '</details>') +
      '</aside></div></div>'
    )
  }
  function compare() {
    const d = here()
    return (
      '<div class="between trail">' +
      link('home', '‹ Week') +
      '<h2>' +
      when(current) +
      '</h2>' +
      link('own:' + current, '+ My own idea') +
      '</div><div class="quick-read flex">' +
      d.ideas.map(x => btn('jump:' + current + ':' + x.id, 'Read ' + letter(d,x))).join('') +
      '</div><div class="columns">' +
      d.ideas
        .map(
          (x) =>
            '<article class="box spaced"><div class="between"><span class="no">' +
            letter(d, x) +
            (selected(d) === x ? ' · Picked' : '') +
            '</span>' +
            link('read:' + current + ':' + x.id, 'Read ›') +
            '</div>' +
            copy(x.kept ? written(x, x.kept.post) : selected(d) === x && (d.live?.here || !d.live && d.post_dir) ? written(x, d.review?.post) : x) +
            '<p class="fine">' +
            citation(x) +
            '</p>' +
            (!x.story && !x.own ? flash('Outline only. Open to request a draft.', 'warn') : '') +
            (x.needs && !x.answer ? flash(esc(x.needs), 'warn') : '') +
            choose(x) +
            '</article>',
        )
        .join('') +
      '</div>'
    )
  }
  function written(x, post, comment) {
    if (!post) return x
    const hook = x.hook && post.startsWith(x.hook) ? x.hook : post.split('\n')[0]
    return { ...x, hook, story: post.slice(hook.length).trim(), first_comment: comment }
  }
  const reviewCopy = (d, x) => written(x, d.review?.post, d.review?.comment)
  function decisionView(d, x, tags) {
    const review = d.review || {}
    const job = working(d)[0]
    const closed = d.read_only || d.status === 'posted'
    const ready = !!review.revision && !closed && !job
    const open = !!review.as_is && !closed && !job
    const approved = (ready || open) && review.approved
    const text = reviewCopy(d, x)
    const visual = x.format && x.format !== 'text' && d.page
    const missing = review.checked ? review.missing || [] : []
    const question = review.question
      ? '<p>There is still an open note in square brackets in this post. Fill it in before you post it.</p>' : ''
    const title = approved ? (open ? 'Approved by you' : 'Approved')
      : job ? jobName(job) + '…'
        : ready ? 'Ready for your approval'
          : closed ? (d.status === 'posted' ? 'Posted' : 'Read only')
            : x.private_warning ? 'One passage is private'
              : standing(review).replace(/yet\.$/, 'yet')
    const canPrepare = !x.unfinished && !x.private_warning && (!x.needs || x.answer)
    let decision = ''
    if (approved)
      decision = '<p>' + (ready ? 'Saved for this version. ' : review.checked ? 'You approved it at ' + review.score + '. '
        : 'You approved it without a check. ') + 'You decide when to post.</p>' + question + btn('copy', 'Copy post', 'primary') +
        (text.first_comment ? btn('copycomment', 'Copy first comment') : '') + link('revoke', 'Undo approval')
    else if (job)
      decision = '<p>' + (job.asking ? 'Claude needs your permission. Open Claude and answer the question there. ' : '') + 'You can keep working on other days.</p>' +
        btn('cancel:' + job.id, 'Stop')
    else if (ready)
      decision = '<p>Approval saves this version. Nothing gets posted.</p>' + btn('approve', 'Approve', 'primary')
    else if (d.status === 'posted' && text.story)
      decision = '<p>This is the text of your post.</p>' + btn('copyposted', 'Copy post') + (d.read_only || !d.post_dir ? '' : btn('typo', 'Correct a typo')) + link('notposted', 'I did not post it after all')
    else if (x.private_warning)
      decision = '<p>Radar marks part of this story as private. Remove that passage or choose another story.</p>'
    else if (open) {
      const check = d.post_dir ? 'fix' : canPrepare ? 'prepare' : ''
      decision = (missing.length
        ? '<p><b>What is missing</b></p><ul class="miss">' + missing.map(([what, why]) =>
            '<li>' + esc(what) + '<br><span class="fine">' + esc(why) + '</span></li>').join('') + '</ul>'
        : '<p>' + (review.checked ? 'The checks have not all passed on this version.'
            : x.author_edit && !d.post_dir ? 'Your change is saved.'
              : x.own && !d.post_dir ? 'These are your own words.' : 'This text changed after the last check.') +
          (check ? ' Claude can check it, or you can approve it as it is.' : ' You can approve it as it is.') + '</p>') + question +
        (check ? btn(check, missing.length ? 'Ask Claude to fix this' : 'Check this version', 'primary') : '') +
        btn('asitis', 'Approve as it is')
    }
    const why = x.why || x.why_now || x.you_add || x.locator || d.theme || x.from
    return (
      '<div class="between trail">' + link('home', '‹ Week') + '<b>Review · ' + when(current) +
      '</b></div><div class="flex">' +
      tags.map(n => btn('review:' + n.date, short(n.date), '', 'aria-pressed="' + (current === n.date) + '"')).join('') +
      '</div>' + jobLines((j) => j.date === current && j.state === 'failed') + saved() +
      '<div class="reading"><article class="box spaced">' + byline(fmt[x.format] || 'Text only') +
      copy(text) +
      (!d.post_dir && x.needs && !x.answer ? ask(x) : '') +
      (visual ? '<p>' + ext(postUrl(d.page), 'View post and visual') + '</p>' : '') +
      (text.first_comment ? '<div class="mail"><b>First comment</b><p>' + esc(text.first_comment) + '</p></div>' : '') +
      '</article><aside class="spaced decision"><h3>' + title + '</h3>' + decision +
      btn('compare:' + current, 'See alternatives') +
      (closed ? '' : btn('edit', 'Change something') + btn('own:' + current, 'Use my own idea')) +
      (!d.post_dir && !closed && !job ? '<details><summary>Add a visual</summary>' + formats(x) + '</details>' : '') +
      '<details><summary>Why this post?</summary><p>' + esc(why || 'You chose this story.') + '</p>' +
      (d.page ? '<p>' + pageLink(d) + '</p>' : '') +
      (d.copy_problem && !open && !job ? flash(esc(d.copy_problem), 'warn') : '') + '</details></aside></div>'
    )
  }
  function formats(x) {
    const now = fmt[x.format] ? x.format : x.own || x.author_edit ? 'text' : 'post'
    return (
      '<label for="format">Visual format</label><select style="width:100%" id="format">' +
      Object.entries(fmt)
        .map(([v, t]) => '<option value="' + v + '" ' + (v === now ? 'selected' : '') + '>' + t + '</option>')
        .join('') +
      '</select>'
    )
  }
  async function reviewAction(d, action) {
    try {
      return await api('/review', { week, date: d.date, revision: d.review.revision || d.review.as_is, action })
    } catch (error) {
      await load()
      show(selected(here())?.id === id ? 'review' : 'home')
      throw error
    }
  }
  async function copyText(value, key) {
    try {
      await navigator.clipboard.writeText(value)
      $('[data-do=' + key + ']').textContent = 'Copied'
    } catch {
      $('#hint').innerHTML = '<label for="clip">Select and copy your text</label><textarea id="clip">' +
        esc(value) + '</textarea>'
      $('#clip').select()
    }
  }
  function review() {
    const d = here(),
      x = idea(),
      tags = todayList().filter(selected),
      f = fmt[x.format] ? x.format : 'post'
    if (d.review) return decisionView(d, x, tags)
    const visual = (f === 'text' ? '' : x.visual_brief || '')
      .split('|')
      .map((s) => s.trim())
      .filter(Boolean)
    slide = slide % Math.max(1, visual.length)
    const mock = visual.length
      ? '<div class="visual"><i>Visual outline · ' +
        fmt[f] +
        '</i>' +
        (f === 'infographic'
          ? '<ol>' + visual.map((t) => '<li>' + esc(t) + '</li>').join('') + '</ol>'
          : '<b>' + esc(f === 'carousel' ? visual[slide] : visual.at(-1)) + '</b>') +
        '<div class="visfoot">' + esc(state.author?.name || '') +
        (f === 'carousel' ? ' · ' + (slide + 1) + ' / ' + visual.length : '') +
        '</div></div>'
      : ''
    const openQuestion = x.unfinished || x.private_warning
    const canPrepare =
      !openQuestion && d.status === 'picked' && (!x.needs || x.answer) && !doing(d) && !d.read_only
    return (
      '<div class="between trail">' +
      link('home', '‹ Week') +
      '<b>Review · ' +
      when(current) +
      '</b>' +
      link('compare:' + current, 'Other stories') +
      '</div><div class="flex">' +
      tags
        .map((n) => btn('review:' + n.date, short(n.date), '', 'aria-pressed="' + (current === n.date) + '"'))
        .join('') +
      '</div>' +
      jobLines() +
      '<div class="reading"><article class="box spaced">' + byline('Draft preview') +
      copy(x) +
      ask(x) +
      mock +
      (visual.length > 1 && f === 'carousel'
        ? '<div class="between">' +
          link('prevslide', '‹ Previous slide') +
          link('nextslide', 'Next slide ›') +
          '</div>'
        : '') +
      (x.first_comment
        ? '<div class="mail"><b>First comment</b><p>' + esc(x.first_comment) + '</p></div>'
        : '') +
      '</article>' +
      '<aside class="spaced"><h3>Review draft</h3>' +
      (d.page
        ? '<p>' + pageLink(d) + '</p><p>Open the written version to see the review and the actual visual.</p>'
        : '<p>The final checks and visual run when you prepare the post.</p>') +
      (d.status === 'posted' || d.read_only || writing(d)
        ? '<p>Read only</p>'
        : '<label for="format">Visual format</label><select style="width:100%" id="format">' +
          Object.entries(fmt)
            .map(
              ([v, t]) => '<option value="' + v + '" ' + (v === f ? 'selected' : '') + '>' + t + '</option>',
            )
            .join('') +
          '</select>' +
          forms(btn('edit', 'Edit text') + link('read:' + current + ':' + id, 'Hook and notes'))) +
      (canPrepare ? btn('prepare', 'Prepare this post', 'primary') : '') +
      evidence(x) +
      (x.private_note ? '<p><b>Your private note</b><br>' + esc(x.private_note) + '</p>' : '') +
      '<details><summary>What still needs checking?</summary><p>The critic reads the opening, story and visual. The fact checker verifies each claim. An edit reopens the review.</p></details>' +
      (d.note ? flash(esc(d.note), 'warn') : '') +
      (d.copy_problem ? flash(esc(d.copy_problem), 'warn') : '') +
      (x.unfinished
        ? flash('Resolve the question in the draft before copying or preparing it.', 'warn')
        : '') +
      (d.post_dir ? '' : openQuestion || d.copy_problem || (x.needs && !x.answer) || !x.story
        ? '<p class="fine">Complete the draft before copying.</p>'
        : btn('copy', 'Copy draft text')) +
      '</aside></div>'
    )
  }
  function dates() {
    const refresh = mode === 'refresh',
      ns = state.days,
      full = !refresh && ns.every((d) => selected(d)),
      over = pastDays(),
      wish = (label) => '<label for="wish" class="above">' + label + '</label><input id="wish" type="text" maxlength="500" placeholder="For example: more about people">'
    if (refresh && onlyDay)
      return pane('Three other stories for ' + wd(onlyDay),
        '<p>The three you see now move to Saved stories. Your own ideas stay.</p>' + wish('What should be different? You can leave this empty.') +
        forms(btn('apply', 'Get three stories', 'primary') + btn('home', 'Cancel')))
    return pane(
      refresh ? 'New stories from your Radar' : 'Which days do you want to see?',
      (refresh
        ? '<p>' +
          esc(digestLabel()) +
          '. Your picks, changes and own ideas stay. Older suggestions move to Saved stories.</p>'
        : '<p>' + (full ? 'Every day that is left has your post, so all of them stay in sight.' : 'Days you hide are not deleted. A day that has your post stays in sight.') + over + '</p>') +
        '<div>' +
        ns
          .map(
            (d) =>
              '<label class="check"><input type="checkbox" value="' +
              d.date +
              '" ' +
              (visible.includes(d.date) && !(refresh && selected(d)) ? 'checked' : '') +
              ((refresh ? d.status === 'posted' || doing(d) || d.read_only : selected(d)) ? ' disabled' : '') +
              '><span>' +
              when(d.date) +
              (HOLIDAYS[d.date.slice(5)] ? ' · <span class="holiday">' + HOLIDAYS[d.date.slice(5)] + '</span>' : d.theme ? ' · ' + esc(d.theme) : '') +
              (selected(d) ? (refresh ? ' · keeps its post' : ' · has your post') : '') +
              '</span></label>',
          )
          .join('') +
        '</div>' +
        (refresh ? wish('What should be different? You can leave this empty.') : '') +
        forms(
          full ? btn('home', 'Back to the week', 'primary') : btn('apply', refresh ? 'Get three stories a day' : 'Show selected days', 'primary') +
            btn('home', 'Cancel'),
        ),
    )
  }
  const pastDays = () => (week === 'this' && state.start < state.today ? ' The days before ' + wd(state.today) + ' are over, so they are not in the list.' : '')
  const taken = (on) => (selected(day(on)) ? wd(on) + ' has a post, and a day holds one. Choose a free day here, or decide after you saved which of the two stays.' : '') // before he types, not after
  function other() {
    const d = here(),
      x = idea()
    if (mode === 'own' || mode === 'edit') {
      const own = mode === 'own'
      return pane(
        (own ? 'My idea for ' : 'Edit my draft for ') + wd(current),
        (own ? '<div class="flex"><label for="idea-date">Date</label><select id="idea-date">' +
          state.days.filter(n => n.status !== 'posted' && !n.read_only).map(n =>
            '<option value="' + n.date + '"' + (current === n.date ? ' selected' : '') + '>' + when(n.date) + '</option>').join('') +
          '</select></div>' + (pastDays() ? '<p class="fine">' + pastDays().trim() + '</p>' : '') + '<p class="fine" id="taken">' + taken(current) + '</p>' : '') + '<label for="text">' +
          (own
            ? 'A few notes are enough. Or paste a whole post.'
            : 'Your first line is the hook. The original stays in Saved stories.') +
          '</label><textarea id="text" rows="10" placeholder="I want to write about…">' +
          esc(buffers.get(editedKey(mode)) ?? (own ? '' : ownWords(x))) +
          '</textarea><p class="fine count" id="count" role="status"></p>' +
          (!own && writing(d) ? '<p>Claude is working on this post. Saving your change stops that work.</p>' : '') +
          (own
            ? forms(btn('save:yes', 'Claude writes the post from this', 'primary') + btn('save:no', 'This is my post, only check it') + btn('back', 'Cancel')) +
              '<p class="fine">Your own post stays word for word. Claude checks the facts and scores it.</p>'
            : forms(btn('save', 'Save my changes', 'primary') + btn('back', 'Cancel'))),
      )
    }
    if (mode === 'typo')
      return pane(
        'Correct a typo',
        '<label for="text">Your post of ' + when(typo.date) + ', as you put it on LinkedIn. It stays marked as posted.</label><textarea id="text" rows="14">' + esc(buffers.get(editedKey('typo')) ?? typo.text) +
          '</textarea><p class="fine count" id="count" role="status"></p>' + forms(btn('savetypo', 'Save', 'primary') + btn('untyped', 'Cancel')) +
          '<p class="fine">This changes your copy here. Change the word on LinkedIn too: open the post there and choose Edit post.</p>',
      )
    if (mode === 'confirm')
      return pane(
        'Change your pick for ' + wd(current) + '?',
        '<p>A day holds one post. Your current pick stays in this week' + (d.post_dir ? ' with its post' : '') +
          ': pick it again to get it back, or move it to another day first and keep both.</p><div class="box spaced"><p class="fine">Now' + (d.post_dir || d.live?.here ? ', with your post' : '') + '</p><h3>' +
          esc(brief(heading(d, selected(d)))) +
          '</h3><p class="fine">New' + (x.kept ? ', your post as you left it' : '') + '</p><h3>' +
          esc(brief(heading(d, x))) +
          '</h3></div>' +
          (writing(d) ? '<p>Claude is working on your current pick. Changing it stops that work.</p>' : '') +
          forms(btn('replace', 'Change my pick', 'primary') + (writing(d) && !d.live ? '' : btn('move:' + d.date, 'Move the current one')) + btn('home', 'Keep current pick')),
      )
    if (mode === 'all') return all()
    if (mode === 'saved') {
      let old = state.past
        .map(
          (p) =>
            '<article class="box spaced"><b>' +
            when(p.date) +
            ' · Earlier this week</b>' +
            copy(written(selected(p) || { hook: 'Saved draft' }, p.post, p.comment)) +
            pageLink(p) +
            '</article>',
        )
        .join('')
      old += state.history
        .map(
          (a, j) =>
            '<article class="box spaced"><b>' +
            when(a.date) +
            ' · ' +
            esc(a.label || 'Earlier suggestion') +
            '</b>' +
            copy(written(a.idea, a.post, a.comment)) +
            pageLink(a) +
            (day(a.date) ? btn('restore:' + j, 'Restore this version') : '') +
            '</article>',
        )
        .join('')
      return pane(
        'Saved stories',
        old || '<p>Earlier picks and edits will appear here. All stories for each day stay in the week.</p>',
      )
    }
    if (mode === 'move') {
      const sources = todayList().filter(n => selected(n) && n.status !== 'posted' && !writing(n) && !n.read_only)
      const from = sources.find(n => n.date === current) || sources[0], targets = from ? destinations(from.date) : ''
      return pane(
        'Move a post to another day',
        (targets ? '<p>On a free day it just moves. If the day has a post, the two change places.</p><div class="fields"><div><label for="src">Which post</label><select id="src">' +
          sources.map(n => '<option value="' + n.date + '"' + (n === from ? ' selected' : '') + '>' + short(n.date) + ' · ' + esc(cut(heading(n, selected(n)))) + '</option>').join('') +
          '</select></div><div><label for="dst">To</label><select id="dst">' + targets + '</select></div></div>' +
          forms(btn('moveit', moving(bestDay(from.date)), 'primary') + btn('home', 'Cancel')) : '<p>There is no other day it can go to.</p>' + forms(btn('home', 'Back to the week'))),
      )
    }
  }
  const oldState = (x) => (x.posted ? 'Posted' : (x.approved ? 'Approved' : x.question ? 'Has an open note' : 'Written') + ', not marked as posted')
  const oldCopy = (x) => written({ hook: '' }, x.post, x.comment)
  function earlierList() {
    return (
      header() +
      '<div class="toolbar between"><div class="meta"><span>Every post you have written, newest first' + (earlier.posts.length ? '. ' + (earlier.posts.filter((x) => x.posted).length || 'None') + ' of ' + earlier.posts.length + ' marked as posted.' : '') + '</span></div></div>' +
      (earlier.posts.length
        ? '<div class="spaced">' + earlier.posts.map((x, j) =>
            btn('old:' + j, '<span class="no">' + esc(date(x.date, { weekday: 'short' }) + ' ' + stamp(x.date)) + '</span><strong>' +
              esc(oldCopy(x).hook) + '</strong><span class="between"><span class="' + (x.approved && !x.posted ? 'picked' : '') + '">' +
              oldState(x) + '</span><span class="read">Open ›</span></span>', 'story')).join('') + '</div>'
        : '<div class="empty spaced"><h2>No earlier posts yet</h2><p>A post moves here when its day has passed.</p></div>')
    )
  }
  const saved = () => (msg ? flash(fixed ? '<div class="between"><span>' + esc(msg) + '</span>' + link('untypo', 'Undo') + '</div>' : esc(msg), 'success') : '')
  function oldPost() {
    const x = earlier.posts[past]
    return (
      '<div class="between trail">' + link('earlier', '‹ Earlier posts') + '<b>' + when(x.date) + '</b></div>' + saved() +
      '<div class="reading"><article class="box spaced">' + byline('') + copy(oldCopy(x)) +
      (x.page ? '<p>' + ext(postUrl(x.page), 'Open the full page') + '</p>' : '') +
      (x.comment ? '<div class="mail"><b>First comment</b><p>' + esc(x.comment) + '</p></div>' : '') +
      '</article><aside class="spaced decision"><h3>' + (x.posted ? 'Posted' : x.approved ? 'Approved' : 'Earlier post') + '</h3><p>' +
      (x.question ? 'There is still an open note in square brackets in this post. Use it on another day to fill it in, or fill it in after copying.'
        : 'Copying works for any post, whenever you want it.') + '</p>' + btn('copyold', 'Copy post', 'primary') +
      (x.comment ? btn('copyoldcomment', 'Copy first comment') : '') + (x.posted ? btn('typo', 'Correct a typo') : '') + (x.key ? btn(x.posted ? 'oldnot' : 'oldposted', x.posted ? 'I did not post it after all' : 'I posted it') : '') +
      (earlier.days.length ? btn('reuse', 'Use on another day') : '') +
      (past > 0 ? btn('old:' + (past - 1), 'Newer post') : '') +
      (past < earlier.posts.length - 1 ? btn('old:' + (past + 1), 'Older post') : '') + '</aside></div>'
    )
  }
  function reuse() {
    const x = earlier.posts[past]
    return pane(
      'Use this post on another day',
      '<p>It joins the stories for that day with its finished text. The day keeps its current pick.</p><div class="box"><h3>' +
        esc(oldCopy(x).hook) + '</h3></div><label for="dst">Day</label> <select id="dst">' +
        earlier.days.map((n) => '<option value="' + n.date + '">' + when(n.date) + (n.picked ? ' · has a post, which stays' : '') + '</option>').join('') +
        '</select>' + forms(btn('reuseit', 'Add to this day', 'primary') + btn('old:' + past, 'Cancel')),
    )
  }
  async function openEarlier(which) {
    earlier = await api('/earlier')
    if (!which) return show('earlier')
    past = earlier.posts.findIndex((x) => x.id === which)
    show(past < 0 ? 'earlier' : 'old')
  }
  // Where a post can go: every day from today on, in this week and the other one. A day it cannot go to says why.
  const WEEKS = ['this', 'next', 'after']
  let elsewhere = []
  const anyDay = (date) => day(date) || elsewhere.find((n) => n.date === date)
  const holiday = (n) => HOLIDAYS[n.date.slice(5)]
  const blocked = (n) => (n.status === 'posted' ? 'posted already' : writing(n) ? 'Claude is working on it' : n.read_only ? 'cannot be changed' : '')
  const reach = (from) => [...state.days, ...elsewhere].filter((n) => n.date !== from && n.date >= state.today).sort((a, b) => a.date.localeCompare(b.date))
  function bestDay(from) { // a later free day he uses, in this week and then in the next one, before an earlier one, a day he hides, a holiday or a swap
    const rank = (n) => (selected(n) ? 20 : 0) + (holiday(n) ? 6 : 0) + (n.date < from ? 4 : 0) + (day(n.date) ? 0 : 3) + ((day(n.date) ? visible.includes(n.date) : n.enabled) ? 0 : 5)
    return reach(from).filter((n) => !blocked(n)).sort((a, b) => rank(a) - rank(b))[0]
  }
  const moving = (n) => (selected(n) ? 'Swap with ' : 'Move to ') + wd(n.date) + (day(n.date) ? '' : ' ' + num(n.date))
  function destinations(from) {
    const best = bestDay(from), all = reach(from)
    const option = (n) => '<option value="' + n.date + '"' + (blocked(n) ? ' disabled' : n === best ? ' selected' : '') + '>' + short(n.date) + (holiday(n) ? ', ' + holiday(n) : '') + ' · ' +
      (blocked(n) || (selected(n) ? 'swap with: ' + esc(cut(heading(n, selected(n)))) : 'free')) + '</option>'
    const group = (label, some) => (some.length ? '<optgroup label="' + label + '">' + some.map(option).join('') + '</optgroup>' : '')
    const near = (n) => !day(n.date) && !n.far, shown = group(week === 'this' ? 'This week' : 'Next week', all.filter((n) => day(n.date)))
    return !best ? '' : week === 'this' ? shown + group('Next week', all.filter(near)) : group('This week', all.filter(near)) + shown + group('The week after', all.filter((n) => n.far))
  }
  let onlyDay = ''
  // Every screen inside the week shares one history entry, so the browser's Back returns to the overview.
  let leaving = false
  history.scrollRestoration = 'manual' // show() decides where the page stands
  function trackHistory() {
    if (leaving) return
    const at = { inside: true, write: mode === 'write' ? current : '', mode, date: current, id, back }
    if (mode !== 'home' && !history.state) history.pushState(at, '')
    else if (mode !== 'home') history.replaceState(at, '')
    else if (mode === 'home' && history.state) {
      leaving = true
      history.back()
    }
  }
  function layer(is) { // a source that is open is a step of its own: Back closes it, and the post stays
    if (leaving || mode !== 'write') return
    if (is && !history.state?.layer) history.pushState({ ...history.state, layer: true }, '')
    else if (!is && history.state?.layer) {
      leaving = true
      history.back()
    }
  }
  // The editor draws itself and asks the board for its own post. The week behind it goes on being read.
  const editor = {
    root: $('#screen'), api, esc, ext, when, held, byline: () => byline(''), page: postUrl, layer, week: () => here().week,
    home: () => run(async () => { await load(); show('home') }),
    open: (date) => run(async () => { if (selected(day(date))) return write(date); await load(); current = date; show('home') }),
    next(from) {
      const open = todayList().filter((n) => n.date !== from && selected(n) && !n.review?.approved && n.status !== 'posted' && !n.read_only)
      const n = open.find((n) => n.date > from) || open[0]
      const empty = todayList().find((n) => n.ideas.length && !selected(n) && !n.read_only && n.status !== 'posted')
      return n ? { date: n.date, label: 'Open ' + wd(n.date) + ' ' + num(n.date) } : empty && { date: empty.date, label: 'Pick a story for ' + wd(empty.date) }
    },
    others: (date) => run(async () => { await load(); current = date; show('compare') }),
    gone: (busy, why, posted) => run(async () => {
      await load()
      if (posted) {
        outed = current
        return show('home', when(current) + ' is marked as posted.' + (current > state.today ? ' That day has not come yet.' : ''))
      }
      show(selected(here()) && here().status !== 'posted' && (here().review || busy) ? 'review' : 'home')
      if (why) advise(why)
    }),
    async follow(to) { // the week behind the editor goes along
      const was = week
      saving = true
      try {
        for (const w of [week, ...['this', 'next'].filter((w) => w !== week)]) {
          await load(w)
          if (!day(to)) continue
          current = to
          id = selected(here())?.id || id
          if (history.state) history.replaceState({ ...history.state, write: to, date: to, id }, '')
          return true
        }
        await load(was)
        return false
      } finally { saving = false }
    },
    clip(text) {
      $('#hint').innerHTML = '<label for="clip">Select and copy your text</label><textarea id="clip">' + esc(text) + '</textarea>'
      $('#clip').select()
    },
  }
  async function write(date) {
    current = date
    id = selected(here()).id
    const out = await api('/live', { date, do: 'open' })
    if (out.agent || out.review) {
      await load()
      return show('review')
    }
    show('write')
  }
  function counted() { // a long paste is said, and never cut without a word
    const box = $('#text'), said = $('#count')
    if (!box || !said) return
    const n = box.value.trim().length, over = n - MOST, k = (x) => x.toLocaleString('en-GB')
    said.classList.toggle('over', over > 0)
    const text = over > 0 ? 'This is ' + k(over) + ' characters too long. LinkedIn takes ' + k(MOST) + ', and this has ' + k(n) + '. Keep the part the post is about.' : n > MOST - 600 ? k(n) + ' of ' + k(MOST) + ' characters' : ''
    if (said.textContent !== text) said.textContent = text
    document.querySelectorAll('[data-do^="save"]').forEach((b) => (b.disabled = over > 0))
  }
  function show(next, notice = '', stay = false) {
    seq++
    const held = stay && document.activeElement?.closest('#screen') && document.activeElement.dataset.do // the button he is on keeps the focus
    const from = mode, was = stay && mode === next && window.scrollY > 0 && at()?.getBoundingClientRect().top // what stands above may grow or shrink, and what he reads stays where it is
    if (mode === 'write') window.Together.close()
    mode = next
    if (moved && !moved.msg) Object.assign(moved, { msg: notice, at: Date.now() })
    if (next === 'home' && !notice && moved && Date.now() - moved.at < 18e4) notice = moved.msg // he opened a post and came back: the Undo is still there
    msg = notice
    if (!stay) ready = []
    if (next !== 'home' || !notice) outed = ''
    if (notice ? moved && notice !== moved.msg : next === 'home') moved = null
    if (!['review', 'old'].includes(next) || !notice) fixed = null
    $('#hint').innerHTML = ''
    if (!here() || !visible.includes(current)) current = visible[0]
    if (!here() || (['read', 'edit', 'review', 'write', 'confirm'].includes(mode) && !idea())) mode = 'home'
    if (mode === 'write') window.Together.open(editor, current)
    else $('#screen').innerHTML =
      mode === 'home'
        ? board()
        : mode === 'read'
          ? reader()
          : mode === 'compare'
            ? compare()
            : mode === 'review'
              ? review()
              : mode === 'days' || mode === 'refresh'
                ? dates()
                : mode === 'earlier'
                  ? earlierList()
                  : mode === 'old'
                    ? oldPost()
                    : mode === 'reuse'
                      ? reuse()
                      : other()
    counted()
    trackHistory()
    if (mode !== 'write') document.title = ['read', 'compare', 'edit'].includes(mode) ? when(current) + ', your stories' : mode === 'review' ? when(current) + ', your post' : 'Your LinkedIn week'
    if (held) $('[data-do="' + CSS.escape(held) + '"]')?.focus({ preventScroll: true })
    if (typeof was === 'number' && at()) window.scrollBy(0, at().getBoundingClientRect().top - was)
    if (!stay) {
      const box = ['own', 'edit'].includes(mode) && $('#text')
      ;(box || $('#focus')).focus({ preventScroll: true }) // he came to write: the cursor is in the box
      if (box) box.setSelectionRange(box.value.length, box.value.length)
      window.scrollTo(0, 0)
      const said = mode === 'home' && $('#screen .success'), lane = mode === 'home' && ['read', 'compare', 'review', 'write', 'own', 'confirm'].includes(from) && $('.lane.active')
      const to = said || lane // what happened, or the day he comes from
      if (to && (said && isSmall() || to.getBoundingClientRect().top > innerHeight * .6)) to.scrollIntoView({ block: 'start' })
    }
  }
  const at = () => $('#screen .board')
  const isSmall = () => !!$('.tabdays') && getComputedStyle($('.tabdays')).display !== 'none'
  const isShown = (x, chosen) => !!selected(x) || (chosen.length ? chosen.includes(x.date) : x.enabled) // a day with his post never hides
  function accept(data) {
    state = data
    offline = false
    const days = state.days
    visible = days.filter((x) => isShown(x, state.selection)).map((x) => x.date)
    if (!visible.length) visible = days.filter((x) => x.enabled).map((x) => x.date)
    if (!visible.length) visible = [days[0].date]
    if (!visible.includes(current)) { // the phone shows one day: the first one that needs him
      const all = visible.map(day).filter((d) => !d.read_only && d.status !== 'posted' && !d.review?.approved)
      current = (all.find((d) => d.date === state.today && selected(d) && isReady(d)) || all.find((d) => d.ideas.length && !selected(d)) || all[0])?.date || visible[0]
    }
  }
  async function load(target = week) {
    const number = ++seq
    const fresh = await api('/reading?week=' + target)
    if (number !== seq) return false
    accept(fresh)
    week = target
    return true
  }
  async function beside() { // he reads the stories of a day, and its pick changes in the chat or in another window
    const sign = () => [selected(here() || { ideas: [] })?.id, mode === 'compare' || !!idea()].join('|'), was = sign(), at = [mode, current, id].join('|')
    if (!(await load().catch(() => false)) || saving || [mode, current, id].join('|') !== at || sign() === was) return
    const now = selected(here() || { ideas: [] }), said = (now ? 'Your pick for ' + wd(current) + ' is now “' + cut(heading(here(), now)) + '”.' : wd(current) + ' has no pick any more.') + ' That was done in the chat or in another window.'
    const redraw = () => { if (saving || [mode, current, id].join('|') !== at) return; show(mode === 'confirm' ? 'read' : mode, '', true); advise(said) }
    if (!held(redraw)) redraw()
  }
  async function poll() {
    if (
      document.hidden ||
      saving ||
      !state ||
      !['home', 'review', 'write', 'read', 'compare', 'confirm'].includes(mode) ||
      document.activeElement?.matches('input,textarea,select')
    )
      return
    if (['read', 'compare', 'confirm'].includes(mode)) return beside()
    if (mode === 'write') return load().catch(() => {}) // the editor itself says when the board is gone
    const shape = () => JSON.stringify(state, (k, v) => (k === 'secs' ? undefined : v))
    const before = shape(),
      old = state,
      wasOffline = offline,
      oldDay = current,
      oldMode = mode
    try {
      if (!(await load()) || saving || !['home', 'review'].includes(mode)) return
      if (mode === 'home') finished(old)
      if (wasOffline || shape() !== before) {
        const missed = wasOffline && isLost(), redraw = () => { show(mode, msg, true); if (missed) $('#hint').innerHTML = AGAIN() } // the note with his Undo stays, and he hears why his press did nothing
        if (mode === 'review' && (current !== oldDay || selected(here())?.id !== id)) show('home')
        else if (!held(() => { if (!saving && mode === oldMode) redraw() })) redraw()
      } else {
        // Keep focused controls, text selection and open details intact between job updates.
        for (const el of document.querySelectorAll('[data-week]')) {
          const secs = day(el.dataset.week)?.live?.secs
          if (secs !== undefined) el.textContent = 'Ready in ' + left(secs)
        }
        for (const el of document.querySelectorAll('[data-job]')) {
          const secs = state.jobs.find((j) => j.id === Number(el.dataset.job))?.secs
          if (secs !== undefined) el.textContent = 'ready in ' + left(secs)
        }
        for (const el of document.querySelectorAll('[data-far]')) {
          const all = (state.other_jobs || []).filter(isStories).map((j) => j.secs)
          if (all.length) el.textContent = 'ready in ' + left(Math.max(...all))
        }
        for (const el of document.querySelectorAll('[data-jobs]')) {
          const all = state.jobs.filter((j) => j.secs !== undefined && j.state !== 'failed').map((j) => j.secs)
          if (all.length) el.textContent = 'all ready in ' + left(Math.max(...all))
        }
        for (const el of document.querySelectorAll('.job [data-started]')) {
          const value = elapsedTime(Number(el.dataset.started))
          if (el.textContent !== value) el.textContent = value
        }
      }
    } catch {
      if (!offline && !saving && oldMode === mode) {
        const missed = isLost()
        offline = true
        show('home', msg, true)
        if (missed) advise(LOST)
      }
    }
  }
  const checked = () => [...document.querySelectorAll('input:checked:not(:disabled)')].map((e) => e.value)
  async function selectDates(dates) {
    await api('/select-dates', { week, dates })
  }
  // Changing or removing a pick ends the work on it first, so nothing he left behind keeps running.
  async function stopWork(d) {
    for (const j of working(d)) await action(d, 'cancel_job', { id: j.id })
  }
  async function pick() {
    const d = here()
    await stopWork(d)
    await action(d, 'pick', { day: d.key, idea_id: id })
    await load()
    let problem = ''
    if (canWrite(here()) && !here().live) // Claude starts at once, so the text is there when he opens it
      await api('/live', { date: current, do: 'open' }).then(() => load(), (err) => (problem = err.message))
    if (!problem && here().live) return show('write') // straight on to his first question
    show('home')
    if (problem) advise(problem)
  }
  async function revise(text) {
    const d = here()
    if (mode === 'edit' && ownWords(idea()) !== original)
      throw Error('This story changed while you were editing. Copy your edits before reloading.')
    if (mode === 'edit' && writing(d)) { // stopping brings back the words Claude started from; his edit replaces them
      const open = editedKey('edit')
      await stopWork(d)
      await load()
      buffers.delete(open)
      if (reviewKey) reviewKey = here().review?.edit_key || ''
      buffers.set(editedKey('edit'), text)
    }
    await action(d, 'revise_story', {
      idea_id: id,
      text,
      original: mode === 'edit' ? original : ownWords(idea()),
      ...(mode === 'edit' && reviewKey ? { review_key: reviewKey } : {}),
    })
    buffers.delete(editedKey('edit'))
    await load()
    if (back === 'review' && selected(here())?.id === id) show('review')
    else show('read', 'Your change is saved.')
  }
  function edit() {
    original = ownWords(idea())
    reviewKey = back === 'review' ? here().review?.edit_key : ''
    if (reviewKey && !buffers.has(editedKey('edit'))) buffers.set(editedKey('edit'), here().review.post)
    show('edit')
  }
  async function find(date) { // the day and the week it is in, also one the board does not show yet
    for (const w of [week, ...WEEKS.filter((w) => w !== week)]) {
      const n = (w === week ? state : await api('/reading?week=' + w)).days.find((n) => n.date === date)
      if (n) return { n, w }
    }
    return { n: { ideas: [] }, w: week }
  }
  async function click(command) {
    const [k, v, w] = command.split(':'),
      d = here(),
      x = idea()
    switch (k) {
      case 'week':
        await load(v)
        try { localStorage.setItem('last-week', JSON.stringify([state.start, Date.now()])) } catch { /* it opens on this week then */ }
        show('home')
        break
      case 'reload':
        await load()
        show('home', 'Connection restored.')
        break
      case 'seen':
        ready = []
        show('home', msg, true)
        break
      case 'day':
        current = v
        ready = ready.filter((r) => r.date !== v)
        show('home', '', true)
        break
      case 'jump':
      case 'read':
        current = v
        id = w
        show('read')
        break
      case 'compare':
        current = v
        show('compare')
        break
      case 'pick':
        back = mode
        id = v
        if (selected(d)) show('confirm')
        else await pick()
        break
      case 'replace':
        await pick()
        break
      case 'undo':
        current = v
        await stopWork(day(v))
        await action(day(v), 'unpick', { day: day(v).key })
        await load()
        show('home', 'Pick removed. All stories are still available.')
        break
      case 'review':
        current = v
        id = selected(here()).id
        slide = 0
        if (canWrite(here())) await write(v)
        else show('review')
        break
      case 'own':
        back = mode
        current = v
        show('own')
        break
      case 'edit':
        back = mode
        edit()
        break
      case 'back':
        buffers.delete(editedKey(mode))
        show(back)
        break
      case 'save': {
        const text = $('#text').value
        if (mode === 'own') {
          const date = $('#idea-date').value
          const target = day(date)
          if (!target) throw Error('Choose a date for your idea.')
          const res = await action(target, 'save_idea', { day: target.key, text, write: v })
          if (!visible.includes(date)) await selectDates([...visible, date])
          id = res.idea_id
          buffers.delete(editedKey('own'))
          current = date
          await load()
          back = 'read'
          if (selected(here())) show('confirm')
          else await pick()
        } else await revise(text)
        break
      }
      case 'hook':
        await action(d, 'swap_hook', { idea_id: id })
        await load()
        show('read', 'This story opens with the other hook now. The first one is still there, under “Try another hook”.')
        break
      case 'answer':
      case 'note': {
        await action(d, k === 'note' ? 'save_note' : 'answer', { idea_id: id, text: $('#' + k).value })
        buffers.delete(editedKey(k))
        await load()
        show('read', k === 'note' ? 'Your note for Claude is saved.' : 'Answer saved.')
        break
      }
      case 'prepare':
      case 'fix':
        await action(d, k === 'fix' ? 'fix_post' : 'prepare_day', { day: d.key, idea_id: id })
        await load()
        show('review')
        break
      case 'expand':
        await action(d, 'change_idea', {
          idea_id: id,
          text: 'Keep this idea and the current pick. Use the saved answer if present. Write the full story, source and opening line in place.',
        })
        await load()
        show('home')
        break
      case 'restore': {
        const a = state.history[Number(v)]
        current = a.date
        const res = a.key
          ? await action(here(), 'restore', { key: a.key })
          : await action(here(), 'save_idea', { day: here().key, text: ownWords(a.idea) })
        id = res.idea_id
        if (!visible.includes(current)) await selectDates([...visible, current])
        await load()
        show('read', a.post
          ? 'Restored. Your pick is unchanged. Pick this one to get its finished post back.'
          : 'Restored as a separate idea. Your pick is unchanged.')
        break
      }
      case 'refresh':
        onlyDay = v || ''
        if (v && !day(v).ideas.length) { // nothing there yet, so there is nothing to ask first
          current = v
          await action(day(v), 'refresh_stories', { day: day(v).key })
          await load()
          show('home', '', true)
        } else show('refresh')
        break
      case 'stopall':
        for (const j of state.jobs.filter((j) => j.secs !== undefined && j.state !== 'failed'))
          await api('/action', { week: j.week, type: 'cancel_job', id: j.id }).catch(() => {}) // one may be ready by now
        await load()
        show('home', 'Stopped. The stories that were ready are here.')
        break
      case 'plan': { // every day that is empty, at once
        const wrong = []
        for (const n of todayList().filter((n) => !n.ideas.length && !n.read_only && n.status !== 'posted' && !doing(n)))
          await action(n, 'refresh_stories', { day: n.key }).catch((err) => wrong.push(short(n.date) + ' · ' + err.message))
        await load()
        show('home')
        if (wrong.length) advise(wrong.join(' '))
        break
      }
      case 'best': { // the first story of every open day, and Claude writes them all
        const wrong = []
        for (const n of todayList().filter((n) => n.ideas.length && !selected(n) && !n.read_only && n.status !== 'posted')) {
          const now = day(n.date) // another day has its post by now, and a story on the same source stays behind
          if (!now || selected(now)) continue
          const all = [...now.ideas].sort((a, b) => !!b.recommended - !!a.recommended), best = all.find((i) => !i.twin && !i.told)
          try {
            if (!best && !state.agents_only) { // each of them is told in another post, so Claude looks for a new one and writes that
              await action(n, 'refresh_stories', { day: n.key, write: 'yes' })
              await load()
              continue
            }
            await action(n, 'pick', { day: n.key, idea_id: (best || all.find((i) => !i.told) || all[0]).id, first: true })
            await load()
            if (canWrite(day(n.date)) && !day(n.date).live) await api('/live', { date: n.date, do: 'open' })
          } catch (err) {
            wrong.push(short(n.date) + ' · ' + err.message)
          }
        }
        await load()
        show('home')
        if (wrong.length) advise(wrong.join(' '))
        break
      }
      case 'apply': {
        const dates = mode === 'refresh' && onlyDay ? [onlyDay] : checked(),
          wish = $('#wish')?.value.trim()
        if (mode === 'days') dates.push(...state.days.filter((n) => selected(n) && !dates.includes(n.date)).map((n) => n.date))
        if (!dates.length) throw Error('Select at least one available day.')
        if (mode === 'days') {
          await selectDates(dates)
          await load()
          show('home')
        } else {
          const failed = []
          if (!onlyDay) await selectDates([...new Set([...dates, ...visible.filter(v => day(v).ideas.length)])])
          for (const date of dates) {
            const target = day(date)
            try {
              await action(target, 'refresh_stories', { day: target.key, ...(wish ? { text: wish } : {}) })
            } catch (err) {
              failed.push(short(date) + ' · ' + err.message)
            }
          }
          await load()
          show('home')
          if (failed.length) advise(failed.join(' '))
        }
        break
      }
      case 'moveit': {
        let from = $('#src').value,
          to = $('#dst').value
        if (!from || !to) throw Error('Choose a pick and a free day.')
        const swap = selected(anyDay(to)), far = anyDay(to).far
        await api('/move-pick', { from, to, idea_id: selected(day(from)).id, swap_id: swap?.id })
        if (far) { // no week on the board holds that day yet, so he stays where he is
          await load()
          moved = { from, to, swap: !!swap }
          show('home', (swap ? 'Swapped ' + short(from) + ' and ' + short(to) + '.' : 'Moved to ' + when(to) + '.') + ' You see that week here from ' + when(state.start) + '.')
          break
        }
        if (!day(to)) await load(week === 'this' ? 'next' : 'this')
        const hidden = !visible.includes(to) && [week, visible]
        if (hidden) await selectDates([...visible, to])
        current = to
        await load()
        moved = { from, to, swap: !!swap, hidden }
        show('home', swap ? 'Swapped ' + short(from) + ' and ' + short(to) + '.' : 'Moved to ' + when(to) + '.')
        break
      }
      case 'unmove': {
        const { from, to, swap, hidden } = moved
        const back = await find(from), there = selected(back.n), mine = selected((await find(to)).n)
        if (!mine || !!there !== swap) throw Error('One of the two days has changed since. Use Move to bring the post back.')
        await api('/move-pick', { from: to, to: from, idea_id: mine.id, swap_id: there?.id })
        if (hidden && week === hidden[0]) await selectDates(hidden[1])
        await load(back.w)
        current = from
        moved = null
        show('home', swap ? 'Both posts are back on their days.' : 'The post is back on ' + when(from) + '.')
        break
      }
      case 'retry':
      case 'cancel': {
        const job = state.jobs.find((j) => j.id === Number(v)),
          stays = mode === 'review'
        await api('/action', { week: job.week, type: k + '_job', id: job.id })
        await load()
        if (stays && selected(here())?.id === id) show('review')
        else show('home', k === 'cancel' && job.state === 'running' ? 'Stopped. Your text and pick are unchanged.' : '')
        break
      }
      case 'prevslide':
      case 'nextslide':
        slide += k === 'nextslide' ? 1 : x.visual_brief.split('|').length - 1
        show('review', '', true)
        break
      case 'earlier':
        await openEarlier()
        break
      case 'dayafter':
        await openEarlier(state.day_after.id)
        break
      case 'old':
        past = Number(v)
        show('old')
        break
      case 'notposted': {
        const on = v ? day(v) : d
        await action(on, 'not_posted', { day: on.key })
        await load()
        show('home', wd(on.date) + ' is not marked as posted any more.' + (day(on.date).review?.approved ? ' Your approval still stands.' : ''))
        break
      }
      case 'oldposted':
      case 'oldnot': {
        const x = earlier.posts[past]
        await api('/action', { type: k === 'oldnot' ? 'not_posted' : 'posted', week: x.week, day: x.key })
        await openEarlier(x.id)
        break
      }
      case 'typo': {
        const old = mode === 'old' && earlier.posts[past]
        typo = old ? { date: old.date, text: old.post, id: old.id } : { date: current, text: d.review.post }
        show('typo')
        break
      }
      case 'untyped': // nothing changes, and what he typed is gone with it
        buffers.delete(editedKey('typo'))
        show(typo.id ? 'old' : 'review')
        break
      case 'savetypo':
      case 'untypo': {
        const back_ = k === 'untypo', text = back_ ? fixed.text : $('#text').value.trim(), was = typo
        if (!back_ && text === was.text.trim()) { show(was.id ? 'old' : 'review'); break }
        await api('/live', { date: was.date, do: 'typo', text })
        buffers.delete(editedKey('typo'))
        fixed = back_ ? null : { text: was.text }
        const kept = fixed, said = back_ ? 'Your text is as it was before.' : 'Saved. Change it on LinkedIn too: this page cannot do that for you.'
        if (was.id) {
          await openEarlier(was.id)
          fixed = kept
          show('old', said)
        } else {
          await load()
          fixed = kept
          show('review', said)
        }
        break
      }
      case 'all': // he reads every one of them here, so none of them changes by itself any more
        await Promise.all(texts().filter((d) => d.live).map((d) => api('/live?date=' + d.date + '&seen=&wait=0').catch(() => 0)))
        show('all')
        break
      case 'copyall':
        await copyText(texts().map((d) => when(d.date) + '\n\n' + d.review.post).join('\n\n\n'), k)
        break
      case 'copyposted':
        await copyText(d.review.post, k)
        break
      case 'copyold':
        await copyText(earlier.posts[past].post, k)
        break
      case 'copyoldcomment':
        await copyText(earlier.posts[past].comment, k)
        break
      case 'reuseit': {
        const to = earlier.days.find((n) => n.date === $('#dst').value),
          x = earlier.posts[past]
        const res = await api('/action', { type: 'save_idea', week: to.week, day: to.key, text: x.post, first_comment: x.comment, again: x.date })
        await load(to.window)
        if (!visible.includes(to.date)) {
          await selectDates([...visible, to.date])
          await load()
        }
        current = to.date
        id = res.idea_id
        show('read', 'Added to ' + when(to.date) + '.' + (to.picked ? ' That day keeps its current pick.' : ''))
        break
      }
      case 'approve':
      case 'asitis':
      case 'revoke':
        await reviewAction(d, k === 'asitis' ? 'approve_as_is' : k)
        await load()
        show(selected(here())?.id === id ? 'review' : 'home', '', true)
        break
      case 'copycomment':
      case 'copy': {
        if (d.review || k === 'copycomment') {
          const result = await reviewAction(d, k === 'copy' ? 'post' : 'comment')
          await copyText(result.text, k)
          break
        }
        const latest = (await api('/reading?week=' + week)).days.find(n => n.date === current)
        const item = latest && selected(latest)
        if (!item || item.id !== id || latest.post_dir || latest.copy_problem || item.unfinished || item.private_warning ||
            (item.needs && !item.answer) || ownWords(item) !== ownWords(x)) {
          await load()
          show('home', 'This draft changed. Review the saved version before copying.')
          break
        }
        await copyText(ownWords(x), k)
        break
      }
      default:
        if (k === 'move' && v) current = v
        if (k === 'move')
          elsewhere = (await Promise.all((week === 'this' ? ['next'] : ['this', 'after']).map((w) =>
            api('/reading?week=' + w).then((x) => x.days.filter((n) => !day(n.date)).map((n) => ({ ...n, far: w === 'after', enabled: isShown(n, x.selection) })), () => [])))).flat()
        show(k)
    }
  }
  let pressed = 0, afterPress = 0, inHand = '', queued = ''
  function held(draw) { // a finger that rests on the screen holds it for four seconds at most
    if (!pressed || performance.now() - pressed > 4000) return false
    afterPress = draw
    return true
  }
  const LOST = 'This page lost its connection. What you typed is still here. It connects again by itself; if this stays, open the page again from your LinkedIn project in Claude.'
  const isLost = () => $('#hint').textContent === LOST, AGAIN = () => flash('Connected again. Press the button once more.', 'success')
  let back_ = 0
  function comeBack() { // he hears that the connection is there again, on whatever screen he is
    clearInterval(back_)
    back_ = setInterval(async () => {
      if (!isLost()) return clearInterval(back_)
      try { await api('/reading?week=' + week) } catch { return }
      clearInterval(back_)
      if (isLost()) $('#hint').innerHTML = AGAIN()
    }, 2000)
  }
  let isLeaving = false // Escape while something was being saved
  async function run(fn, name = '') {
    if (saving) return
    saving = true
    inHand = name
    seq++
    try {
      await fn()
    } catch (err) {
      if (!state) $('#screen').innerHTML = btn('reload', 'Reconnect')
      advise(
        err.message === 'Failed to fetch'
          ? LOST
          : err.message,
      )
      if (err.message === 'Failed to fetch') comeBack()
    } finally {
      saving = false
      const next = queued
      queued = ''
      if (isLeaving && !['home', 'write'].includes(mode)) show('home')
      isLeaving = false
      if (next && document.querySelector('button[data-do="' + CSS.escape(next) + '"]:not(:disabled)')) run(() => click(next), next)
    }
  }
  document.addEventListener('input', (e) => {
    if (e.target.tagName === 'TEXTAREA')
      buffers.set(editedKey(e.target.id === 'text' ? mode : e.target.id), e.target.value)
    if (e.target.id === 'text') counted()
  })
  // While he presses a button nothing is drawn again: a button that is replaced between press and release loses the click
  document.addEventListener('pointerdown', () => { pressed = performance.now() })
  document.addEventListener('click', () => { pressed = 0 }, true) // his click is here, and what it does is drawn at once
  for (const up of ['pointerup', 'pointercancel']) document.addEventListener(up, () => setTimeout(() => { // on a phone the click comes a moment after the finger is gone
    const go = afterPress
    pressed = afterPress = 0
    if (go) go()
  }, 60))
  document.addEventListener('click', (e) => {
    const b = e.target.closest('button[data-do]')
    if (!b) return
    if (!saving) return run(() => click(b.dataset.do), b.dataset.do)
    if (b.dataset.do !== inHand) queued = b.dataset.do // a second, other click while the first is being saved comes right after it
  })
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || !state) return
    if (saving) { isLeaving = mode !== 'write'; return } // it counts when the click before it is done
    if (mode !== 'write') show('home')
    else window.Together.escape()
  })
  window.addEventListener('popstate', () => {
    const ours = leaving
    leaving = false
    if (!ours && mode === 'write' && history.state && window.Together.isReading()) window.Together.back()
    else if (!ours && !history.state && mode === 'write') editor.home()
    else if (!ours && !history.state && mode !== 'home' && !saving) show('home')
    else if (!ours && history.state?.inside && mode === 'home' && !saving) run(async () => { if (!(await again(history.state))) trackHistory() }) // the browser's Forward
    else trackHistory()
  })
  async function again(at) { // the screen he was on, after Forward or when the page is loaded again
    const d = day(at.date), x = d?.ideas.find((i) => i.id === at.id), isOpen = d && !d.read_only && d.status !== 'posted'
    if (at.write) return !!selected(day(at.write) || { ideas: [] }) && (await write(at.write), true)
    if (['earlier', 'old'].includes(at.mode)) return await openEarlier(), true
    if (!{ read: x, compare: d, days: d, own: isOpen, confirm: isOpen && x && selected(d) && selected(d) !== x, edit: isOpen && x, review: x && d.review }[at.mode]) return false
    current = at.date
    id = at.id
    back = at.back || 'home'
    if (at.mode === 'edit') edit()
    else show(at.mode)
    return true
  }
  document.addEventListener('change', (e) => {
    if (e.target.id === 'idea-date') { $('#screen h2').textContent = 'My idea for ' + wd(e.target.value); $('#taken').textContent = taken(e.target.value) }
    if (e.target.id === 'src') $('#dst').innerHTML = destinations(e.target.value)
    if (['src','dst'].includes(e.target.id) && $('[data-do=moveit]'))
      $('[data-do=moveit]').textContent = moving(anyDay($('#dst').value))
    if (e.target.id === 'format')
      run(async () => {
        await action(here(), 'choose_format', { idea_id: id, text: e.target.value })
        slide = 0
        await load()
        show('review', '', true)
      })
  })
  // The chat gives him a link to one post: /?t=…#2026-12-18
  async function openDate(date) {
    history.replaceState(history.state, '', location.pathname + location.search)
    if (!day(date)) await load(week === 'this' ? 'next' : 'this')
    if (!day(date)) { await load('this'); return show('home') }
    if (!visible.includes(date)) await selectDates([...visible, date]).then(() => load())
    current = date
    if (selected(day(date)) && canWrite(day(date))) return write(date)
    if (!selected(day(date))) return show('home')
    id = selected(day(date)).id
    show('review')
  }
  // Opened again within a day, the board shows the week he was in
  const nextStart = () => { const d = new Date(state.start + 'T12:00:00'); d.setDate(d.getDate() + 7); return d.toLocaleDateString('sv') }
  const lastWeek = () => { try { const [start, at] = JSON.parse(localStorage.getItem('last-week')) || []; return Date.now() - at < 864e5 ? start : '' } catch { return '' } }
  const dated = () => location.hash.match(/^#(\d{4}-\d\d-\d\d)$/)?.[1]
  const follow = () => { // a link he opens while something else is still being saved waits for it
    if (dated()) saving ? setTimeout(follow, 150) : run(() => openDate(dated()))
  }
  window.addEventListener('hashchange', follow)
  run(async () => {
    await load()
    if (dated()) return openDate(dated())
    const last = lastWeek()
    if (last && !history.state && last === nextStart()) await load('next')
    const was = history.state?.inside && history.state // the page was loaded again while something was open
    if (was && !day(was.write || was.date)) await load('next')
    if (!was || was.write && !day(was.write)?.live || !(await again(was))) show('home')
  })
  setInterval(poll, 2300)
  document.addEventListener('visibilitychange', poll)
})()
