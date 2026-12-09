/* Health tracker: the one page. Every screen of spec/mockup is an element in index.html that
   carries data-screen; this script shows one at a time (by the URL's hash), fills it from the
   server's API (spec/api.md) and sends the phone's own clock as `now`. Plain DOM, no build. */
(function () {
  'use strict';

  // ---------------------------------------------------------------- small helpers
  var $ = function (id) { return document.getElementById(id); };
  var WD = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  var WD_LONG = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  var MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var NUM = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten'];

  function h(tag, props, kids) {
    var el = document.createElement(tag);
    if (props) {
      Object.keys(props).forEach(function (k) {
        var v = props[k];
        if (v === null || v === undefined || v === false) return;
        if (k === 'class') el.className = v;
        else if (k === 'text') el.textContent = v;
        else if (k === 'style') el.setAttribute('style', v);
        else if (k.slice(0, 2) === 'on') el.addEventListener(k.slice(2), v);
        else if (v === true) el.setAttribute(k, '');
        else el.setAttribute(k, v);
      });
    }
    (kids || []).forEach(function (c) {
      if (c === null || c === undefined || c === false) return;
      el.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
    });
    return el;
  }
  function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }
  function show(el, on) { el.hidden = !on; return el; }
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function fmtLocal(d) {
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + 'T' + pad2(d.getHours()) + ':' + pad2(d.getMinutes());
  }
  function nowStr() { return fmtLocal(new Date()); }
  function todayStr() { return nowStr().slice(0, 10); }
  function parseAt(s) { // 'YYYY-MM-DDTHH:MM' or 'YYYY-MM-DD', read as the wall clock
    var m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(s || '');
    if (!m) return null;
    return new Date(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0));
  }
  function addDays(dateStr, n) { var d = parseAt(dateStr); d.setDate(d.getDate() + n); return fmtLocal(d).slice(0, 10); }
  function clockHM(hhmm) {
    var p = (hhmm || '0:00').split(':'), hr = parseInt(p[0], 10), ap = hr >= 12 ? 'PM' : 'AM';
    hr = hr % 12; if (hr === 0) hr = 12;
    return hr + ':' + p[1] + ' ' + ap;
  }
  function clock(at) { return clockHM((at || '').slice(11, 16)); }
  function dayName(dateStr) { var d = parseAt(dateStr); return WD[d.getDay()] + ', ' + MON[d.getMonth()] + ' ' + d.getDate(); }
  function whenText(at) {
    var day = at.slice(0, 10), t = todayStr();
    if (day === t) return 'Today, ' + clock(at);
    if (day === addDays(t, -1)) return 'Yesterday, ' + clock(at);
    return dayName(day) + ', ' + clock(at);
  }
  function minutesBetween(a, b) { return Math.round((parseAt(b) - parseAt(a)) / 60000); }
  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many); }
  function numWord(n) { return n >= 0 && n < NUM.length ? NUM[n] : String(n); }
  function cap(s) { return s ? s.charAt(0).toUpperCase() + s.slice(1) : s; }
  function short(s, n) { s = (s || '').replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1) + '…' : s; }
  function store(key, val) { try { if (val === undefined) sessionStorage.removeItem(key); else sessionStorage.setItem(key, JSON.stringify(val)); } catch (e) { /* private mode */ } }
  function load(key) { try { var v = sessionStorage.getItem(key); return v ? JSON.parse(v) : null; } catch (e) { return null; } }

  // ---------------------------------------------------------------- the server
  function ApiFail(code, message, status) { this.code = code; this.message = message; this.status = status || 0; }

  function api(method, path, body, signal) {
    if (navigator.onLine === false) return Promise.reject(new ApiFail('offline', 'No connection, nothing was sent.'));
    var opts = { method: method, headers: { 'Accept': 'application/json' }, signal: signal, cache: 'no-store' };
    if (method === 'GET') path += (path.indexOf('?') < 0 ? '?' : '&') + 'now=' + encodeURIComponent(nowStr());
    if (body !== undefined) { opts.body = JSON.stringify(body); opts.headers['Content-Type'] = 'application/json'; }
    return fetch(path, opts).then(function (r) {
      return r.text().then(function (txt) {
        var j = null;
        try { j = txt ? JSON.parse(txt) : null; } catch (e) { j = null; }
        if (r.ok) return j || {};
        var err = j && j.error;
        throw new ApiFail(err && err.code || 'error', err && err.message || ('The server answered ' + r.status + '.'), r.status);
      });
    }, function (e) {
      if (e && e.name === 'AbortError') throw new ApiFail('cancelled', 'Cancelled.');
      throw new ApiFail('offline', 'No connection, nothing was sent.');
    });
  }

  // ---------------------------------------------------------------- goals and their links
  var KIND_NEW = { meal: 'New meal', drink: 'New drink', exercise: 'New exercise', weight: 'New weight' };
  var SOURCE = { typed: 'Typed', photo: 'Photo', tap: 'Tap' };

  function chip(text, tone) { return h('span', { class: 'chip' + (tone && tone !== 'on' ? ' ' + tone : ''), text: text }); }
  // A number written whole when it is whole, otherwise with one decimal (spec/plan.md).
  function fmtNum(n) { n = Number(n) || 0; return Math.round(n) === n ? String(n) : n.toFixed(1); }

  // ---------------------------------------------------------------- shared app state
  var APP = { today: null, week: null, goals: null, reminders: null };

  function goalById(id) { return (APP.goals || []).filter(function (g) { return g.id === id; })[0] || null; }
  function rowOf(goalId) { return ((APP.week && APP.week.rows) || []).filter(function (r) { return r.goal_id === goalId; })[0] || null; }
  function inWeek(at) { var w = APP.week; return !!(w && w.week_start && at.slice(0, 10) >= w.week_start && at.slice(0, 10) <= addDays(w.week_start, 6)); }

  // A link as the server gives it: {id, amount, name, kind, target, unit, week_total}. A link the
  // page made itself (an option, a pace) gets the goal's fields and this week's total plus its amount.
  function fillLink(l, at) {
    if (l.name !== undefined && l.week_total !== undefined) return l;
    var g = goalById(l.id);
    if (!g) return null;
    var row = rowOf(g.id), amount = l.amount === undefined ? 1 : Number(l.amount) || 0;
    var base = row && inWeek(at || nowStr()) ? Number(row.count) || 0 : 0;
    return { id: g.id, amount: amount, name: g.name, kind: g.kind, target: g.target, unit: g.unit, week_total: base + amount };
  }
  // "Brisk walking 40 of 150 min", "Fish 1 of 2", "Sugary drinks 1, limit 0".
  function linkText(l) {
    if (l.kind === 'less') return l.name + ' ' + fmtNum(l.week_total) + ', limit ' + fmtNum(l.target);
    return l.name + ' ' + fmtNum(l.week_total) + ' of ' + fmtNum(l.target) + (l.unit === 'min' ? ' min' : '');
  }
  function linkChip(l) {
    if (l.kind === 'less') return chip(linkText(l), Number(l.week_total) > Number(l.target) ? 'watch' : 'plain');
    return chip(linkText(l), 'on');
  }

  // Chips of an entry: the goals it counts toward, with the week's total up to it.
  function entryChips(e) {
    var out = [];
    if (e.kind === 'exercise' && e.running) out.push(chip('Timer running since ' + clock(e.at), 'plain'));
    (e.goals || []).forEach(function (l) { var f = fillLink(l, e.at); if (f) out.push(linkChip(f)); });
    if (e.kind === 'exercise' && !e.running && !out.length && !e.minutes) out.push(chip('No duration', 'plain'));
    return out;
  }

  // ---------------------------------------------------------------- screens and the hash
  var SCREENS = {};
  Array.prototype.forEach.call(document.querySelectorAll('[data-screen]'), function (el) { SCREENS[el.getAttribute('data-screen')] = el; });
  var current = null;

  function route() {
    var hash = (location.hash || '').replace(/^#/, '');
    var name = hash.split('/')[0] || 'today', arg = hash.split('/')[1];
    if (name === 'entry') { name = 'manual'; }
    if (!SCREENS[name]) name = 'today';
    var enter = ENTER[name];
    if (enter && enter(arg, hash) === false) return;      // the screen sent us elsewhere
    Object.keys(SCREENS).forEach(function (k) { SCREENS[k].hidden = k !== name; });
    if (current !== hash) window.scrollTo(0, 0);
    current = hash;
    var h1 = SCREENS[name].querySelector('h1');
    document.title = (name === 'today' ? 'Health tracker' : (h1 ? h1.textContent + ' · Health tracker' : 'Health tracker'));
  }
  function go(hash) { if (location.hash === '#' + hash) route(); else location.hash = hash; }
  var ENTER = {};

  // ---------------------------------------------------------------- the cards of board 7
  var HOLD = $('state-cards');
  function card(name) { return document.querySelector('[data-state="' + name + '"]'); }
  var slowTimer = null;
  function putState(slot, name, opts) {
    opts = opts || {};
    clearState(slot);
    if (!name) return null;
    var c = card(name);
    if (!c) return null;
    var title = c.querySelector('.js-title'), text = c.querySelector('.js-text'), cancel = c.querySelector('.js-cancel'), retry = c.querySelector('.js-retry');
    if (title && opts.title) title.textContent = opts.title;
    if (text && opts.text !== undefined) text.textContent = opts.text;
    if (cancel) { show(cancel, !!opts.cancel); cancel.onclick = opts.cancel || null; }
    if (retry) { show(retry, !!opts.retry); retry.onclick = opts.retry || null; }
    if (name === 'loading') {
      var sk = c.querySelector('.js-skeletons'), slow = c.querySelector('.js-slow');
      clear(sk);
      (opts.skeletons || [72]).forEach(function (px, i) { sk.appendChild(h('div', { class: 'sk', 'aria-hidden': 'true', style: 'height: ' + px + 'px; animation-delay: ' + (i * 0.15) + 's' })); });
      show(slow, false);
      clearTimeout(slowTimer);
      if (opts.slow !== false) slowTimer = setTimeout(function () { show(slow, true); }, 12000);
    }
    slot.appendChild(c);
    return c;
  }
  function clearState(slot) {
    clearTimeout(slowTimer);
    Array.prototype.slice.call(slot.querySelectorAll('[data-state]')).forEach(function (c) { HOLD.appendChild(c); });
  }
  // A failure of Claude (or of the connection) in place on a screen.
  function failState(slot, err, retry) {
    var map = { claude_signed_out: 'signed-out', claude_usage_limit: 'usage-limit', offline: 'offline' };
    if (map[err.code]) return putState(slot, map[err.code], { text: err.code === 'offline' ? 'Your words are still in the box. Send stays off until the phone is back online.' : undefined });
    var title = 'Claude did not answer', text = err.message;
    if (err.code === 'claude_timeout') { title = 'Claude did not answer in time'; text = 'It stops by itself at 45 seconds, and nothing was saved.'; }
    else if (err.code === 'bad_request') { title = 'That could not be sent'; }
    return putState(slot, 'claude-error', { title: title, text: text, retry: retry });
  }

  // ================================================================ 1 Today
  var REM = { status: null };   // what the reminder card shows after Done or Skip, until the next day

  ENTER.today = function () { loadToday(); };

  function loadToday() {
    var err = $('t-err');
    return Promise.all([api('GET', '/api/today'), api('GET', '/api/week'), api('GET', '/api/goals'), api('GET', '/api/reminders')]).then(function (res) {
      APP.today = res[0]; APP.week = res[1]; APP.goals = res[2].goals || []; APP.reminders = res[3].reminders || [];
    }).then(function () {
      show(err, false);
      renderToday();
    }, function (e) {
      err.textContent = e.code === 'offline' ? 'No connection. Today shows again when the phone is back online.' : e.message;
      show(err, true);
    });
  }

  function renderToday() {
    var t = APP.today, goals = APP.goals || [], first = goals.length === 0;
    $('t-date').textContent = dayName(t.date);
    $('t-sub').textContent = t.target_date ? targetText(t.target_date) : ((t.entries || []).length ? '' : 'Nothing logged yet.');
    show($('t-sub'), !!$('t-sub').textContent);
    var open = card('first-open');
    show(open, first);
    show($('t-ask'), !first || (t.entries || []).length > 0);
    $('tr-goals').textContent = first ? 'None yet' : plural(goals.length, 'goal', 'goals');
    $('tr-rems').textContent = (APP.reminders || []).length ? plural(APP.reminders.length, 'reminder', 'reminders') : 'None yet';
    renderReminder();
    renderWeek();
    renderWeight();
    renderLog();
    var left = $('t-left');
    show(left, !$('t-reminder').hidden || !$('t-week').hidden || !$('t-weight').hidden);
  }

  // "Blood test on Mar 9, 90 days away."
  function targetText(d) {
    var on = parseAt(d.date), n = d.days_away;
    var when = n > 1 ? n + ' days away' : n === 1 ? 'tomorrow' : n === 0 ? 'today' : n === -1 ? 'yesterday' : (-n) + ' days ago';
    return d.label + ' on ' + MON[on.getMonth()] + ' ' + on.getDate() + ', ' + when + '.';
  }

  // -- the reminder that is due (spec/plan.md, "Reminders")
  function remGoal(r) { return r && r.goal_id ? goalById(r.goal_id) : null; }
  function evening(r) { return (r.time || '') >= '17:00'; }
  function nextDayText(r) {
    var wd = (parseAt(APP.today.date).getDay() + 6) % 7, days = r.days || [];
    for (var i = 1; i <= 7; i++) {
      var d = (wd + i) % 7;
      if (days.indexOf(d) >= 0) return i === 1 ? 'tomorrow' : 'on ' + ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'][d];
    }
    return 'on its next day';
  }

  function renderReminder() {
    var sec = $('t-reminder'), t = APP.today;
    var st = REM.status && REM.status.date === t.date ? REM.status : null;
    var r = st ? st.reminder : t.reminder;
    show($('rem-err'), false);
    if (!r) { show(sec, false); return; }
    show(sec, true);
    var g = remGoal(r), row = g ? rowOf(g.id) : null;
    $('rem-kicker').textContent = 'Your reminder, ' + clockHM(r.time);
    $('next-h').textContent = r.title;
    var line;
    if (g && row && g.kind !== 'number' && !st) line = 'For your goal ' + g.name + ': ' + row.total + ' so far this week.';
    else if (g) line = 'For your goal ' + g.name + '.';
    else line = daysText(r.days) + ', ' + clockHM(r.time) + '.';
    $('rem-text').textContent = line;
    show($('rem-text'), true);
    $('rem-do').textContent = 'Done';
    $('rem-skip').textContent = evening(r) ? 'Skip tonight' : 'Skip today';
    show($('rem-actions'), !st);
    show($('rem-done'), !!st && st.kind === 'done');
    show($('rem-skipped'), !!st && st.kind === 'skipped');
    if (st && st.kind === 'done') $('rem-done-text').textContent = st.text;
    if (st && st.kind === 'skipped') $('rem-skipped-text').textContent = (evening(r) ? 'Skipped tonight.' : 'Skipped for today.') + ' It shows again ' + nextDayText(r) + ' at ' + clockHM(r.time) + '.';
  }

  function remFail(e) { $('rem-err').textContent = e.message; show($('rem-err'), true); }

  // Done: with a tap title it logs that entry at once; for a goal without one it leads to logging
  // it; for a reminder the user wrote, or one for a goal to do less of, it puts it away for the day.
  $('rem-do').addEventListener('click', function () {
    var r = APP.today.reminder, at = nowStr(), entry = null, g = remGoal(r);
    if (!r) return;
    if (g && r.tap) entry = { kind: 'exercise', at: at, title: r.tap, source: 'tap', goals: [{ id: g.id, amount: 1 }] };
    else if (g && g.kind === 'more') { go('tell'); return; }
    else if (g && g.kind === 'number') { openWeight(); return; }
    var work = entry ? api('POST', '/api/entries', entry) : api('POST', '/api/reminders/' + r.id + '/skip', { date: APP.today.date });
    work.then(function (made) {
      var text = 'Done for today.';
      if (entry) {
        var l = ((made && made.goals) || []).filter(function (x) { return x.id === g.id; })[0];
        text = 'Logged at ' + clock(made.at) + '.';
        if (l && l.kind === 'more') text += ' ' + l.name + ' is ' + fmtNum(l.week_total) + ' of ' + fmtNum(l.target) + ' ' + l.unit + ' this week.';
      }
      REM.status = { date: APP.today.date, reminder: r, kind: 'done', entry: entry ? made : null, text: text };
      loadToday();
    }, remFail);
  });
  $('rem-skip').addEventListener('click', function () {
    var r = APP.today.reminder;
    if (!r) return;
    api('POST', '/api/reminders/' + r.id + '/skip', { date: APP.today.date }).then(function () {
      REM.status = { date: APP.today.date, reminder: r, kind: 'skipped' };
      loadToday();
    }, remFail);
  });
  function undoReminder() {
    var st = REM.status;
    if (!st) return;
    var work = st.entry ? api('DELETE', '/api/entries/' + st.entry.id) : api('DELETE', '/api/reminders/' + st.reminder.id + '/skip?date=' + st.date);
    work.then(function () { REM.status = null; loadToday(); }, remFail);
  }
  $('rem-undo-done').addEventListener('click', undoReminder);
  $('rem-undo-skip').addEventListener('click', undoReminder);

  // -- the week grid: one row for each goal to do more or less of; a number goal is the weight card
  function renderWeek() {
    var w = APP.week, rows = clear($('wk-rows'));
    var list = ((w && w.rows) || []).filter(function (r) { return r.kind !== 'number'; });
    show($('t-week'), list.length > 0);
    var head = $('wk-head').children, idx = w && w.today ? (parseAt(w.today).getDay() + 6) % 7 : -1;
    for (var i = 1; i < head.length; i++) head[i].className = (i - 1 === idx) ? 'now' : '';
    var NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
    var SAY = { on: 'on track', off: 'over a limit', due: 'due today', missed: 'missed', plan: 'reminder set', none: 'nothing' };
    list.forEach(function (r) {
      var said = r.days.map(function (d, i) { return NAMES[i] + ' ' + SAY[d]; }).join(', ');
      var row = h('div', { class: 'grid-row wk-row', role: 'listitem', 'aria-label': r.name + ', ' + r.total + '. ' + said }, [
        h('div', { class: 'col' }, [h('span', { style: 'font-size: 14px; line-height: 20px; font-weight: 600', text: r.name }),
          h('span', { class: 'num', style: 'font-size: 12px; line-height: 16px; color: #4A5852', text: r.total })])
      ]);
      r.days.forEach(function (d) { row.appendChild(h('span', { class: 'cell ' + d, 'aria-hidden': 'true' })); });
      rows.appendChild(row);
    });
  }

  // -- the weight card
  function renderWeight() {
    var w = APP.today.weight;
    var spark = $('wt-spark');
    show($('t-weight'), (APP.goals || []).some(function (g) { return g.kind === 'number'; }));
    if (!w) {
      $('wt-h').textContent = 'Weight';
      $('wt-value').textContent = 'No weight yet';
      $('wt-delta').textContent = 'Log one in the morning, before breakfast.';
      show(spark, false);
    } else {
      var last = w.series && w.series.length ? w.series[w.series.length - 1].date : APP.today.date;
      $('wt-h').textContent = last === APP.today.date ? 'Weight, this morning' : 'Weight, ' + dayName(last);
      $('wt-value').textContent = w.pounds.toFixed(1) + ' lb';
      var since = '', fd = w.first_date;
      if (fd) {
        var days = Math.round((parseAt(APP.today.date) - parseAt(fd)) / 86400000);
        since = days >= 0 && days < 7 ? WD_LONG[parseAt(fd).getDay()] : MON[parseAt(fd).getMonth()] + ' ' + parseAt(fd).getDate();
      }
      var ch = w.change, txt = '';
      if (ch === null || ch === undefined || !fd || fd === APP.today.date) txt = '';
      else if (ch < 0) txt = 'Down ' + Math.abs(ch).toFixed(1) + ' lb since your first weigh-in, ' + since + '.';
      else if (ch > 0) txt = 'Up ' + ch.toFixed(1) + ' lb since your first weigh-in, ' + since + '.';
      else txt = 'Same as your first weigh-in, ' + since + '.';
      $('wt-delta').textContent = txt;
      var pts = (w.series || []).slice(-7);
      show(spark, pts.length > 0);
      if (pts.length) {
        var vals = pts.map(function (s) { return s.pounds; });
        var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), span = Math.max(hi - lo, 1.5);
        var mid = (hi + lo) / 2;
        var xy = pts.map(function (s, i) {
          var x = pts.length === 1 ? 64 : 8 + (56 * i) / (pts.length - 1);
          var y = Math.max(5, Math.min(35, 20 - ((s.pounds - mid) / span) * 30));
          return [Math.round(x * 10) / 10, Math.round(y * 10) / 10];
        });
        $('wt-line').setAttribute('points', xy.map(function (q) { return q.join(','); }).join(' '));
        $('wt-dot').setAttribute('cy', xy[xy.length - 1][1]);
        spark.setAttribute('aria-label', 'Weight over ' + plural(pts.length, 'day', 'days') + ': ' + vals.map(function (v) { return v.toFixed(1); }).join(', '));
      }
    }
    var todays = todaysWeights();
    $('wt-open').textContent = todays.length ? "Change today's weight" : "Log today's weight";
    if ($('wt-form').hidden) show($('wt-open'), true);
  }
  function todaysWeights() { return ((APP.today && APP.today.entries) || []).filter(function (e) { return e.kind === 'weight'; }); }
  function openWeight() {
    var todays = todaysWeights(), w = APP.today && APP.today.weight;
    $('wt-in').value = todays.length ? todays[0].pounds.toFixed(1) : (w ? w.pounds.toFixed(1) : '');
    $('wt-err').textContent = '';
    show($('wt-form'), true); show($('wt-open'), false);
    $('wt-in').focus();
  }
  function closeWeight() { show($('wt-form'), false); show($('wt-open'), true); $('wt-err').textContent = ''; }
  $('wt-open').addEventListener('click', openWeight);
  $('wt-cancel').addEventListener('click', closeWeight);
  $('wt-in').addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); saveWeight(); } });
  $('wt-save').addEventListener('click', saveWeight);
  function saveWeight() {
    var v = parseFloat($('wt-in').value);
    if (!(v >= 80 && v <= 500)) { $('wt-err').textContent = 'Enter a weight between 80 and 500 lb.'; return; }
    v = Math.round(v * 10) / 10;
    var todays = todaysWeights();
    var work = todays.length ? api('PATCH', '/api/entries/' + todays[0].id, { pounds: v, title: 'Weight, ' + v.toFixed(1) + ' lb' })
      : api('POST', '/api/entries', { kind: 'weight', at: nowStr(), pounds: v, source: 'typed' });
    work.then(function () { closeWeight(); loadToday(); }, function (e) { $('wt-err').textContent = e.message; });
  }

  // -- today's log
  function renderLog() {
    var t = APP.today, list = clear($('t-log')), entries = t.entries || [];
    var meals = 0, drinks = 0;
    entries.forEach(function (e) { if (e.kind === 'meal') meals++; if (e.kind === 'drink') drinks++; });
    var moving = (t.summary && t.summary.moving_minutes) || 0;
    $('t-summary').textContent = plural(meals, 'meal', 'meals') + ', ' + plural(drinks, 'drink', 'drinks') + ', ' + moving + ' min moving';
    var first = !(APP.goals || []).length;
    show(card('empty-day'), entries.length === 0 && !first);
    show($('t-log-empty'), entries.length === 0 && first);
    show($('t-summary'), entries.length > 0);
    entries.forEach(function (e) {
      var src = SOURCE[e.source] || 'Typed';
      if (e.ai && e.ai.proposed) src += e.ai.edited ? ', Claude, edited' : ', Claude';
      var what = h('div', { class: 'what' }, [
        h('button', { class: 'edit', type: 'button', 'aria-label': 'Edit ' + e.title, onclick: function () { go('entry/' + e.id); } }, [h('p', { class: 'title', text: e.title })])
      ]);
      var chips = entryChips(e);
      if (chips.length) what.appendChild(h('div', { class: 'chips' }, chips));
      if (e.line) what.appendChild(h('p', { class: 'sub', text: e.line }));
      if (e.kind === 'exercise' && e.running) {
        var mins = Math.max(1, Math.min(300, minutesBetween(e.at, nowStr())));
        what.appendChild(h('div', { class: 'wrap' }, [
          h('button', { class: 'b btn s primary', type: 'button', text: 'Stop, ' + mins + ' min', onclick: function () { stopTimer(e); } })
        ]));
      }
      list.appendChild(h('li', null, [
        h('div', { class: 'when' }, [clock(e.at), h('br'), src]),
        what
      ]));
    });
  }
  function stopTimer(e) {
    var mins = Math.max(1, Math.min(300, minutesBetween(e.at, nowStr())));
    var title = /\bmin\b/.test(e.title) ? e.title : e.title + ', ' + mins + ' min';
    api('PATCH', '/api/entries/' + e.id, { running: false, minutes: mins, title: title }).then(loadToday, function (x) {
      $('t-err').textContent = x.message; show($('t-err'), true);
    });
  }
  // ================================================================ 2 Your goals
  var GO = { panel: '', editing: null, goals: [], common: [], date: null, sug: null, picked: {}, busy: false };

  ENTER.goals = function () { loadGoals(); };

  function loadGoals() {
    return Promise.all([api('GET', '/api/goals'), api('GET', '/api/goals/common'), api('GET', '/api/target-date')]).then(function (res) {
      GO.goals = res[0].goals || []; APP.goals = GO.goals; GO.common = res[1].common || []; GO.date = res[2].target_date || null;
      show($('g-list-err'), false);
      renderGoals();
    }, function (e) { $('g-list-err').textContent = e.message; show($('g-list-err'), true); });
  }
  function goalNote(text) { $('g-note').textContent = text || ''; show($('g-note'), !!text); }
  function goalsHas(name) { var n = (name || '').trim().toLowerCase(); return GO.goals.some(function (g) { return g.name.toLowerCase() === n; }); }

  function renderGoals() {
    var n = GO.goals.length, list = clear($('g-list'));
    $('g-intro').textContent = n === 0
      ? 'Goals decide what Today shows for your week and what Claude checks your entries against. You start with none.'
      : 'Today shows one row per goal, in this order. Claude checks your entries against these goals and nothing else.';
    $('list-h').textContent = n === 0 ? 'No goals yet' : plural(n, 'goal', 'goals');
    show($('g-none'), n === 0);
    GO.goals.forEach(function (g, i) {
      list.appendChild(h('li', null, [
        h('div', { class: 'col g2' }, [h('span', { class: 'n', text: g.name }), h('span', { class: 'rule', text: g.rule }),
          g.counts ? h('span', { class: 'cnt', text: 'Counts: ' + g.counts }) : null]),
        h('div', { class: 'acts' }, [
          h('button', { class: 'b btn s secondary', type: 'button', disabled: i === 0, 'aria-label': 'Move ' + g.name + ' up', text: 'Move up', onclick: function () { moveUp(i); } }),
          h('button', { class: 'b btn s secondary', type: 'button', 'aria-label': 'Edit ' + g.name, text: 'Edit', onclick: function () { editGoal(g); } }),
          h('button', { class: 'b btn s secondary', type: 'button', 'aria-label': 'Remove ' + g.name, text: 'Remove', onclick: function () { removeGoal(g); } })
        ])
      ]));
    });
    show($('g-rem-link'), n > 0);
    // the three ways to add one
    [['own', 'g-own-open', 'g-own'], ['notes', 'g-notes-open', 'g-notes-panel'], ['common', 'g-common-open', 'g-common-panel']].forEach(function (x) {
      $(x[1]).setAttribute('aria-expanded', GO.panel === x[0] ? 'true' : 'false');
      show($(x[2]), GO.panel === x[0]);
    });
    $('g-own-title').textContent = GO.editing ? 'Edit goal' : 'Write your own';
    $('g-save').textContent = GO.editing ? 'Save changes' : 'Add goal';
    goalKind();
    renderSuggestions();
    var common = clear($('g-common'));
    GO.common.forEach(function (c) {
      var added = c.added || goalsHas(c.name);
      common.appendChild(h('li', null, [
        h('div', { class: 'grow col g2' }, [h('span', { class: 't', text: c.name }), h('span', { class: 'w', text: c.rule })]),
        h('button', { class: 'b btn s add', type: 'button', disabled: added, 'aria-label': added ? c.name + ' is in your goals' : 'Add ' + c.name, text: added ? 'Added' : 'Add',
          onclick: function () { addCommon(c); } })
      ]));
    });
    var d = GO.date;
    show($('d-has'), !!d); show($('d-none'), !d);
    if (d) $('d-text').textContent = dateText(d);
  }

  function dateText(d) {
    var on = parseAt(d.date), n = d.days_away;
    var when = n > 1 ? n + ' days away' : n === 1 ? 'tomorrow' : n === 0 ? 'today' : (-n) + (n === -1 ? ' day ago' : ' days ago');
    return d.label + ', ' + MON[on.getMonth()] + ' ' + on.getDate() + ', ' + on.getFullYear() + ' (' + when + ')';
  }

  function openPanel(name) {
    var open = GO.panel === name;
    GO.panel = open ? '' : name;
    if (name !== 'own' || open) { GO.editing = null; resetGoalForm(); }
    $('g-err').textContent = '';
    goalNote('');
    renderGoals();
  }
  $('g-own-open').addEventListener('click', function () { openPanel('own'); });
  $('g-notes-open').addEventListener('click', function () { openPanel('notes'); });
  $('g-common-open').addEventListener('click', function () { openPanel('common'); });

  // -- write your own, or edit one
  function resetGoalForm(g) {
    g = g || {};
    $('g-name').value = g.name || '';
    var kind = g.kind || 'more';
    Array.prototype.forEach.call(document.querySelectorAll('input[name="g-kind"]'), function (el) { el.checked = el.value === kind; });
    $('g-target').value = g.kind && g.kind !== 'number' && g.target !== null && g.target !== undefined ? String(g.target) : '';
    $('g-unit').value = g.kind && g.kind !== 'number' ? g.unit : '';
    $('g-nunit').value = g.kind === 'number' ? g.unit : '';
    var dir = g.direction || 'down';
    Array.prototype.forEach.call(document.querySelectorAll('input[name="g-dir"]'), function (el) { el.checked = el.value === dir; });
    $('g-counts').value = g.counts || '';
    $('g-err').textContent = '';
  }
  function goalKindVal() { var el = document.querySelector('input[name="g-kind"]:checked'); return el ? el.value : 'more'; }
  function goalKind() {
    var k = goalKindVal();
    show($('g-count-f'), k !== 'number');
    show($('g-number-f'), k === 'number');
    $('g-target-l').textContent = k === 'less' ? 'At most, per week' : 'At least, per week';
  }
  Array.prototype.forEach.call(document.querySelectorAll('input[name="g-kind"]'), function (el) { el.addEventListener('change', function () { $('g-err').textContent = ''; goalKind(); }); });
  ['g-name', 'g-target', 'g-unit', 'g-nunit', 'g-counts'].forEach(function (id) { $(id).addEventListener('input', function () { $('g-err').textContent = ''; }); });
  $('g-cancel').addEventListener('click', function () { GO.panel = ''; GO.editing = null; resetGoalForm(); renderGoals(); });
  $('g-own').addEventListener('submit', function (ev) {
    ev.preventDefault();
    var name = $('g-name').value.trim(), kind = goalKindVal(), body = { name: name, kind: kind, counts: $('g-counts').value.trim() };
    if (!name) { $('g-err').textContent = 'Give the goal a name.'; return; }
    if (kind === 'number') {
      if (!$('g-nunit').value.trim()) { $('g-err').textContent = 'Enter a unit, such as lb.'; return; }
      body.unit = $('g-nunit').value.trim();
      body.direction = (document.querySelector('input[name="g-dir"]:checked') || {}).value || 'down';
    } else {
      var raw = $('g-target').value.trim(), v = Number(raw);
      if (raw === '' || !(v >= 0 && v <= 10000) || Math.floor(v) !== v) { $('g-err').textContent = 'Enter a whole number from 0 to 10000.'; return; }
      if (!$('g-unit').value.trim()) { $('g-err').textContent = 'Enter a unit, such as min or servings.'; return; }
      body.target = v; body.unit = $('g-unit').value.trim();
    }
    var editing = GO.editing;
    var work = editing ? api('PATCH', '/api/goals/' + editing.id, body) : api('POST', '/api/goals', body);
    work.then(function (g) {
      GO.panel = ''; GO.editing = null; resetGoalForm();
      return loadGoals().then(function () { goalNote(editing ? 'Saved changes to ' + g.name + '.' : 'Added ' + g.name + '.'); });
    }, function (e) { $('g-err').textContent = e.message; });
  });
  function editGoal(g) {
    GO.panel = 'own'; GO.editing = g;
    resetGoalForm(g);
    goalNote('');
    renderGoals();
    $('g-name').focus();
  }
  function moveUp(i) {
    if (i < 1) return;
    var ids = GO.goals.map(function (g) { return g.id; }), g = GO.goals[i];
    ids.splice(i - 1, 0, ids.splice(i, 1)[0]);
    api('PUT', '/api/goals/order', { order: ids }).then(function (r) {
      GO.goals = r.goals || []; APP.goals = GO.goals;
      renderGoals();
      goalNote(g.name + ' moved up. Today shows it one row higher.');
    }, function (e) { goalNote(e.message); });
  }
  function removeGoal(g) {
    api('DELETE', '/api/goals/' + g.id).then(function () {
      if (GO.editing && GO.editing.id === g.id) { GO.editing = null; GO.panel = ''; resetGoalForm(); }
      return loadGoals().then(function () { goalNote('Removed ' + g.name + '. Entries already in your log stay.'); });
    }, function (e) { goalNote(e.message); });
  }
  function addCommon(c) {
    api('POST', '/api/goals', { common: c.key }).then(function (g) {
      return loadGoals().then(function () { goalNote('Added ' + g.name + '. Edit it to change the target.'); });
    }, function (e) { goalNote(e.message); });
  }

  // -- suggest from my notes: nothing is stored until the user ticks a goal and adds it
  function renderSuggestions() {
    var s = GO.sug, empty = $('g-notes').value.trim() === '';
    $('g-suggest').disabled = empty || GO.busy;
    show($('g-reading'), GO.busy);
    show($('g-sug-none'), !!s && !GO.busy && !s.error && s.list.length === 0);
    show($('g-sug-some'), !!s && !GO.busy && !s.error && s.list.length > 0);
    if (!s || s.error || GO.busy) return;
    var box = clear($('g-sug-list')), picked = 0;
    s.list.forEach(function (x, i) {
      var already = x.added || goalsHas(x.name), on = !already && !!GO.picked[i];
      if (on) picked += 1;
      var inp = h('input', { type: 'checkbox', checked: on, disabled: already, onchange: function () { GO.picked[i] = inp.checked; renderSuggestions(); } });
      box.appendChild(h('label', { class: 'ck' }, [inp, h('span', { class: 'grow col g2' }, [
        h('span', { class: 'n', text: x.name }), h('span', { class: 'rule', text: x.rule }),
        h('span', { class: 'from', text: already ? 'Already in your goals.' : 'From your words: "' + x.from + '"' })])]));
    });
    $('g-sug-add').disabled = picked === 0;
    $('g-sug-add').textContent = picked === 0 ? 'Tick the goals you want' : 'Add ' + plural(picked, 'goal', 'goals');
  }
  $('g-notes').addEventListener('input', function () { GO.sug = null; GO.picked = {}; clearState($('g-sug-state')); show($('g-sug-err'), false); renderSuggestions(); });
  $('g-suggest').addEventListener('click', function () {
    var notes = $('g-notes').value.trim();
    if (!notes || GO.busy) return;
    GO.busy = true; GO.sug = null; GO.picked = {};
    clearState($('g-sug-state')); show($('g-sug-err'), false); goalNote('');
    renderSuggestions();
    api('POST', '/api/goals/suggest', { notes: notes, now: nowStr() }).then(function (out) {
      GO.busy = false;
      GO.sug = { list: out.suggestions || [] };
      renderSuggestions();
    }, function (e) {
      GO.busy = false;
      GO.sug = { list: [], error: e };
      renderSuggestions();
      if (e.code === 'bad_request') { $('g-sug-err').textContent = e.message; show($('g-sug-err'), true); }
      else failState($('g-sug-state'), e, function () { $('g-suggest').click(); });
    });
  });
  $('g-sug-add').addEventListener('click', function () {
    var s = GO.sug;
    if (!s) return;
    var list = s.list.filter(function (x, i) { return GO.picked[i] && !x.added && !goalsHas(x.name); });
    if (!list.length) return;
    var btn = this;
    btn.disabled = true;
    list.reduce(function (pr, x) {
      return pr.then(function () {
        var body = { name: x.name, kind: x.kind, unit: x.unit, counts: x.counts || '' };
        if (x.kind === 'number') body.direction = x.direction || 'down'; else body.target = x.target;
        return api('POST', '/api/goals', body);
      });
    }, Promise.resolve()).then(function () {
      GO.panel = ''; GO.sug = null; GO.picked = {}; $('g-notes').value = '';
      return loadGoals().then(function () { goalNote('Added ' + plural(list.length, 'goal', 'goals') + ' from your notes. Edit any of them below.'); });
    }, function (e) { btn.disabled = false; $('g-sug-err').textContent = e.message; show($('g-sug-err'), true); loadGoals(); });
  });

  // -- a date to work toward
  $('d-open').addEventListener('click', function () { show($('d-form'), true); show($('d-open'), false); $('d-err').textContent = ''; $('d-label').focus(); });
  $('d-cancel').addEventListener('click', function () { show($('d-form'), false); show($('d-open'), true); $('d-err').textContent = ''; });
  ['d-label', 'd-date'].forEach(function (id) { $(id).addEventListener('input', function () { $('d-err').textContent = ''; }); });
  $('d-form').addEventListener('submit', function (ev) {
    ev.preventDefault();
    var label = $('d-label').value.trim(), date = $('d-date').value;
    if (!label || !date) { $('d-err').textContent = 'Enter what it is and pick a date.'; return; }
    api('PUT', '/api/target-date', { label: label, date: date, now: nowStr() }).then(function (r) {
      GO.date = r.target_date; show($('d-form'), false); show($('d-open'), true); $('d-label').value = ''; $('d-date').value = '';
      renderGoals();
    }, function (e) { $('d-err').textContent = e.message; });
  });
  $('d-remove').addEventListener('click', function () {
    api('DELETE', '/api/target-date').then(function () { GO.date = null; renderGoals(); }, function (e) { goalNote(e.message); });
  });

  // ================================================================ 2 Tell Claude
  var TELL = { text: load('tell.text') || '', photo: null };
  var words = $('words');
  words.value = TELL.text;

  ENTER.tell = function () { renderTell(); };
  function renderTell() {
    var empty = words.value.trim() === '', offline = navigator.onLine === false;
    $('words-clear').disabled = empty;
    $('tell-send').disabled = empty || offline;
    $('tell-foot').textContent = offline ? 'Send stays off until the phone is back online.' : (empty ? 'Write something first, then send.' : 'Nothing is saved until you tap Save on the next screen.');
    if (offline) putState($('tell-state'), 'offline'); else clearState($('tell-state'));
    var ph = TELL.photo;
    show($('tell-photo'), !!ph);
    if (ph) $('tell-photo-img').src = ph.dataUrl;
    $('tell-intro').textContent = ph ? 'Add a detail to your photo: a size, a time, or what the photo cannot show.' : 'Write what you ate, drank or did. One sentence can hold several things, and can correct something already logged.';
    show($('tell-examples'), !ph);
    words.placeholder = ph ? 'Beef noodle soup, large bowl, around 1' : 'Salmon and half a bowl of rice for lunch, then a 20 minute walk';
  }
  words.addEventListener('input', function () { TELL.text = words.value; store('tell.text', TELL.text); renderTell(); });
  $('words-clear').addEventListener('click', function () { words.value = ''; TELL.text = ''; store('tell.text'); renderTell(); words.focus(); });
  Array.prototype.forEach.call(document.querySelectorAll('[data-example]'), function (b) {
    b.addEventListener('click', function () { words.value = b.getAttribute('data-example'); TELL.text = words.value; store('tell.text', TELL.text); renderTell(); });
  });
  $('tell-photo-drop').addEventListener('click', function () { TELL.photo = null; renderTell(); });
  $('tell-send').addEventListener('click', function () {
    var text = words.value.trim();
    if (!text || navigator.onLine === false) { renderTell(); return; }
    if (TELL.photo) { PH = TELL.photo; PH.text = text; TELL.photo = null; startPhoto(); return; }
    startPropose(text);
  });

  // ================================================================ proposals (shared by Review and photo)
  // An item is one proposal on screen, with what the user did to it.
  function makeItem(p, i, photoAt) {
    var it = { i: i, p: p, op: p.op, removed: false, editing: false, title: null, at: null, pick: null, touched: false };
    var e = p.entry || {};
    if (p.op === 'create' && e.kind === 'exercise' && (e.running || e.minutes === null || e.minutes === undefined) && /walk/i.test(e.title || '')) {
      it.ask = true;
      it.end = e.running ? 'going' : 'unknown';
      // The pace decides whether the walk counts toward a goal counted in minutes.
      var links = e.goals || [], linked = links.filter(function (l) { var g = goalById(l.id); return g && g.unit === 'min'; })[0];
      it.minGoal = linked ? goalById(linked.id) : (APP.goals || []).filter(function (g) { return g.kind === 'more' && g.unit === 'min'; })[0] || null;
      it.pace = linked ? 'brisk' : (links.length || !it.minGoal ? null : 'easy');
      var guess = minutesBetween(e.at || photoAt || nowStr(), nowStr());
      it.mins = guess >= 1 && guess <= 300 ? String(guess) : '';
      it.minsErr = '';
      it.base = { end: it.end, pace: it.pace };
    }
    if (p.choice && p.choice.options && p.choice.options.length) it.pick = p.choice.guess;
    return it;
  }

  // The entry (create) or patch (update) as it would be saved, and whether the user changed it.
  function finalOf(it) {
    var p = it.p, edited = false, out;
    if (it.op === 'create') {
      out = JSON.parse(JSON.stringify(p.entry));
      if (p.choice && it.pick !== null && it.pick !== p.choice.guess) {
        var opt = p.choice.options[it.pick];
        if (opt && opt.patch) Object.keys(opt.patch).forEach(function (k) { out[k] = opt.patch[k]; });
        edited = true;
      }
      if (it.ask) {
        if (it.end !== it.base.end || it.pace !== it.base.pace) edited = true;
        var m = parseInt(it.mins, 10);
        if (it.end === 'going') { out.running = true; out.minutes = null; }
        else if (it.end === 'unknown') { out.running = false; out.minutes = null; }
        else { out.running = false; out.minutes = m; edited = true; if (m && !/\bmin\b/.test(out.title || '')) out.title = (out.title || 'Walk') + ', ' + m + ' min'; }
        if (it.pace && it.minGoal) {
          var mg = it.minGoal.id;
          out.goals = (out.goals || []).filter(function (l) { return l.id !== mg; });
          if (it.pace === 'brisk') out.goals.push({ id: mg, amount: out.minutes || 0 });
        }
        if (edited) out.line = exerciseLine(it, out);
      }
    } else {
      out = JSON.parse(JSON.stringify(p.patch || {}));
    }
    if (it.title !== null && it.title.trim() !== (it.op === 'create' ? p.entry.title : p.entry.title)) { out.title = it.title.trim(); edited = true; }
    if (it.at !== null && it.op === 'create' && it.at !== (out.at || '').slice(11, 16)) { out.at = (out.at || nowStr()).slice(0, 11) + it.at; edited = true; }
    return { data: out, edited: edited };
  }

  function exerciseLine(it, e) {
    var g = it.minGoal, m = parseInt(it.mins, 10);
    if (!(APP.goals || []).length) return '';
    var base = g && rowOf(g.id) && inWeek(e.at || nowStr()) ? Number(rowOf(g.id).count) || 0 : 0;
    if (it.end === 'going') return 'A timer starts from the photo\'s time. End it with one tap on Today, or with a second photo when you are back.';
    if (it.end === 'unknown') return 'Saved as a walk with no minutes. It shows in your log but adds nothing to ' + (g ? g.name : 'your goals') + '.';
    if (!(m >= 1 && m <= 300)) return 'Enter the minutes and I will count them toward this week.';
    if (g && it.pace === 'brisk') return m + ' brisk minutes brings ' + g.name + ' to ' + fmtNum(base + m) + ' of ' + fmtNum(g.target) + ' for the week.';
    if (g && it.pace === 'easy') return 'Your ' + g.name + ' goal counts brisk walks only, so it stays at ' + fmtNum(base) + ' of ' + fmtNum(g.target) + '.';
    var names = (e.goals || []).map(function (l) { var x = goalById(l.id); return x ? x.name : null; }).filter(Boolean);
    return names.length ? names.join(' and ') + ' for ' + WD_LONG[parseAt(e.at || nowStr()).getDay()] + '.' : '';
  }

  // "Was: 15 min." for a correction.
  function wasText(before, after) {
    if (!before) return '';
    if (before.minutes !== after.minutes && before.kind === 'exercise') return 'Was: ' + (before.minutes ? before.minutes + ' min' : 'no duration') + '.';
    if (before.pounds !== after.pounds && before.kind === 'weight') return 'Was: ' + before.pounds.toFixed(1) + ' lb.';
    if (before.title !== after.title) return 'Was: ' + before.title + '.';
    if (before.at !== after.at) return 'Was: ' + whenText(before.at) + '.';
    return '';
  }

  function radios(name, opts, current, pick) {
    return h('div', { class: 'wrap' }, opts.map(function (o) {
      var inp = h('input', { type: 'radio', name: name, value: o[0], checked: current === o[0], onchange: function () { pick(o[0]); } });
      return h('label', { class: 'r' }, [inp, h('span', { text: o[1] })]);
    }));
  }

  // One proposal as a card. `ctx` is the screen: {items, rerender, photo}.
  function proposalCard(it, ctx) {
    var p = it.p, fin = finalOf(it), e = it.op === 'create' ? fin.data : Object.assign({}, p.entry, fin.data);
    var title = e.title || (p.before && p.before.title) || '';
    var art = h('article', { class: 'card', style: 'padding: 12px 16px 16px; gap: 8px' });
    if (it.removed) {
      art.appendChild(h('div', { class: 'row', style: 'gap: 12px; min-height: 44px' }, [
        h('p', { class: 'sub grow', text: 'Removed: ' + title }),
        h('button', { class: 'b btn s secondary', type: 'button', text: 'Undo', onclick: function () { it.removed = false; ctx.rerender(); } })
      ]));
      return art;
    }
    var change = it.op === 'update';
    art.appendChild(h('div', { class: 'card-top' }, [
      h('span', { class: 'pill' + (change ? ' change' : ''), text: change ? 'Change' : (KIND_NEW[e.kind] || 'New entry') }),
      h('span', { class: 'grow' }),
      h('button', { class: 'b btn s secondary', type: 'button', 'aria-label': (it.editing ? 'Finish editing ' : 'Edit ') + title, text: it.editing ? 'Done' : 'Edit',
        onclick: function () { it.editing = !it.editing; ctx.rerender(); } }),
      h('button', { class: 'b btn s secondary', type: 'button', 'aria-label': 'Remove ' + title, text: 'Remove',
        onclick: function () { it.removed = true; it.editing = false; ctx.rerender(); } })
    ]));
    if (it.editing) {
      var tid = 'title-' + ctx.key + '-' + it.i, aid = 'at-' + ctx.key + '-' + it.i;
      var tIn = h('input', { id: tid, class: 'input', type: 'text', value: title, maxlength: '200', style: 'width: 100%',
        oninput: function () { it.title = tIn.value; } });
      art.appendChild(h('div', { class: 'col g6' }, [h('label', { for: tid, class: 'label', text: 'What it was' }), tIn]));
      if (!change) {
        var aIn = h('input', { id: aid, class: 'input', type: 'time', value: (e.at || '').slice(11, 16), style: 'width: 160px',
          onchange: function () { if (aIn.value) it.at = aIn.value; } });
        art.appendChild(h('div', { class: 'col g6' }, [h('label', { for: aid, class: 'label', text: 'Time' }), aIn]));
      }
      setTimeout(function () { var el = $(tid); if (el && document.activeElement !== el) el.focus(); }, 0);
    } else {
      var titleEl = h('h2', { class: 'h2p', text: title });
      art.appendChild(titleEl);
    }
    var when = whenText(e.at || nowStr());
    if (change) { var was = wasText(p.before, e); when += was ? '. ' + was : ''; }
    else if (ctx.photo && ctx.photoAt && e.at === ctx.photoAt) when = (e.kind === 'exercise' && e.running ? whenText(e.at).replace(', ', ', from about ') : when) + " (the photo's time)";
    art.appendChild(h('p', { class: 'sub num', text: when }));

    if (p.choice && p.choice.options && p.choice.options.length) {
      var ch = p.choice, guessLabel = (ch.options[ch.guess] || {}).label || '';
      art.appendChild(h('fieldset', { style: 'margin-top: 4px' }, [
        h('legend', { text: ch.question }),
        radios('choice-' + ctx.key + '-' + it.i, ch.options.map(function (o, k) { return [String(k), o.label]; }), String(it.pick), function (v) { it.pick = parseInt(v, 10); it.touched = true; ctx.rerender(); }),
        h('p', { class: 'small', style: 'margin-top: 8px', text: it.pick !== ch.guess ? "Your answer replaced Claude's guess. The entry is marked as edited." : 'Claude guessed ' + guessLabel.toLowerCase() + '. Your answer replaces the guess.' })
      ]));
    }
    if (it.ask) {
      art.appendChild(h('fieldset', { style: 'margin-top: 4px' }, [
        h('legend', { text: 'Is the walk over?' }),
        radios('end-' + ctx.key + '-' + it.i, [['going', 'Still going'], ['ended', 'It ended'], ['unknown', "Don't know"]], it.end, function (v) { it.end = v; it.minsErr = ''; ctx.rerender(); })
      ]));
      if (it.end === 'ended') {
        var mid = 'mins-' + ctx.key + '-' + it.i, eid = mid + '-err';
        var mIn = h('input', { id: mid, class: 'input', type: 'number', min: '1', max: '300', step: '1', inputmode: 'numeric', value: it.mins, 'aria-describedby': eid, style: 'width: 120px',
          oninput: function () { it.mins = mIn.value; it.minsErr = ''; refreshAsk(); },
          onchange: function () { it.mins = mIn.value; it.minsErr = ''; ctx.rerender(); } });
        art.appendChild(h('div', { class: 'col g6' }, [h('label', { for: mid, class: 'label', text: 'How many minutes?' }), mIn,
          h('p', { id: eid, class: 'err s', role: 'alert', text: it.minsErr })]));
      }
      if (it.pace) {
        art.appendChild(h('fieldset', null, [
          h('legend', { text: 'What pace?' }),
          radios('pace-' + ctx.key + '-' + it.i, [['brisk', 'Brisk'], ['easy', 'Easy']], it.pace, function (v) { it.pace = v; ctx.rerender(); }),
          h('p', { class: 'small', style: 'margin-top: 8px', text: 'Brisk means you can talk in full sentences but not sing: about 3 to 4 mph.' })
        ]));
      }
    }
    var chips = it.ask ? askChips(it, e) : previewChips(it, e);
    var chipsEl = h('div', { class: 'chips' }, chips);
    if (!chips.length) chipsEl.hidden = true;
    art.appendChild(chipsEl);
    var lineEl = h('p', { class: 'p', text: e.line || '' });
    if (!e.line) lineEl.hidden = true;
    art.appendChild(lineEl);
    if (p.why) art.appendChild(h('p', { class: 'why', text: 'Why: ' + p.why }));

    // While the minutes are typed: the title, the chip and the line follow, and the box keeps its focus.
    function refreshAsk() {
      var e2 = finalOf(it).data, c2 = askChips(it, e2);
      if (titleEl) titleEl.textContent = e2.title || title;
      clear(chipsEl);
      c2.forEach(function (x) { chipsEl.appendChild(x); });
      chipsEl.hidden = !c2.length;
      lineEl.textContent = e2.line || '';
      lineEl.hidden = !e2.line;
      var err = $('mins-' + ctx.key + '-' + it.i + '-err');
      if (err) err.textContent = '';
    }
    return art;
  }

  // The chip of a walk from a photo: what it adds to this week, as the user answers.
  function askChips(it, e) {
    var m = parseInt(it.mins, 10), g = it.minGoal;
    if (it.end === 'going') return [chip('Timer running since ' + clock(e.at), 'plain')];
    if (it.end === 'unknown') return [chip('No duration', 'plain')];
    if (!(m >= 1 && m <= 300)) return [chip('Minutes needed', 'plain')];
    if (g && it.pace === 'brisk') return [linkChip(fillLink({ id: g.id, amount: m }, e.at))];
    if (it.pace === null && (e.goals || []).length) return entryChips(e);
    return [chip('Easy walk, ' + m + ' min', 'plain')];
  }

  // Chips of a proposal: its links, with this week's totals as they would be after Save.
  function previewChips(it, e) {
    // A correction: the server's preview of the entry as it would become, totals included.
    var links = it.op === 'update' && it.p.entry ? it.p.entry.goals || [] : e.goals || [];
    return entryChips({ kind: e.kind, at: e.at || nowStr(), running: e.running, minutes: e.minutes, goals: links });
  }

  function savePayload(items) {
    var bad = false;
    var changes = items.filter(function (it) { return !it.removed; }).map(function (it) {
      if (it.ask && it.end === 'ended') {
        var m = parseInt(it.mins, 10);
        if (!(m >= 1 && m <= 300) || String(m) !== String(it.mins).trim()) { it.minsErr = 'Enter a whole number from 1 to 300.'; bad = true; }
      }
      var fin = finalOf(it);
      return it.op === 'create' ? { op: 'create', entry: fin.data, edited: fin.edited } : { op: 'update', id: it.p.id, patch: fin.data, edited: fin.edited };
    });
    return bad ? null : changes;
  }

  function undoSaved(saved, items) {
    // Take back what Save did, in one request that is all or nothing: delete what it created,
    // and put each corrected entry back exactly as it was (its ai mark and source included).
    var kept = items.filter(function (it) { return !it.removed; });
    var del = [], restore = [];
    saved.forEach(function (e, i) {
      var it = kept[i];
      if (it && it.op === 'update' && it.p.before) restore.push(it.p.before);
      else del.push(e.id);
    });
    return api('POST', '/api/entries/restore', { 'delete': del, restore: restore });
  }

  function refreshWeek() {
    return Promise.all([api('GET', '/api/week'), api('GET', '/api/goals')]).then(function (r) {
      APP.week = r[0]; APP.goals = r[1].goals || [];
    }).catch(function () { /* the chips just show less */ });
  }

  // ================================================================ 3 Review
  var RV = null;

  ENTER.review = function () {
    if (!RV) { go('tell'); return false; }
    renderReview();
  };

  function startPropose(text) {
    if (RV && RV.ctrl) RV.ctrl.abort();
    RV = { key: 'rv', text: text, sentAt: nowStr(), phase: 'loading', items: [], saved: null, ctrl: null, rerender: renderReview };
    go('review');
    runPropose();
  }
  function runPropose() {
    var rv = RV;
    rv.phase = 'loading'; rv.error = null;
    rv.ctrl = window.AbortController ? new AbortController() : null;
    renderReview();
    Promise.all([api('POST', '/api/propose', { text: rv.text, now: nowStr() }, rv.ctrl && rv.ctrl.signal), refreshWeek()]).then(function (res) {
      if (RV !== rv) return;
      var out = res[0];
      rv.result = out;
      rv.items = (out.proposals || []).map(function (p, i) { return makeItem(p, i); });
      rv.phase = rv.items.length ? 'review' : 'nothing';
      renderReview();
    }, function (e) {
      if (RV !== rv || e.code === 'cancelled') return;
      rv.phase = 'error'; rv.error = e;
      renderReview();
    });
  }

  function foundText(items, dropped) {
    var n = items.filter(function (it) { return it.op === 'create'; }).length, u = items.length - n;
    var parts = [];
    if (n) parts.push(numWord(n) + (n === 1 ? ' new entry' : ' new entries'));
    if (u) parts.push(numWord(u) + (u === 1 ? ' correction' : ' corrections'));
    var s = 'Claude found ' + (parts.join(' and ') || 'nothing') + '. Nothing is saved yet.';
    if (dropped) s += ' ' + cap(numWord(dropped)) + (dropped === 1 ? ' more broke a rule and was' : ' more broke a rule and were') + ' left out.';
    return s;
  }
  function changesNoun(n) { return n === 1 ? '1 change' : n + ' changes'; }

  function renderReview() {
    var rv = RV, slot = $('rv-state');
    $('rv-when').textContent = 'You wrote, ' + clock(rv.sentAt);
    $('rv-text').textContent = rv.text;
    show($('rv-err'), false);
    var reviewing = rv.phase === 'review';
    show($('rv-list'), reviewing); show($('rv-bar'), reviewing); show($('rv-saved'), rv.phase === 'saved');
    if (rv.phase === 'loading') {
      putState(slot, 'loading', { title: 'Claude is reading your words. Usually about 5 seconds.', skeletons: [148, 148, 148],
        cancel: function () { if (rv.ctrl) rv.ctrl.abort(); RV = null; go('tell'); } });
    } else if (rv.phase === 'nothing') {
      putState(slot, 'nothing-to-log', { text: 'You wrote "' + short(rv.text, 80) + '". ' + (rv.result && rv.result.reading ? rv.result.reading + ' ' : '') + 'Tell me what you ate, drank or did, such as "oatmeal with walnuts at 8".' });
    } else if (rv.phase === 'error') {
      failState(slot, rv.error, runPropose);
    } else {
      clearState(slot);
    }
    if (reviewing) {
      $('rv-found').textContent = foundText(rv.items, rv.result && rv.result.dropped);
      var cards = clear($('rv-cards'));
      rv.items.forEach(function (it) { cards.appendChild(proposalCard(it, rv)); });
      var kept = rv.items.filter(function (it) { return !it.removed; }).length;
      $('rv-save').disabled = kept === 0;
      $('rv-save').textContent = kept === 0 ? 'Nothing to save' : 'Save ' + changesNoun(kept);
    }
    if (rv.phase === 'saved') $('rv-saved-h').textContent = 'Saved ' + changesNoun(rv.saved.length);
  }

  $('rv-save').addEventListener('click', function () {
    var rv = RV, btn = this;
    if (!rv) return;
    var changes = savePayload(rv.items);
    if (!changes) { renderReview(); return; }
    if (!changes.length) return;
    btn.disabled = true;
    api('POST', '/api/save', { source: 'typed', changes: changes, now: nowStr() }).then(function (out) {
      rv.saved = out.saved || []; rv.phase = 'saved';
      store('tell.text'); TELL.text = ''; words.value = '';
      btn.disabled = false;
      renderReview();
    }, function (e) {
      btn.disabled = false;
      $('rv-err').textContent = e.code === 'offline' ? 'No connection, nothing was saved. Try again when the phone is back online.' : e.message;
      show($('rv-err'), true);
    });
  });
  $('rv-undo').addEventListener('click', function () {
    var rv = RV;
    if (!rv || !rv.saved) return;
    show($('rv-undo-err'), false);
    undoSaved(rv.saved, rv.items).then(function () {
      rv.saved = null; rv.phase = 'review';
      if (!words.value) { words.value = rv.text; TELL.text = rv.text; store('tell.text', rv.text); }
      renderReview();
    }, function (e) { $('rv-undo-err').textContent = e.message; show($('rv-undo-err'), true); });
  });

  // ================================================================ 4 and 5 From a photo
  var PH = null;
  var photoIn = $('photo-in');

  // Labels that open the camera or the library are buttons for the keyboard too.
  Array.prototype.forEach.call(document.querySelectorAll('label[for="photo-in"]'), function (l) {
    l.setAttribute('tabindex', '0'); l.setAttribute('role', 'button');
    l.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); photoIn.click(); } });
  });

  photoIn.addEventListener('change', function () {
    var file = photoIn.files && photoIn.files[0];
    photoIn.value = '';
    if (!file) return;
    if (PH && PH.ctrl) PH.ctrl.abort();
    PH = { key: 'ph', file: file, text: '', phase: 'reading', items: [], photo: true, rerender: renderPhoto };
    go('photo');
    renderPhoto();
    Promise.all([shrinkPhoto(file), photoTime(file)]).then(function (r) {
      if (!PH || PH.file !== file) return;
      PH.b64 = r[0].b64; PH.dataUrl = r[0].dataUrl; PH.photoAt = r[1];
      PH.file = null;            // the original is not kept, only the small copy in memory
      startPhoto();
    }, function () {
      if (!PH) return;
      PH.phase = 'nothing'; PH.unreadable = 'This file is not a photo I can open.';
      renderPhoto();
    });
  });

  // The photo shrinks to 1024 px on its long side, as a JPEG, in memory only.
  function shrinkPhoto(file) {
    return new Promise(function (resolve, reject) {
      var url = URL.createObjectURL(file), img = new Image();
      img.onload = function () {
        var w = img.naturalWidth, hgt = img.naturalHeight, k = Math.min(1, 1024 / Math.max(w, hgt));
        var cv = document.createElement('canvas');
        cv.width = Math.max(1, Math.round(w * k)); cv.height = Math.max(1, Math.round(hgt * k));
        cv.getContext('2d').drawImage(img, 0, 0, cv.width, cv.height);
        URL.revokeObjectURL(url);
        var dataUrl = cv.toDataURL('image/jpeg', 0.85);
        resolve({ dataUrl: dataUrl, b64: dataUrl.split(',')[1] });
      };
      img.onerror = function () { URL.revokeObjectURL(url); reject(new Error('unreadable')); };
      img.src = url;
    });
  }

  // When the photo was taken: the camera's own record (Exif) when there is one, else the file's time.
  function photoTime(file) {
    var fallback = fmtLocal(new Date(file.lastModified || Date.now()));
    if (!file.slice || !window.FileReader) return Promise.resolve(fallback);
    return new Promise(function (resolve) {
      var fr = new FileReader();
      fr.onload = function () { try { resolve(exifTime(new DataView(fr.result)) || fallback); } catch (e) { resolve(fallback); } };
      fr.onerror = function () { resolve(fallback); };
      fr.readAsArrayBuffer(file.slice(0, 131072));
    });
  }
  function exifTime(v) {
    if (v.getUint16(0) !== 0xFFD8) return null;
    var off = 2;
    while (off + 4 < v.byteLength) {
      var marker = v.getUint16(off), len = v.getUint16(off + 2);
      if (marker === 0xFFE1 && v.getUint32(off + 4) === 0x45786966) {
        var t = off + 10, le = v.getUint16(t) === 0x4949;
        var u16 = function (o) { return v.getUint16(t + o, le); }, u32 = function (o) { return v.getUint32(t + o, le); };
        var readIfd = function (o) {
          var n = u16(o), tags = {};
          for (var i = 0; i < n; i++) { var e = o + 2 + i * 12; tags[u16(e)] = e; }
          return tags;
        };
        var str = function (e) {
          var cnt = u32(e + 4), at = cnt > 4 ? u32(e + 8) : e + 8, s = '';
          for (var i = 0; i < cnt - 1 && t + at + i < v.byteLength; i++) s += String.fromCharCode(v.getUint8(t + at + i));
          return s;
        };
        var ifd0 = readIfd(u32(4)), s = null;
        if (ifd0[0x8769] !== undefined) { var ex = readIfd(u32(ifd0[0x8769] + 8)); if (ex[0x9003] !== undefined) s = str(ex[0x9003]); }
        if (!s && ifd0[0x0132] !== undefined) s = str(ifd0[0x0132]);
        var m = /^(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2})/.exec(s || '');
        return m ? m[1] + '-' + m[2] + '-' + m[3] + 'T' + m[4] + ':' + m[5] : null;
      }
      if ((marker & 0xFF00) !== 0xFF00) return null;
      off += 2 + len;
    }
    return null;
  }

  function startPhoto() {
    var ph = PH;
    ph.phase = 'loading'; ph.error = null; ph.items = []; ph.saved = null;
    ph.ctrl = window.AbortController ? new AbortController() : null;
    if (location.hash !== '#photo') go('photo'); else renderPhoto();
    var body = { photo: ph.b64, photo_time: ph.photoAt, now: nowStr() };
    if (ph.text) body.text = ph.text;
    Promise.all([api('POST', '/api/propose', body, ph.ctrl && ph.ctrl.signal), refreshWeek()]).then(function (res) {
      if (PH !== ph) return;
      var out = res[0];
      ph.result = out;
      ph.items = (out.proposals || []).map(function (p, i) { return makeItem(p, i, ph.photoAt); });
      ph.phase = ph.items.length ? 'review' : 'nothing';
      renderPhoto();
    }, function (e) {
      if (PH !== ph || e.code === 'cancelled') return;
      ph.phase = 'error'; ph.error = e;
      renderPhoto();
    });
  }

  ENTER.photo = function () {
    if (!PH) { go('today'); return false; }
    renderPhoto();
  };

  function renderPhoto() {
    var ph = PH, slot = $('ph-state'), res = ph.result || {};
    var img = $('ph-img');
    if (ph.dataUrl) { img.src = ph.dataUrl; show(img, true); show($('ph-none'), false); }
    else { img.removeAttribute('src'); show(img, false); show($('ph-none'), true); }
    $('ph-caption').textContent = (ph.photoAt ? 'Taken ' + (ph.photoAt.slice(0, 10) === todayStr() ? 'at ' + clock(ph.photoAt) : whenText(ph.photoAt)) + '. ' : '') + 'Read once, then discarded: the photo is never written to disk.';
    show($('ph-words'), !!ph.text);
    $('ph-words').textContent = ph.text ? 'You added: ' + ph.text : '';
    var hasReading = (ph.phase === 'review' || ph.phase === 'saved') && (res.reading || res.elapsed_ms !== undefined);
    show($('ph-reading'), !!hasReading);
    if (hasReading) {
      $('ph-reading-text').textContent = res.reading || '';
      show($('ph-reading-text'), !!res.reading);
      $('ph-reading-meta').textContent = 'Claude' + (typeof res.elapsed_ms === 'number' ? ', ' + (res.elapsed_ms / 1000).toFixed(1) + ' s' : '');
    }
    show($('ph-err'), false);
    var reviewing = ph.phase === 'review';
    show($('ph-list'), reviewing); show($('ph-bar'), reviewing); show($('ph-saved'), ph.phase === 'saved');
    if (ph.phase === 'reading' || ph.phase === 'loading') {
      putState(slot, 'loading', { title: 'Claude is reading your photo', skeletons: [72],
        cancel: function () { if (ph.ctrl) ph.ctrl.abort(); PH = null; go('today'); } });
    } else if (ph.phase === 'nothing') {
      putState(slot, 'photo-unreadable', { text: ph.unreadable || (res.reading ? res.reading.replace(/\.?\s*$/, '.') + ' So I proposed nothing.' : 'I could not make it out, so I proposed nothing.') });
    } else if (ph.phase === 'error') {
      failState(slot, ph.error, startPhoto);
    } else {
      clearState(slot);
    }
    if (reviewing) {
      ph.key = 'ph'; ph.photo = true;
      var cards = clear($('ph-cards'));
      ph.items.forEach(function (it) { cards.appendChild(proposalCard(it, ph)); });
      var kept = ph.items.filter(function (it) { return !it.removed; });
      var timer = kept.length === 1 && kept[0].ask && kept[0].end === 'going';
      $('ph-save').disabled = kept.length === 0;
      $('ph-save').textContent = kept.length === 0 ? 'Nothing to save' : (timer ? 'Start timer' : (kept.length === 1 ? 'Save' : 'Save ' + kept.length + ' entries'));
      if (res.dropped) $('ph-err').textContent = cap(numWord(res.dropped)) + ' more proposal' + (res.dropped === 1 ? ' broke a rule and was' : 's broke a rule and were') + ' left out.';
      show($('ph-err'), !!res.dropped);
    }
  }

  $('ph-more').addEventListener('click', function (e) {
    e.preventDefault();
    if (!PH) return;
    TELL.photo = { b64: PH.b64, dataUrl: PH.dataUrl, photoAt: PH.photoAt, key: 'ph', photo: true, rerender: renderPhoto };
    go('tell');
  });
  // "Add words" from an unreadable photo also keeps the photo.
  card('photo-unreadable').querySelector('a[href="#tell"]').addEventListener('click', function (e) {
    if (!PH || !PH.b64) return;
    e.preventDefault();
    TELL.photo = { b64: PH.b64, dataUrl: PH.dataUrl, photoAt: PH.photoAt, key: 'ph', photo: true, rerender: renderPhoto };
    go('tell');
  });

  $('ph-save').addEventListener('click', function () {
    var ph = PH, btn = this;
    if (!ph) return;
    var changes = savePayload(ph.items);
    if (!changes) { renderPhoto(); return; }
    if (!changes.length) return;
    btn.disabled = true;
    api('POST', '/api/save', { source: 'photo', changes: changes, now: nowStr() }).then(function (out) {
      ph.saved = out.saved || [];
      return refreshWeek().then(function () {
        btn.disabled = false;
        ph.phase = 'saved';
        var first = ph.saved[0] || {}, title = 'Saved ' + plural(ph.saved.length, 'entry', 'entries'), note;
        var it0 = ph.items.filter(function (x) { return !x.removed; })[0] || {};
        var linked = []; ph.saved.forEach(function (e) { (e.goals || []).forEach(function (l) { if (l.kind === 'more') linked.push(l); }); });
        if (ph.saved.length === 1 && first.kind === 'exercise' && first.running) {
          title = 'Timer started at ' + clock(first.at);
          note = 'The walk shows on Today with a running clock. The photo itself was not kept.';
        } else if (ph.saved.length === 1 && first.kind === 'exercise' && first.minutes === null) {
          note = 'Logged without a duration. You can add the minutes later from Today.';
        } else if (ph.saved.length === 1 && first.kind === 'exercise' && it0.pace === 'easy' && it0.minGoal) {
          note = 'Logged as an easy walk. ' + it0.minGoal.name + ' is unchanged.';
        } else if (linked.length) {
          var l = linked[0];
          note = l.name + ' is now ' + fmtNum(l.week_total) + ' of ' + fmtNum(l.target) + (l.unit === 'min' ? ' minutes' : '') + ' for the week. The photo itself was not kept.';
        } else {
          note = ((APP.goals || []).length ? 'Your week is updated. ' : '') + 'The photo itself was not kept.';
        }
        $('ph-saved-h').textContent = title;
        $('ph-saved-note').textContent = note;
        renderPhoto();
      });
    }, function (e) {
      btn.disabled = false;
      $('ph-err').textContent = e.code === 'offline' ? 'No connection, nothing was saved. Try again when the phone is back online.' : e.message;
      show($('ph-err'), true);
    });
  });
  $('ph-undo').addEventListener('click', function () {
    var ph = PH;
    if (!ph || !ph.saved) return;
    show($('ph-undo-err'), false);
    undoSaved(ph.saved, ph.items).then(function () { ph.saved = null; ph.phase = 'review'; renderPhoto(); },
      function (e) { $('ph-undo-err').textContent = e.message; show($('ph-undo-err'), true); });
  });

  // ================================================================ 6 Ask about your log
  var ASK = { thread: load('ask.thread') || [], busy: false };
  ASK.thread.forEach(function (t) { if (t.status === 'loading') { t.status = 'error'; t.err = { code: 'cancelled', message: 'This question was not answered. Ask it again.' }; } });

  ENTER.ask = function () { renderAsk(); };

  function askQuestion(q) {
    q = (q || '').trim();
    if (!q || ASK.busy) return;
    var history = ASK.thread.filter(function (t) { return t.status === 'ready'; }).slice(-6).map(function (t) { return { q: t.q, a: t.a }; });
    var item = { id: Date.now(), q: q, status: 'loading' };
    ASK.thread.push(item); ASK.busy = true;
    renderAsk();
    var li = document.querySelector('[data-ask-id="' + item.id + '"]');
    if (li && li.scrollIntoView) li.scrollIntoView({ block: 'start', behavior: 'smooth' });
    var run = function () {
      item.status = 'loading'; ASK.busy = true; renderAsk();
      api('POST', '/api/ask', { question: q, history: history, now: nowStr() }).then(function (out) {
        item.status = 'ready'; item.a = out.answer || ''; item.queries = out.queries || 0; item.ms = out.elapsed_ms;
      }, function (e) { item.status = 'error'; item.err = { code: e.code, message: e.message }; }).then(function () {
        ASK.busy = false; store('ask.thread', ASK.thread.slice(-12)); renderAsk();
      });
    };
    item.retry = run;
    run();
  }

  function askMeta(t) {
    var s = 'Claude';
    if (typeof t.ms === 'number') s += ', ' + (t.ms / 1000).toFixed(1) + ' s';
    s += ', ' + (t.queries === 0 ? 'no queries needed' : plural(t.queries, 'read-only query', 'read-only queries'));
    return s;
  }

  function renderAsk() {
    clearState($('ask-thread'));     // put the shared state cards back before the old thread goes
    var ol = clear($('ask-thread')), last = ASK.thread[ASK.thread.length - 1];
    Array.prototype.forEach.call(document.querySelectorAll('[data-ask]'), function (b) { b.disabled = ASK.busy; });
    $('ask-own').disabled = ASK.busy || $('own').value.trim() === '';
    ASK.thread.forEach(function (t) {
      var li = h('div', { class: 'turn', role: 'listitem', 'data-ask-id': String(t.id) }, [
        h('div', { class: 'asked' }, [h('p', { class: 'kicker dark', text: 'You asked' }), h('p', { class: 'q', text: t.q })])
      ]);
      if (t.status === 'loading') {
        var slot = h('div');
        li.appendChild(slot);
        putState(slot, 'loading', { title: 'Claude is querying your log, read-only.', skeletons: [160] });
      } else if (t.status === 'ready') {
        var meta = h('p', { class: 'small', role: 'status', text: t.note || askMeta(t) });
        li.appendChild(h('article', { class: 'card answer' }, [
          h('p', { class: 'kicker', text: 'Claude answered' }),
          renderMd(t.a),
          h('div', { class: 'answer-foot' }, [meta,
            h('button', { class: 'b btn s secondary', type: 'button', 'aria-label': 'Copy the answer to: ' + t.q, text: 'Copy', onclick: function () { copyText(t.a, function (msg) { t.note = msg; meta.textContent = msg; }); } })])
        ]));
      } else if (t.status === 'error') {
        if (t === last && t.err.code !== 'cancelled') {
          var es = h('div');
          li.appendChild(es);
          failState(es, t.err, t.retry || function () { ASK.thread.pop(); askQuestion(t.q); });
        } else {
          li.appendChild(h('p', { class: 'small', text: 'Not answered: ' + t.err.message }));
        }
      }
      ol.appendChild(li);
    });
    if (navigator.onLine === false && !ASK.busy && !(last && last.status === 'error')) {
      var off = h('div', { class: 'turn', role: 'listitem' });
      ol.appendChild(off);
      putState(off, 'offline', { text: 'Ask stays off until the phone is back online.' });
    }
  }

  function copyText(text, done) {
    var ok = function () { done('Copied to the clipboard.'); }, fail = function () { done('Copy did not work here. Select the answer and copy it.'); };
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(text).then(ok, fail); return; }
    } catch (e) { /* fall through */ }
    try {
      var ta = h('textarea', { style: 'position: fixed; opacity: 0' });
      ta.value = text; document.body.appendChild(ta); ta.select();
      var r = document.execCommand('copy'); document.body.removeChild(ta);
      if (r) ok(); else fail();
    } catch (e) { fail(); }
  }

  // Claude's answer is short Markdown: a first line, then sections, lists and paragraphs.
  function inline(text, el) {
    // **bold**, `code`, *italic* and _italic_ (not inside snake_case words)
    var re = /\*\*([^*]+)\*\*|`([^`]+)`|\*(?![\s*])([^*]+?)\*|\b_(?![\s_])([^_]+?)_\b/g, last = 0, m;
    while ((m = re.exec(text))) {
      if (m.index > last) el.appendChild(document.createTextNode(text.slice(last, m.index)));
      el.appendChild(m[1] ? h('strong', { text: m[1] }) : m[2] ? h('code', { text: m[2] }) : h('em', { text: m[3] || m[4] }));
      last = re.lastIndex;
    }
    if (last < text.length) el.appendChild(document.createTextNode(text.slice(last)));
    return el;
  }
  function renderMd(src) {
    var box = h('div', { class: 'md' }), blocks = String(src || '').replace(/\r/g, '').split(/\n\s*\n/), first = true;
    blocks.forEach(function (b) {
      var lines = b.split('\n').filter(function (l) { return l.trim() !== ''; });
      if (!lines.length) return;
      var i = 0;
      while (i < lines.length) {
        var l = lines[i].trim(), hm = /^(#{1,6})\s+(.*)$/.exec(l);
        if (hm) {
          box.appendChild(inline(hm[2].replace(/\*\*/g, ''), h(first && hm[1].length <= 2 ? 'h2' : 'h3', { class: first && hm[1].length <= 2 ? 'h2' : null })));
          i++; first = false; continue;
        }
        if (/^([-*•])\s+/.test(l) || /^\d+[.)]\s+/.test(l)) {
          var ordered = /^\d+[.)]\s+/.test(l), list = h(ordered ? 'ol' : 'ul');
          while (i < lines.length && (ordered ? /^\s*\d+[.)]\s+/ : /^\s*[-*•]\s+/).test(lines[i])) {
            list.appendChild(inline(lines[i].trim().replace(/^([-*•]|\d+[.)])\s+/, ''), h('li')));
            i++;
          }
          box.appendChild(list); first = false; continue;
        }
        var para = [];
        while (i < lines.length && !/^\s*(#{1,6}\s|[-*•]\s|\d+[.)]\s)/.test(lines[i])) { para.push(lines[i].trim()); i++; }
        var text = para.join(' ');
        if (first && para.length === 1 && text.length <= 90 && blocks.length > 1) box.appendChild(inline(text.replace(/\*\*/g, ''), h('h2', { class: 'h2' })));
        else box.appendChild(inline(text, h('p')));
        first = false;
      }
    });
    return box;
  }

  Array.prototype.forEach.call(document.querySelectorAll('[data-ask]'), function (b) {
    b.addEventListener('click', function () { askQuestion(b.getAttribute('data-ask')); });
  });
  $('own').addEventListener('input', function () { $('ask-own').disabled = ASK.busy || this.value.trim() === ''; });
  $('ask-form').addEventListener('submit', function (e) {
    e.preventDefault();
    var q = $('own').value.trim();
    if (!q || ASK.busy) return;
    $('own').value = '';
    askQuestion(q);
  });

  // ================================================================ 8 Reminders
  var DAY_SHORT = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  function daysText(days) {
    var d = (days || []).slice().sort();
    if (d.length === 7) return 'Every day';
    if (d.join() === '0,1,2,3,4') return 'Weekdays';
    if (d.join() === '5,6') return 'Weekends';
    var names = d.map(function (i) { return DAY_SHORT[i]; });
    return names.length > 1 ? names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1] : (names[0] || 'No days');
  }

  ENTER.reminders = function () { loadReminders(); };

  function rmNote(text) { $('rm-list-note').textContent = text || ''; show($('rm-list-note'), !!text); }
  function loadReminders() {
    return Promise.all([api('GET', '/api/reminders'), api('GET', '/api/reminders/ideas')]).then(function (res) {
      var own = clear($('rm-own')), ideas = clear($('rm-ideas'));
      var mine = res[0].reminders || [], list = res[1].ideas || [];
      mine.forEach(function (x) {
        own.appendChild(h('li', null, [
          h('div', { class: 'grow col g2' }, [h('span', { class: 't', text: x.title }), h('span', { class: 'w', text: daysText(x.days) + ', ' + clockHM(x.time) })]),
          h('button', { class: 'b btn s secondary', type: 'button', 'aria-label': 'Delete reminder: ' + x.title, text: 'Delete', onclick: function () {
            api('DELETE', '/api/reminders/' + x.id).then(function () { rmNote('Deleted ' + x.title + '.'); loadReminders(); }, function (e) { rmNote(e.message); });
          } })
        ]));
      });
      show($('rm-none'), mine.length === 0);
      list.forEach(function (i) {
        ideas.appendChild(h('li', null, [
          h('div', { class: 'grow col g2' }, [h('span', { class: 't', text: i.title }), h('span', { class: 'w', text: daysText(i.days) + ', ' + clockHM(i.time) }),
            h('span', { class: 'w', text: 'For your goal ' + i.goal })]),
          h('button', { class: 'b btn s add', type: 'button', disabled: !!i.added, 'aria-label': i.added ? i.title + ' is in your reminders' : 'Add reminder: ' + i.title,
            text: i.added ? 'Added' : 'Add', onclick: function () {
              api('POST', '/api/reminders', { goal_id: i.goal_id }).then(function (r) {
                rmNote('Added ' + r.title + '. It shows on Today at ' + clockHM(r.time) + '.'); loadReminders();
              }, function (e) { rmNote(e.message); });
            } })
        ]));
      });
      show($('rm-ideas-card'), list.length > 0);
    }, function (e) { rmNote(e.message); });
  }

  function rmCanAdd() { $('rm-add').disabled = $('what').value.trim() === '' || $('at').value === ''; }
  $('what').addEventListener('input', function () { $('rm-note').textContent = ''; rmCanAdd(); });
  $('at').addEventListener('input', function () { $('rm-note').textContent = ''; rmCanAdd(); });
  rmCanAdd();
  $('rm-form').addEventListener('submit', function (e) {
    e.preventDefault();
    var title = $('what').value.trim(), time = $('at').value;
    if (!title || !time) return;
    var which = (document.querySelector('input[name="days"]:checked') || {}).value || 'every';
    var days = { every: [0, 1, 2, 3, 4, 5, 6], weekdays: [0, 1, 2, 3, 4], weekends: [5, 6] }[which];
    api('POST', '/api/reminders', { title: title, time: time.slice(0, 5), days: days }).then(function () {
      $('what').value = ''; rmCanAdd();
      $('rm-note').textContent = 'Added. It shows on Today at ' + clockHM(time.slice(0, 5)) + '.';
      loadReminders();
    }, function (err) { $('rm-note').textContent = err.message; });
  });

  // ================================================================ Log by hand, and edit an entry
  var MN = { id: null, entry: null };
  function mnGoals(e) {
    // One row for each goal to do more or less of: a box to tick, and the amount in the goal's unit.
    var box = clear($('mn-goals')), list = (APP.goals || []).filter(function (g) { return g.kind !== 'number'; });
    var have = {};
    ((e && e.goals) || []).forEach(function (l) { have[l.id] = l.amount; });
    list.forEach(function (g) {
      var cid = 'mn-g-' + g.id, aid = 'mn-ga-' + g.id;
      var on = have[g.id] !== undefined;
      box.appendChild(h('div', { class: 'link-row' }, [
        h('label', { class: 'r grow' }, [h('input', { type: 'checkbox', id: cid, name: 'mn-goal', value: String(g.id), checked: on }), h('span', { text: g.name })]),
        h('input', { id: aid, class: 'input', type: 'number', min: '0', max: '10000', step: '0.1', inputmode: 'decimal', 'aria-label': 'Amount for ' + g.name + ', in ' + g.unit, value: on ? fmtNum(have[g.id]) : '1' }),
        h('span', { class: 'small', text: g.unit })
      ]));
    });
    MN.goalCount = list.length;
  }
  function mnVal(name) { var el = document.querySelector('input[name="' + name + '"]:checked'); return el ? el.value : ''; }
  function mnSet(name, value) { Array.prototype.forEach.call(document.querySelectorAll('input[name="' + name + '"]'), function (el) { el.checked = el.value === value; }); }
  function mnKind() {
    var k = mnVal('mn-kind');
    show($('mn-goals-f'), k !== 'weight' && MN.goalCount > 0);
    show($('mn-move'), k === 'exercise');
    show($('mn-weight'), k === 'weight');
    show($('mn-title-f'), k !== 'weight');
    show($('mn-min-f'), mnVal('mn-dur') === 'minutes');
  }
  Array.prototype.forEach.call(document.querySelectorAll('input[name="mn-kind"], input[name="mn-dur"]'), function (el) { el.addEventListener('change', mnKind); });

  ENTER.manual = function (arg) {
    var id = arg ? parseInt(arg, 10) : null;
    $('mn-err').textContent = '';
    MN.id = id;
    $('mn-h').textContent = id ? 'Edit entry' : 'Log by hand';
    $('mn-intro').textContent = id ? 'Change what is wrong, or delete the entry.' : 'Entries you add by hand save even when Claude is not available.';
    show($('mn-delete'), !!id);
    Array.prototype.forEach.call(document.querySelectorAll('input[name="mn-kind"]'), function (el) { el.disabled = !!id; });
    if (!id) {
      $('mn-form').reset();
      mnSet('mn-kind', 'meal'); mnSet('mn-dur', 'minutes');
      $('mn-at').value = nowStr();
      mnGoals(null);
      mnKind();
      api('GET', '/api/goals').then(function (r) { APP.goals = r.goals || []; mnGoals(null); mnKind(); }, function () {});
      return;
    }
    Promise.all([api('GET', '/api/entries/' + id), api('GET', '/api/goals')]).then(function (res) {
      var e = res[0];
      APP.goals = res[1].goals || [];
      MN.entry = e;
      mnGoals(e);
      mnSet('mn-kind', e.kind);
      $('mn-title').value = e.title || '';
      $('mn-at').value = e.at;
      $('mn-line').value = e.line || '';
      mnSet('mn-dur', e.running ? 'running' : (e.minutes ? 'minutes' : 'none'));
      $('mn-min').value = e.minutes || '';
      $('mn-lb').value = e.pounds ? e.pounds.toFixed(1) : '';
      mnKind();
    }, function (e) { $('mn-err').textContent = e.message; });
  };

  $('mn-form').addEventListener('submit', function (ev) {
    ev.preventDefault();
    var kind = MN.id ? MN.entry && MN.entry.kind : mnVal('mn-kind');
    if (!kind) return;
    var f = { at: $('mn-at').value.slice(0, 16), line: $('mn-line').value.trim() };
    if (!MN.id) { f.kind = kind; f.source = 'typed'; }
    if (kind !== 'weight') f.title = $('mn-title').value.trim();
    if (kind !== 'weight') {
      f.goals = [];
      Array.prototype.forEach.call(document.querySelectorAll('input[name="mn-goal"]:checked'), function (el) {
        var a = parseFloat(($('mn-ga-' + el.value) || {}).value);
        f.goals.push({ id: parseInt(el.value, 10), amount: a >= 0 ? a : 1 });
      });
    }
    if (kind === 'exercise') {
      var dur = mnVal('mn-dur');
      f.running = dur === 'running';
      if (dur === 'minutes') {
        var m = parseInt($('mn-min').value, 10);
        if (!(m >= 1 && m <= 300)) { $('mn-err').textContent = 'Enter a whole number of minutes from 1 to 300.'; return; }
        f.minutes = m;
      } else f.minutes = null;
    } else if (kind === 'weight') {
      var lb = parseFloat($('mn-lb').value);
      if (!(lb >= 80 && lb <= 500)) { $('mn-err').textContent = 'Enter a weight between 80 and 500 lb.'; return; }
      f.pounds = Math.round(lb * 10) / 10;
      if (MN.id) f.title = 'Weight, ' + f.pounds.toFixed(1) + ' lb';
    }
    if (kind !== 'weight' && !f.title) { $('mn-err').textContent = 'Say what it was.'; return; }
    var work = MN.id ? api('PATCH', '/api/entries/' + MN.id, f) : api('POST', '/api/entries', f);
    work.then(function () { go('today'); }, function (e) { $('mn-err').textContent = e.message; });
  });
  $('mn-delete').addEventListener('click', function () {
    if (!MN.id || !window.confirm('Delete this entry? It cannot be brought back.')) return;
    api('DELETE', '/api/entries/' + MN.id).then(function () { go('today'); }, function (e) { $('mn-err').textContent = e.message; });
  });

  // ================================================================ start
  function onNet() {
    var name = (location.hash || '#today').replace(/^#/, '').split('/')[0] || 'today';
    if (name === 'tell') renderTell();
    if (name === 'ask') renderAsk();
    if (name === 'today' && navigator.onLine !== false) loadToday();
  }
  window.addEventListener('online', onNet);
  window.addEventListener('offline', onNet);
  window.addEventListener('hashchange', route);
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'visible' && !SCREENS.today.hidden) loadToday();
  });
  setInterval(function () { if (document.visibilityState === 'visible' && !SCREENS.today.hidden) loadToday(); }, 5 * 60 * 1000);
  route();
})();
