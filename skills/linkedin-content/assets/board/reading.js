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
    if (res.status === 403) throw Error('This link has expired. Use Open the week board in Claude.')
    const data = await res.json()
    if (!res.ok || data.ok === false) throw Error(data.why || 'The board could not save that change.')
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
    past = 0
  const buffers = new Map()
  const day = (iso) => state.days.find((x) => x.date === iso)
  const selected = (d) => d.ideas.find((x) => x.state === 'picked')
  const here = () => day(current),
    idea = () => here()?.ideas.find((x) => x.id === id)
  const todayList = () => state.days.filter((x) => visible.includes(x.date))
  const ownWords = (x) => (x.hook || '') + (x.story ? '\n' + x.story : '')
  const letter = (d, x) => {
    if (!x.own) return String.fromCharCode(65 + d.ideas.filter((a) => !a.own).indexOf(x))
    const mine = d.ideas.filter(a => a.own)
    return mine.length > 1 ? 'Own ' + (mine.indexOf(x) + 1) : 'Own'
  }
  const doing = (d) => state.jobs.find((j) => j.date === d.date && j.state !== 'failed')
  // Only work on this post holds it. New stories for the day keep the pick and the finished post.
  const working = (d) =>
    state.jobs.filter((j) => j.date === d.date && j.state !== 'failed' && ['write_drafts', 'page_says', 'fix_post'].includes(j.kind))
  const writing = (d) => working(d).length > 0
  const jobName = (j) =>
    ({
      write_drafts: 'Preparing post',
      page_says: 'Updating post',
      fix_post: j.only_check ? 'Claude is checking this post' : 'Claude is fixing this post',
      more_ideas: 'Refreshing stories',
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
    [kind, current, kind === 'own' ? '' : id, kind === 'edit' ? reviewKey : ''].join('|')
  const action = (d, type, more = {}) => api('/action', { type, week: d.week, ...more })
  const pane = (title, body) =>
    '<div class="page spaced"><div>' +
    link('home', '‹ Week overview') +
    '</div><h2>' +
    esc(title) +
    '</h2>' +
    body +
    '</div>'
  const forms = (choices) => '<div class="actions">' + choices + '</div>'
  function advise(t) {
    $('#hint').innerHTML = flash(esc(t), 'warn')
  }
  function pageLink(d) {
    return d.page
      ? ext(
          postUrl(d.page),
          d.status === 'ready' && !d.copy_problem && doing(d)?.kind !== 'page_says' ? 'Open finished post' : 'Open written draft',
        )
      : ''
  }
  function digestLabel() {
    let r = state.radar
    if (!r.file) return 'Radar · No digest'
    const version = r.revision
    return 'Radar · ' + stamp(r.date) + (version ? ' · V' + version : '')
  }
  function header() {
    return (
      '<div class="between heading"><div><h1>Your LinkedIn week</h1><p class="meta">Today is ' +
      date(state.today, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).replace(
        ',',
        '',
      ) +
      '</p></div><div class="seg">' +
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
    return state.jobs
      .filter(only)
      .map((j) => {
        const label = (j.date ? short(j.date) + ' · ' : '') + jobName(j)
        const started = Date.parse(j.started_at || j.queued_at)
        const failure = j.state === 'failed',
          text = failure
            ? j.why || 'Stopped'
            : j.asking
              ? 'Confirm in Claude to continue'
              : j.step || (j.state === 'queued' ? 'Waiting for Claude' : j.kind === 'fix_post' ? 'Reading the review' : 'Working')
        return flash(
          '<div class="between job"><span><b>' +
            esc(label) +
            '</b> · ' +
            esc(text) +
            (!failure && Number.isFinite(started)
              ? '<span data-started="' + started + '">' + elapsedTime(started) + '</span>' : '') +
            '</span>' +
            (failure
              ? btn('retry:' + j.id, 'Try again')
              : link('cancel:' + j.id, j.state === 'queued' ? 'Cancel' : 'Stop')) +
            '</div>',
          failure || j.asking ? 'warn' : 'notice',
        )
      })
      .join('')
  }
  function card(d, x) {
    const picked = selected(d) === x,
      label = x.own
        ? (letter(d, x) === 'Own' ? 'Your idea' : letter(d, x))
        : x.topic || (x.needs && !x.answer ? 'Needs your input' : fmt[x.format] || x.format) || 'Story ' + letter(d, x)
    return btn(
      'read:' + d.date + ':' + x.id,
      '<strong>' +
        esc(x.hook) +
        '</strong><span class="between"><span class="' +
        (picked ? 'picked' : '') +
        '">' +
        (picked ? '✓ Picked' : esc(label)) +
        '</span><span class="read">Read ›</span></span>',
      'story' + (picked ? ' chosen' : ''),
      'aria-label="Read ' + esc(short(d.date) + ' ' + letter(d, x) + ' · ' + x.hook) + '"',
    )
  }
  // Where a post that has not passed stands, in one line. The same line heads its review.
  function standing(review) {
    if (!review.checked) return 'Not checked yet.'
    return review.score + ' out of 10. ' + (review.score < 8 ? 'Your bar is 8.' : 'Something is still open.')
  }
  function column(d) {
    const picked = selected(d),
      closed = d.read_only || d.status === 'posted',
      job = working(d)[0],
      fresh = d.ideas.filter((x) => !x.own),
      own = d.ideas.filter((x) => x.own)
    return (
      '<section class="lane ' +
      (current === d.date ? 'active ' : '') +
      (d.ideas.length === 3 ? 'three' : '') +
      '" data-day="' +
      d.date +
      '"><div class="day"><div class="between"><h2>' +
      wd(d.date) +
      ' ' +
      num(d.date) +
      '</h2>' +
      (d.ideas.length ? link('compare:' + d.date, 'Compare') : '') +
      '</div><div class="label">' +
      esc(d.theme || when(d.date)) +
      '</div></div>' +
      (fresh.length
        ? fresh.map((x) => card(d, x)).join('')
        : doing(d) || d.preparation
          ? '<p class="notice">Waiting for stories…</p>'
          : closed
            ? ''
            : btn('refresh:' + d.date, 'Get three stories')) +
      own.map((x) => card(d, x)).join('') +
      (closed ? '' : btn('own:' + d.date, '+ My own idea', 'own')) +
      (d.copy_problem && !d.review ? flash(esc(d.copy_problem), 'warn') : '') +
      (picked && job ? '<p class="fine">' + esc(jobName(job)) + '…</p>' : '') +
      (picked && !job && !closed && d.review?.as_is && !d.review.approved
        ? '<p class="fine">' + standing(d.review) + ' Open it to decide.</p>'
        : '') +
      (picked
        ? '<div class="between">' +
          (d.review
            ? btn('review:' + d.date, d.review.approved ? 'Approved' : 'Review post', 'primary')
            : pageLink(d) || link('review:' + d.date, 'Review draft')) +
          (closed
            ? '<span class="fine">' + (d.status === 'posted' ? 'Posted' : 'Read only') + '</span>'
            : link('undo:' + d.date, 'Undo pick')) +
          '</div>' +
          (d.review && d.page ? '<div class="fine">' + pageLink(d) + '</div>' : '')
        : '') +
      '</section>'
    )
  }
  function board() {
    const list = todayList(),
      picks = list.filter(selected),
      empty = list.every((d) => !d.ideas.length)
    const range =
      (state.start.slice(0, 7) === state.end.slice(0, 7) ? num(state.start) : stamp(state.start)) +
      ' to ' +
      date(state.end, { month: 'long', day: 'numeric' })
    let h =
      header() +
      '<div class="toolbar between"><div class="meta">' +
      link('sources', esc(digestLabel()) + ' ↗') +
      '<span>' +
      range +
      '</span></div><div class="actions">' +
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
    else if (state.radar.age_days > 10 || (state.radar.date < state.start && week === 'next'))
      h += flash(
        'The newest Radar is dated ' +
          stamp(state.radar.date) +
          '. Check the dates before using these stories. ' +
          link('sources', 'View sources'),
        'warn',
      )
    if (state.problems.length) h += flash(esc(state.problems.join(' ')), 'warn')
    if (offline)
      h += flash(
        'Connection lost. Your last saved stories are still readable. ' + btn('reload', 'Reconnect'),
        'warn',
      )
    h += jobLines()
    const preparing = state.days.filter(d => d.preparation && !doing(d))
    for (const d of preparing) {
      h += flash('<div class="between job"><span><b>' + esc(short(d.date)) +
        ' · Preparing post</b> · ' + esc(d.preparation) + '</span></div>')
    }
    if (state.day_after && week === 'this')
      h += flash('<div class="between"><span><b>' + esc(short(state.day_after.date)) +
        ' · Approved.</b> Still here if you want to post it today.</span>' + btn('dayafter', 'Open post') + '</div>')
    if (msg) h += flash(esc(msg), 'success')
    if (picks.length)
      h +=
        '<div class="between notice"><div><b>' +
        picks.length +
        ' picked</b> · ' +
        picks.map((d) => short(d.date)).join(', ') +
        '</div><div class="flex">' +
        link('move', 'Move a pick') +
        btn('review:' + picks[0].date, picks.length > 1 ? 'Review picks' : 'Review my pick', 'primary') +
        '</div></div>'
    if (empty && !state.jobs.length && !preparing.length)
      h +=
        '<div class="empty spaced"><h2>No stories for these dates yet</h2><p>Selected dates · ' + list.map(d => short(d.date)).join(', ') + '.</p>' +
        forms(btn('refresh', 'Plan these days', 'primary') + btn('own:' + current, 'My own idea')) +
        '</div>'
    else
      h +=
        '<div class="tabdays">' +
        list
          .map((d) =>
            btn(
              'day:' + d.date,
              short(d.date) + (selected(d) ? ' ✓' : ''),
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
      (picks.length ? 'All alternatives stay available.' : 'Read any story before you choose.') +
      '</span>' +
      link('saved', 'Saved stories') +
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
    const label = [x.from, stamp(x.source_date)].filter(Boolean).join(' · ') || 'Source not recorded'
    return urlOK(x.source_url) ? ext(x.source_url, label) : esc(label)
  }
  function digestSource(x) {
    const radar = state.radar
    if (!x.digest_ref) return ''
    if (!radar.file || x.digest_ref !== radar.file) return '<p class="fine">' + esc(x.digest_ref) + '</p>'
    const query = new URLSearchParams({ file: radar.file, revision: radar.revision || 0 })
    const label = stamp(radar.date) + ' Radar' + (radar.revision ? ' V' + radar.revision : '')
    return '<p>' + ext(apiUrl('/digest?' + query), label) + (x.locator ? ' · ' + esc(x.locator) : '') + '</p>'
  }
  function evidence(x) {
    return (
      '<h3>Where this came from</h3><p>' +
      citation(x) +
      '</p>' +
      digestSource(x) +
      (x.locator && x.digest_ref !== state.radar.file ? '<p>' + esc(x.locator) + '</p>' : '') +
      (x.why && x.story ? '<p class="fine">' + esc(x.why) + '</p>' : '') +
      (x.why_now && x.story ? '<p class="fine">' + esc(x.why_now) + '</p>' : '') +
      (x.digest_ref && x.digest_ref === state.radar.file
        ? ''
        : '<p>' + link('sources', 'Check Radar and folders') + '</p>')
    )
  }
  function choose(x) {
    let d = here()
    if (selected(d) === x) return btn('review:' + current, 'Review my pick', 'primary')
    if (d.read_only || d.status === 'posted') return ''
    return btn('pick:' + x.id, selected(d) ? 'Pick this instead' : 'Pick for ' + wd(current), 'primary')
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
    const label = x.own ? 'Your idea' : !x.story ? 'Story outline' : 'Draft ' + letter(d, x)
    return (
      '<div class="reader"><div class="between trail">' +
      link('home', '‹ Week overview') +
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
            letter(d, y) + (selected(d) === y ? ' ✓' : ''),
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
      copy(x) +
      (!lock && !x.story && !x.own && (!x.needs || x.answer)
        ? flash(
            'This older idea has no draft yet. ' +
              link('expand', selected(d) === x ? 'Write this story' : 'Write this story without picking it'),
            'warn',
          )
        : '') +
      ask(x) +
      (selected(d) === x ? pageLink(d) : '') +
      forms(choose(x) + (lock ? '' : link('edit', 'Edit text') + link('own:' + current, 'My own idea'))) +
      '</article>' +
      '<aside>' +
      evidence(x) +
      '<hr><h3>Opening line</h3><p>' +
      esc(
        x.hook_reason ||
          x.you_add ||
          'Read the first two lines together. Can the reader see what’s at stake?',
      ) +
      '</p>' +
      (x.alt_hook && x.alt_hook !== x.hook && !lock
        ? '<details><summary>Try another opening</summary><p>' +
          esc(x.alt_hook) +
          '</p>' +
          btn('hook', 'Use this opening') +
          '</details>'
        : '') +
      (lock
        ? ''
        : '<hr><details ' +
          (x.private_note ? 'open' : '') +
          '><summary>Private note for Claude</summary><label class="fine" for="note">What should change in this draft?</label><textarea id="note" maxlength="2000">' +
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
      link('home', '‹ Week overview') +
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
            copy(x) +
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
      ? '<p>This draft still has a question for you in it. Look for “ask you” before you post it.</p>' : ''
    const title = approved ? (open ? 'Approved by you' : 'Approved')
      : job ? jobName(job) + '…'
        : ready ? 'Your recommendation'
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
      decision = '<p>' + (job.asking ? 'Confirm in Claude to continue. ' : '') + 'You can keep working on other days.</p>' +
        btn('cancel:' + job.id, 'Stop')
    else if (ready)
      decision = '<p>Approval saves this version. Nothing gets posted.</p>' + btn('approve', 'Approve', 'primary')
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
      '<div class="between trail">' + link('home', '‹ Week overview') + '<b>Review · ' + when(current) +
      '</b></div><div class="flex">' +
      tags.map(n => btn('review:' + n.date, short(n.date), '', 'aria-pressed="' + (current === n.date) + '"')).join('') +
      '</div>' + jobLines((j) => j.date === current && j.state === 'failed') +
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
      link('home', '‹ Week overview') +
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
          forms(btn('edit', 'Edit text') + link('read:' + current + ':' + id, 'Opening & notes'))) +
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
      ns = state.days
    return pane(
      refresh ? 'Refresh stories from Radar' : 'Which days do you want to see?',
      (refresh
        ? '<p>' +
          esc(digestLabel()) +
          '. Keep your picks, edits and personal ideas. Older suggestions move to Saved stories.</p>'
        : '<p>Hidden days keep their work.</p>') +
        '<div>' +
        ns
          .map(
            (d) =>
              '<label class="check"><input type="checkbox" value="' +
              d.date +
              '" ' +
              (refresh && onlyDay
                ? d.date === onlyDay
                  ? 'checked'
                  : ''
                : visible.includes(d.date)
                  ? 'checked'
                  : '') +
              (refresh && (d.status === 'posted' || doing(d) || d.read_only) ? ' disabled' : '') +
              '>' +
              when(d.date) +
              (d.theme ? ' · ' + esc(d.theme) : '') +
              (selected(d) ? ' · Pick saved' : '') +
              '</label>',
          )
          .join('') +
        '</div>' +
        forms(
          btn('apply', refresh ? 'Refresh selected days' : 'Show selected days', 'primary') +
            btn('home', 'Cancel'),
        ),
    )
  }
  function other() {
    const d = here(),
      x = idea()
    if (mode === 'own' || mode === 'edit') {
      const own = mode === 'own'
      return pane(
        (own ? 'My idea for ' : 'Edit my draft for ') + wd(current),
        (own ? '<label for="idea-date">Date</label><select id="idea-date">' +
          state.days.filter(n => n.status !== 'posted' && !n.read_only).map(n =>
            '<option value="' + n.date + '"' + (current === n.date ? ' selected' : '') + '>' + when(n.date) + '</option>').join('') +
          '</select>' : '') + '<label for="text">' +
          (own
            ? 'Use your own words. Saving leaves your pick as it is.'
            : 'Your first line is the opening. The original stays in Saved stories.') +
          '</label><textarea id="text" rows="10" maxlength="3000" placeholder="I want to write about…">' +
          esc(buffers.get(editedKey(mode)) ?? (own ? '' : ownWords(x))) +
          '</textarea>' +
          (!own && writing(d) ? '<p>Claude is working on this post. Saving your change stops that work.</p>' : '') +
          forms(btn('save', own ? 'Save my idea' : 'Save my edits', 'primary') + btn('back', 'Cancel')),
      )
    }
    if (mode === 'sources') {
      const r = state.radar,
        s = state.sources
      return pane(
        'Sources for this week',
        (r.file
          ? '<p><b>' +
            esc(r.where) +
            ' / ' +
            esc(r.file) +
            '</b></p><p>' +
            ext(apiUrl('/digest'), 'Read the latest Radar') +
            '</p>'
          : '<p>No Radar digest found.</p>') +
          '<p>Each draft lists its own source. A newer digest changes suggestions only when you refresh them.</p><h3>Available guidance</h3><p>' +
          esc((s.guidance || []).join(', ') || 'No guidance files found') +
          '</p><p>' +
          esc(
            (s.linked || [])
              .map((l) => (typeof l === 'string' ? l : l.path || l.name))
              .filter(Boolean)
              .join(', ') || 'No additional folders reported',
          ) +
          '</p><p>Open Week tools to manage reference folders.</p>',
      )
    }
    if (mode === 'confirm')
      return pane(
        'Change your pick for ' + wd(current) + '?',
        '<p>Your current pick stays on the board' + (d.post_dir ? ' with its finished post' : '') +
          '. Pick it again to get it back.</p><div class="box spaced"><p class="fine">Current pick</p><h3>' +
          esc(selected(d).hook) +
          '</h3><p class="fine">New pick</p><h3>' +
          esc(x.hook) +
          '</h3></div>' +
          (writing(d) ? '<p>Claude is working on your current pick. Changing it stops that work.</p>' : '') +
          forms(btn('replace', 'Change my pick', 'primary') + btn('back', 'Keep current pick')),
      )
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
        old || '<p>Earlier picks and edits will appear here. All options for each day stay on the board.</p>',
      )
    }
    if (mode === 'move') {
      const sources = todayList().filter(n => selected(n) && n.status !== 'posted' && !writing(n) && !n.read_only)
      const targets = destinations(sources[0]?.date)
      return pane(
        'Move a pick',
        '<p>Choose an empty date to move, or a second pick to swap.</p><div class="actions"><label for="src">From</label><select id="src">' +
          sources.map(n => '<option value="' + n.date + '">' + short(n.date) + '</option>').join('') +
          '</select><label for="dst">To</label><select id="dst">' + targets + '</select></div>' +
          (targets && sources.length ? btn('moveit', 'Move pick', 'primary') : '<p>No available day this week.</p>'),
      )
    }
  }
  const oldState = (x) => (x.posted ? 'Posted' : x.approved ? 'Approved' : x.question ? 'Has a question for you' : 'Written')
  const oldCopy = (x) => written({ hook: '' }, x.post, x.comment)
  function earlierList() {
    return (
      header() +
      '<div class="toolbar between"><div class="meta"><span>Every post you have written, newest first</span></div></div>' +
      (earlier.posts.length
        ? '<div class="spaced">' + earlier.posts.map((x, j) =>
            btn('old:' + j, '<span class="no">' + esc(date(x.date, { weekday: 'short' }) + ' ' + stamp(x.date)) + '</span><strong>' +
              esc(oldCopy(x).hook) + '</strong><span class="between"><span class="' + (x.approved && !x.posted ? 'picked' : '') + '">' +
              oldState(x) + '</span><span class="read">Open ›</span></span>', 'story')).join('') + '</div>'
        : '<div class="empty spaced"><h2>No earlier posts yet</h2><p>A post moves here when its day has passed.</p></div>')
    )
  }
  function oldPost() {
    const x = earlier.posts[past]
    return (
      '<div class="between trail">' + link('earlier', '‹ Earlier posts') + '<b>' + when(x.date) + '</b></div>' +
      '<div class="reading"><article class="box spaced">' + byline('') + copy(oldCopy(x)) +
      (x.page ? '<p>' + ext(postUrl(x.page), 'Open the full page') + '</p>' : '') +
      (x.comment ? '<div class="mail"><b>First comment</b><p>' + esc(x.comment) + '</p></div>' : '') +
      '</article><aside class="spaced decision"><h3>' + (x.posted ? 'Posted' : x.approved ? 'Approved' : 'Earlier post') + '</h3><p>' +
      (x.question ? 'This draft still has a question for you in it. Look for “ask you” before you post it.'
        : 'Copying works for any post, whenever you want it.') + '</p>' + btn('copyold', 'Copy post', 'primary') +
      (x.comment ? btn('copyoldcomment', 'Copy first comment') : '') +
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
        earlier.days.map((n) => '<option value="' + n.date + '">' + when(n.date) + (n.picked ? ' · pick stays' : '') + '</option>').join('') +
        '</select>' + forms(btn('reuseit', 'Add to this day', 'primary') + btn('old:' + past, 'Cancel')),
    )
  }
  async function openEarlier(which) {
    earlier = await api('/earlier')
    if (!which) return show('earlier')
    past = earlier.posts.findIndex((x) => x.id === which)
    show(past < 0 ? 'earlier' : 'old')
  }
  function destinations(from) {
    return state.days.filter(n => n.date !== from && n.status !== 'posted' && !n.read_only && !writing(n))
      .sort((a,b) => Number(!!selected(a)) - Number(!!selected(b)))
      .map(n => '<option value="' + n.date + '">' + short(n.date) + (selected(n) ? ' · swap picks' : '') + '</option>').join('')
  }
  let onlyDay = ''
  // Every screen inside the week shares one history entry, so the browser's Back returns to the overview.
  let leaving = false
  function trackHistory() {
    if (leaving) return
    if (mode !== 'home' && !history.state) history.pushState({ inside: true }, '')
    else if (mode === 'home' && history.state) {
      leaving = true
      history.back()
    }
  }
  function show(next, notice = '', stay = false) {
    seq++
    mode = next
    msg = notice
    $('#hint').innerHTML = ''
    if (!here() || !visible.includes(current)) current = visible[0]
    if (!here() || (['read', 'edit', 'review', 'confirm'].includes(mode) && !idea())) mode = 'home'
    $('#screen').innerHTML =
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
    trackHistory()
    if (!stay) {
      $('#focus').focus({ preventScroll: true })
      window.scrollTo(0, 0)
    }
  }
  function accept(data) {
    state = data
    offline = false
    const days = state.days
    visible = days
      .filter((x) => (state.selection.length ? state.selection.includes(x.date) : x.enabled))
      .map((x) => x.date)
    if (!visible.length) visible = days.filter((x) => x.enabled).map((x) => x.date)
    if (!visible.length) visible = [days[0].date]
    if (!visible.includes(current)) current = visible[0]
  }
  async function load(target = week) {
    const number = ++seq
    const fresh = await api('/reading?week=' + target)
    if (number !== seq) return false
    accept(fresh)
    week = target
    return true
  }
  async function poll() {
    if (
      document.hidden ||
      saving ||
      !state ||
      !['home', 'review'].includes(mode) ||
      document.activeElement?.matches('input,textarea,select')
    )
      return
    const before = JSON.stringify(state),
      wasOffline = offline,
      oldDay = current,
      oldMode = mode
    try {
      if (!(await load()) || saving || !['home', 'review'].includes(mode)) return
      if (wasOffline || JSON.stringify(state) !== before) {
        if (mode === 'review' && (current !== oldDay || selected(here())?.id !== id)) show('home')
        else show(mode, msg, true)
      } else {
        // Keep focused controls, text selection and open details intact between job updates.
        for (const el of document.querySelectorAll('.job [data-started]')) {
          const value = elapsedTime(Number(el.dataset.started))
          if (el.textContent !== value) el.textContent = value
        }
      }
    } catch {
      if (!offline && !saving && oldMode === mode) {
        offline = true
        show('home', '', true)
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
    show('home')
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
    else show('read', 'Edit saved. This version needs a new review.')
  }
  async function click(command) {
    const [k, v, w] = command.split(':'),
      d = here(),
      x = idea()
    switch (k) {
      case 'week':
        await load(v)
        show('home')
        break
      case 'reload':
        await load()
        show('home', 'Connection restored.')
        break
      case 'day':
        current = v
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
        await stopWork(day(v))
        await action(day(v), 'unpick', { day: day(v).key })
        await load()
        show('home', 'Pick removed. All stories are still available.')
        break
      case 'review':
        current = v
        id = selected(here()).id
        slide = 0
        show('review')
        break
      case 'own':
        back = mode
        current = v
        show('own')
        break
      case 'edit':
        back = mode
        original = ownWords(x)
        reviewKey = back === 'review' ? d.review?.edit_key : ''
        if (reviewKey && !buffers.has(editedKey('edit'))) buffers.set(editedKey('edit'), d.review.post)
        show('edit')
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
          const res = await action(target, 'save_idea', { day: target.key, text })
          if (!visible.includes(date)) await selectDates([...visible, date])
          id = res.idea_id
          buffers.delete(editedKey('own'))
          current = date
          await load()
          show('read', 'Your idea is saved. Your pick is unchanged.')
        } else await revise(text)
        break
      }
      case 'hook':
        await revise(x.alt_hook + (x.story ? '\n' + x.story : ''))
        break
      case 'answer':
      case 'note': {
        await action(d, k === 'note' ? 'save_note' : 'answer', { idea_id: id, text: $('#' + k).value })
        buffers.delete(editedKey(k))
        await load()
        show('read', k === 'note' ? 'Private note saved for the writer.' : 'Answer saved.')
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
        show('refresh')
        break
      case 'apply': {
        const dates = checked()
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
              await action(target, 'refresh_stories', { day: target.key })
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
        const swap = selected(day(to))
        await api('/move-pick', { from, to, idea_id: selected(day(from)).id, swap_id: swap?.id })
        if (!visible.includes(to)) await selectDates([...visible, to])
        current = to
        await load()
        show('home', swap ? 'Swapped ' + short(from) + ' and ' + short(to) + '.' : 'Moved to ' + when(to) + '.')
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
      case 'copyold':
        await copyText(earlier.posts[past].post, k)
        break
      case 'copyoldcomment':
        await copyText(earlier.posts[past].comment, k)
        break
      case 'reuseit': {
        const to = earlier.days.find((n) => n.date === $('#dst').value),
          x = earlier.posts[past]
        const res = await api('/action', { type: 'save_idea', week: to.week, day: to.key, text: x.post, first_comment: x.comment })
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
        show(k)
    }
  }
  async function run(fn) {
    if (saving) return
    saving = true
    seq++
    try {
      await fn()
    } catch (err) {
      if (!state) $('#screen').innerHTML = btn('reload', 'Reconnect')
      advise(
        err.message === 'Failed to fetch'
          ? 'Cannot reach Claude. Reopen the week board from your LinkedIn project.'
          : err.message,
      )
    } finally {
      saving = false
    }
  }
  document.addEventListener('input', (e) => {
    if (e.target.tagName === 'TEXTAREA')
      buffers.set(editedKey(e.target.id === 'text' ? mode : e.target.id), e.target.value)
  })
  document.addEventListener('click', (e) => {
    const b = e.target.closest('button[data-do]')
    if (b) run(() => click(b.dataset.do))
  })
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && state && !saving) show('home')
  })
  window.addEventListener('popstate', () => {
    const ours = leaving
    leaving = false
    if (!ours && !history.state && mode !== 'home' && !saving) show('home')
    else trackHistory()
  })
  document.addEventListener('change', (e) => {
    if (e.target.id === 'src') $('#dst').innerHTML = destinations(e.target.value)
    if (['src','dst'].includes(e.target.id) && $('[data-do=moveit]'))
      $('[data-do=moveit]').textContent = selected(day($('#dst').value)) ? 'Swap picks' : 'Move pick'
    if (e.target.id === 'format')
      run(async () => {
        await action(here(), 'choose_format', { idea_id: id, text: e.target.value })
        slide = 0
        await load()
        show('review', '', true)
      })
  })
  run(async () => {
    await load()
    show('home')
  })
  setInterval(poll, 2300)
  document.addEventListener('visibilitychange', poll)
})()
