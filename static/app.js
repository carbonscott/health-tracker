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

  // ---------------------------------------------------------------- plan words
  var TAG_TEXT = {
    'added_sugar:none': 'No added sugar', 'added_sugar:some': 'Added sugar: some', 'added_sugar:high': 'Added sugar: high',
    'refined_carbs:minimal': 'Refined carbs: minimal', 'refined_carbs:small': 'Refined carbs: small', 'refined_carbs:large': 'Refined carbs: large',
    'whole_grain': 'Whole grain', 'fatty_fish': 'Fatty fish', 'alcohol': 'Alcohol', 'fried_food': 'Fried food', 'late_meal': 'Late meal'
  };
  var ON_PLAN = { 'added_sugar:none': 1, 'refined_carbs:minimal': 1, 'whole_grain': 1, 'fatty_fish': 1 };
  var KIND_NEW = { meal: 'New meal', drink: 'New drink', exercise: 'New exercise', weight: 'New weight' };
  var SOURCE = { typed: 'Typed', photo: 'Photo', tap: 'Tap' };

  function chip(text, tone) { return h('span', { class: 'chip' + (tone && tone !== 'on' ? ' ' + tone : ''), text: text }); }
  function tagChip(t) { return chip(TAG_TEXT[t] || t, ON_PLAN[t] ? 'on' : 'watch'); }
  function aerobicTarget() { var p = APP.plan; return (p && p.aerobic_target) || 100; }

  // ---------------------------------------------------------------- shared app state
  var APP = { plan: null, today: null, week: null, weekEntries: [] };

  // The week so far, for the running counts shown on chips ("Aerobic 40 of 100 min").
  function weekCounts(entries, upTo) {
    var c = { aerobic: 0, strength: 0, walkDays: {}, fish: 0 };
    var ws = APP.week && APP.week.week_start;
    (entries || []).forEach(function (e) {
      if (!ws || e.at.slice(0, 10) < ws) return;
      if (upTo && e.at > upTo.at) return;
      if (upTo && e.at === upTo.at && e.id > upTo.id) return;
      if (e.kind === 'exercise') {
        if (e.counts_as === 'aerobic' && e.minutes) c.aerobic += e.minutes;
        if (e.counts_as === 'strength') c.strength += 1;
        if (e.counts_as === 'dinner_walk') c.walkDays[e.at.slice(0, 10)] = 1;
      }
      if (e.kind === 'meal' && (e.tags || []).indexOf('fatty_fish') >= 0) c.fish += 1;
    });
    c.walks = Object.keys(c.walkDays).length;
    return c;
  }
  function inWeek(at) { var w = APP.week; return !!(w && w.week_start && at.slice(0, 10) >= w.week_start && at.slice(0, 10) <= addDays(w.week_start, 6)); }

  // Chips of an entry: its tags, and what it counts toward this week.
  function entryChips(e, counts) {
    var out = [];
    if (e.kind === 'meal' || e.kind === 'drink') {
      (e.tags || []).forEach(function (t) {
        if (t === 'fatty_fish' && e.kind === 'meal' && counts) out.push(chip('Fatty fish ' + counts.fish + ' of 2', 'on'));
        else out.push(tagChip(t));
      });
    } else if (e.kind === 'exercise') {
      if (e.running) out.push(chip('Timer running since ' + clock(e.at), 'plain'));
      else if (e.counts_as === 'aerobic' && e.minutes && counts) out.push(chip('Aerobic ' + counts.aerobic + ' of ' + aerobicTarget() + ' min', 'on'));
      else if (e.counts_as === 'aerobic') out.push(chip(e.minutes ? 'Aerobic' : 'Aerobic, no duration', e.minutes ? 'on' : 'plain'));
      if (!e.running && e.counts_as === 'strength') out.push(chip(counts ? 'Strength ' + counts.strength + ' of 2' : 'Strength', 'on'));
      if (!e.running && e.counts_as === 'dinner_walk') out.push(chip(counts ? 'Dinner walk ' + counts.walks + ' of 7' : 'Dinner walk', 'on'));
      if (!e.running && e.counts_as === 'none') out.push(chip(e.minutes ? 'Easy, ' + e.minutes + ' min' : 'No duration', 'plain'));
    }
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
    return Promise.all([api('GET', '/api/today'), api('GET', '/api/week')]).then(function (res) {
      APP.today = res[0]; APP.plan = res[0].plan; APP.week = res[1];
      var ws = APP.week.week_start || todayStr();
      return api('GET', '/api/entries?from=' + ws + '&to=' + addDays(ws, 6)).then(function (r) { APP.weekEntries = r.entries || []; }, function () { APP.weekEntries = []; });
    }).then(function () {
      show(err, false);
      renderToday();
    }, function (e) {
      err.textContent = e.code === 'offline' ? 'No connection. Today shows again when the phone is back online.' : e.message;
      show(err, true);
    });
  }

  function renderToday() {
    var t = APP.today, p = APP.plan || {};
    $('t-date').textContent = dayName(t.date);
    var line;
    if (!p.start_date) line = 'Set the start date of your 90-day plan to begin.';
    else if (!p.day) line = 'Your plan starts on ' + dayName(p.start_date) + '. Fasting retest in ' + p.retest + '.';
    else if (p.day > (p.days || 90)) line = 'Day ' + p.day + ': the 90 days are done. Time for the fasting retest.';
    else line = 'Week ' + p.week + ', day ' + p.day + ' of ' + (p.days || 90) + '. Fasting retest in ' + p.retest + '.';
    $('t-plan').textContent = line;
    $('set-start').value = p.start_date || todayStr();
    renderFirstRun();
    renderReminder();
    renderWeek();
    renderWeight();
    renderLog();
  }

  // -- settings
  $('t-settings').addEventListener('click', function () {
    var s = $('settings'), open = s.hidden;
    show(s, open); this.setAttribute('aria-expanded', open ? 'true' : 'false');
  });
  $('set-save').addEventListener('click', function () {
    var v = $('set-start').value;
    $('set-err').textContent = '';
    api('PUT', '/api/plan', { start_date: v }).then(function () { show($('settings'), false); loadToday(); },
      function (e) { $('set-err').textContent = e.message; });
  });

  // -- first run: six short questions while the plan has no start date
  var FR = { step: 0, drinks: {}, active: false };
  var DRINKS = [['water', 'Water'], ['tea', 'Coffee or tea, unsweetened'], ['milktea', 'Milk tea or sweet coffee'],
    ['soda', 'Soda'], ['juice', 'Juice'], ['alcohol', 'Beer, wine or spirits']];
  var FR_STEPS = [
    { q: 'When does your plan start?', p: 'Day 1 of the 90 days. The week grid and the reminders count from it.' },
    { q: 'What do you drink on a typical day?' },
    { q: 'What do you weigh this morning?', p: 'Weight is the only body measure the app keeps. Leave it empty to skip.' },
    { q: 'Which reminders do you want?', p: 'They show at the top of Today when they are due, in the app only.' },
    { q: 'Add a reminder for your drinks?', p: 'Sugary drinks and alcohol are the first things your plan cuts.' },
    { q: 'You are set up', p: 'Type or dictate what you ate, drank or did, or take a photo. Claude proposes entries with plan tags; nothing is saved until you tap Save.' }
  ];

  function renderFirstRun() {
    var sec = card('first-run');
    if (APP.plan && APP.plan.start_date && !FR.active) { show(sec, false); return; }
    if (!FR.active) { FR.active = true; FR.step = 0; }
    show(sec, true);
    var s = FR_STEPS[FR.step], body = clear($('fr-body'));
    $('fr-step').textContent = 'First run, question ' + (FR.step + 1) + ' of ' + FR_STEPS.length;
    $('fr-err').textContent = '';
    show($('fr-drinks'), FR.step === 1);
    $('fr-next').disabled = false;
    $('fr-next').textContent = FR.step === FR_STEPS.length - 1 ? 'Start' : 'Next';
    show($('fr-skip'), FR.step < FR_STEPS.length - 1);
    if (FR.step !== 1) {
      body.appendChild(h('h2', { class: 'h2', id: 'fr-h', text: s.q }));
      if (s.p) body.appendChild(h('p', { class: 'sub', text: s.p }));
      sec.setAttribute('aria-labelledby', 'fr-h');
    } else {
      sec.setAttribute('aria-labelledby', 'fr-q');
    }
    if (FR.step === 0) {
      body.appendChild(h('label', { for: 'fr-date', class: 'label', text: 'Start date' }));
      body.appendChild(h('input', { id: 'fr-date', class: 'input', type: 'date', value: (APP.plan && APP.plan.start_date) || todayStr(), style: 'max-width: 220px' }));
    } else if (FR.step === 1) {
      var list = clear($('fr-drink-list'));
      DRINKS.forEach(function (d) {
        var box = h('input', { type: 'checkbox', checked: !!FR.drinks[d[0]], onchange: function () { FR.drinks[d[0]] = box.checked; frDrinksNext(); } });
        list.appendChild(h('label', { class: 'r' }, [box, h('span', { text: d[1] })]));
      });
      frDrinksNext();
    } else if (FR.step === 2) {
      body.appendChild(h('label', { for: 'fr-lb', class: 'label', text: 'Weight in pounds' }));
      body.appendChild(h('input', { id: 'fr-lb', class: 'input', type: 'number', step: '0.1', min: '80', max: '500', inputmode: 'decimal', style: 'max-width: 160px' }));
    } else if (FR.step === 3) {
      var ul = h('ul', { class: 'rlist' });
      body.appendChild(ul);
      api('GET', '/api/reminders').then(function (r) {
        (r.reminders || []).filter(function (x) { return !x.own; }).forEach(function (x) { ul.appendChild(reminderRow(x)); });
      }, function (e) { $('fr-err').textContent = e.message; });
    } else if (FR.step === 4) {
      FR.suggest = frSuggestions();
      if (!FR.suggest.length) body.appendChild(h('p', { class: 'p', text: 'Your drinks are already on plan. Nothing to add.' }));
      var wrap = h('div', { class: 'wrap' });
      FR.suggest.forEach(function (sg) {
        var box = h('input', { type: 'checkbox', checked: true, onchange: function () { sg.on = box.checked; } });
        sg.on = true;
        wrap.appendChild(h('label', { class: 'r' }, [box, h('span', { text: sg.title + ', ' + daysText(sg.days).toLowerCase() + ' at ' + clockHM(sg.time) })]));
      });
      body.appendChild(wrap);
    }
  }
  function frDrinksNext() {
    var any = DRINKS.some(function (d) { return FR.drinks[d[0]]; });
    $('fr-next').disabled = !any;
  }
  function frSuggestions() {
    var out = [];
    if (FR.drinks.milktea || FR.drinks.soda || FR.drinks.juice) out.push({ title: 'Unsweetened tea instead of milk tea', time: '15:00', days: [0, 1, 2, 3, 4] });
    if (FR.drinks.alcohol) out.push({ title: 'Sparkling water instead of a drink tonight', time: '18:30', days: [0, 1, 2, 3, 4, 5, 6] });
    return out;
  }
  $('fr-next').addEventListener('click', function () {
    var btn = this, step = FR.step, work = Promise.resolve();
    if (step === 0) {
      var d = $('fr-date').value;
      if (!d) { $('fr-err').textContent = 'Pick the day your plan starts.'; return; }
      work = api('PUT', '/api/plan', { start_date: d }).then(function (p) { APP.plan = p; });
    } else if (step === 2) {
      var v = $('fr-lb').value.trim();
      if (v) {
        var lb = parseFloat(v);
        if (!(lb >= 80 && lb <= 500)) { $('fr-err').textContent = 'Enter a weight between 80 and 500 lb.'; return; }
        work = api('POST', '/api/entries', { kind: 'weight', at: nowStr(), pounds: Math.round(lb * 10) / 10, source: 'typed' });
      }
    } else if (step === 4) {
      work = (FR.suggest || []).filter(function (s) { return s.on; }).reduce(function (pr, s) {
        return pr.then(function () { return api('POST', '/api/reminders', { title: s.title, time: s.time, days: s.days }); });
      }, Promise.resolve());
    } else if (step === FR_STEPS.length - 1) {
      FR.active = false; loadToday(); return;
    }
    btn.disabled = true;
    work.then(function () { FR.step = step + 1; renderFirstRun(); }, function (e) { btn.disabled = false; $('fr-err').textContent = e.message; });
  });
  $('fr-skip').addEventListener('click', function () {
    var work = (APP.plan && APP.plan.start_date) ? Promise.resolve() : api('PUT', '/api/plan', { start_date: ($('fr-date') && $('fr-date').value) || todayStr() });
    work.then(function () { FR.active = false; loadToday(); }, function (e) { $('fr-err').textContent = e.message; });
  });

  // -- the reminder that is due
  var REM_TEXT = {
    walk: ['After-dinner walk', '10 to 15 minutes at an easy pace. It blunts the rise in triglycerides and glucose after a meal.'],
    aerobic: [null, 'Brisk means you can talk in full sentences but not sing. Only brisk minutes count toward your aerobic goal.'],
    strength: [null, 'At home, no equipment: chair squats, push-ups, backpack rows, lunges, glute bridges and a plank, 10 to 15 reps each.'],
    long: [null, 'The longer session of the week, at a brisk pace: a walk, a ride or a hike.'],
    fish: [null, 'Salmon, mackerel, sardines, herring, yellowtail or fatty tuna, about 3 to 4 oz. Sashimi rather than sushi.'],
    weigh: [null, 'Before breakfast, on the same scale. Swings of 1 to 2 lb from day to day are normal.']
  };

  function renderReminder() {
    var sec = $('t-reminder'), t = APP.today;
    var st = REM.status && REM.status.date === t.date ? REM.status : null;
    var r = st ? st.reminder : t.reminder;
    show($('rem-err'), false);
    if (!r) { show(sec, false); return; }
    show(sec, true);
    var txt = r.key ? REM_TEXT[r.key] : null;
    $('rem-kicker').textContent = r.own ? 'Reminder, your own' : 'Reminder, from your plan';
    $('next-h').textContent = (txt && txt[0]) || r.title;
    $('rem-text').textContent = r.key ? txt[1] : 'Every ' + daysText(r.days).toLowerCase().replace(/^every /, '') + ' at ' + clockHM(r.time) + '.';
    show($('rem-text'), true);
    var doBtn = $('rem-do'), skip = $('rem-skip');
    doBtn.textContent = { walk: 'Done, 12 min', aerobic: 'Start timer', long: 'Start timer', strength: 'Done, one round', fish: 'Log a meal', weigh: 'Log weight' }[r.key] || 'Done';
    skip.textContent = r.key === 'walk' ? 'Skip tonight' : 'Skip today';
    show($('rem-actions'), !st);
    show($('rem-done'), !!st && st.kind === 'done');
    show($('rem-skipped'), !!st && st.kind === 'skipped');
    if (st && st.kind === 'done') $('rem-done-text').textContent = st.text;
    if (st && st.kind === 'skipped') $('rem-skipped-text').textContent = r.key === 'walk' ? "Skipped tonight. Tomorrow's walk shows up after dinner." : 'Skipped for today. It shows again on its next day.';
  }

  function remFail(e) { $('rem-err').textContent = e.message; show($('rem-err'), true); }

  $('rem-do').addEventListener('click', function () {
    var r = APP.today.reminder, at = nowStr(), entry = null;
    if (!r) return;
    if (r.key === 'fish') { go('tell'); return; }
    if (r.key === 'weigh') { openWeight(); return; }
    if (r.key === 'walk') entry = { kind: 'exercise', at: at, title: 'Easy walk after dinner, 12 min', counts_as: 'dinner_walk', minutes: 12, source: 'tap' };
    else if (r.key === 'aerobic' || r.key === 'long') entry = { kind: 'exercise', at: at, title: r.key === 'long' ? 'Longer aerobic session' : 'Brisk walk', counts_as: 'aerobic', running: true, source: 'tap' };
    else if (r.key === 'strength') entry = { kind: 'exercise', at: at, title: r.title, counts_as: 'strength', source: 'tap' };
    var work = entry ? api('POST', '/api/entries', entry) : api('POST', '/api/reminders/' + r.id + '/skip', { date: APP.today.date });
    work.then(function (made) {
      var text = 'Done for today.';
      if (entry && r.key === 'walk') {
        var c = weekCounts(APP.weekEntries.concat([made]));
        text = 'Logged at ' + clock(made.at) + '. That is ' + c.walks + ' of 7 dinner walks this week.';
      } else if (entry && entry.running) text = 'Timer started at ' + clock(made.at) + '. Stop it from Today\'s log when you are back.';
      else if (entry) text = 'Logged at ' + clock(made.at) + '.';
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

  // -- the week grid
  function renderWeek() {
    var w = APP.week, rows = clear($('wk-rows'));
    var head = $('wk-head').children, idx = w && w.today ? (parseAt(w.today).getDay() + 6) % 7 : -1;
    for (var i = 1; i < head.length; i++) head[i].className = (i - 1 === idx) ? 'now' : '';
    var NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
    var SAY = { on: 'on plan', off: 'off plan', due: 'due today', missed: 'missed', plan: 'planned', none: 'nothing' };
    ((w && w.rows) || []).forEach(function (r) {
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
    var w = APP.today.weight, p = APP.plan || {};
    var spark = $('wt-spark');
    if (!w) {
      $('wt-h').textContent = 'Weight';
      $('wt-value').textContent = 'No weight yet';
      $('wt-delta').textContent = 'Log one in the morning, before breakfast.';
      show(spark, false);
    } else {
      var last = w.series && w.series.length ? w.series[w.series.length - 1].date : APP.today.date;
      $('wt-h').textContent = last === APP.today.date ? 'Weight, this morning' : 'Weight, ' + dayName(last);
      $('wt-value').textContent = w.pounds.toFixed(1) + ' lb';
      var since = '';
      if (p.start_date) {
        var days = Math.round((parseAt(APP.today.date) - parseAt(p.start_date)) / 86400000);
        since = days >= 0 && days < 7 ? 'on ' + WD_LONG[parseAt(p.start_date).getDay()] : 'on ' + MON[parseAt(p.start_date).getMonth()] + ' ' + parseAt(p.start_date).getDate();
      }
      var ch = w.change, txt = '';
      if (ch === null || ch === undefined || !p.start_date) txt = '';
      else if (ch < 0) txt = 'Down ' + Math.abs(ch).toFixed(1) + ' lb since you started ' + since + '.';
      else if (ch > 0) txt = 'Up ' + ch.toFixed(1) + ' lb since you started ' + since + '.';
      else txt = 'Same as when you started ' + since + '.';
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
    show(card('empty-day'), entries.length === 0);
    if (!entries.length) $('empty-text').textContent = emptyDayText(t.date);
    entries.forEach(function (e) {
      var counts = inWeek(e.at) ? weekCounts(APP.weekEntries, e) : null;
      var src = SOURCE[e.source] || 'Typed';
      if (e.ai && e.ai.proposed) src += e.ai.edited ? ', Claude, edited' : ', Claude';
      var what = h('div', { class: 'what' }, [
        h('button', { class: 'edit', type: 'button', 'aria-label': 'Edit ' + e.title, onclick: function () { go('entry/' + e.id); } }, [h('p', { class: 'title', text: e.title })])
      ]);
      var chips = entryChips(e, counts);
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
  function emptyDayText(date) {
    var d = parseAt(date), day = WD_LONG[d.getDay()], wd = (d.getDay() + 6) % 7;
    var plan = { 0: 'a brisk walk or cycling day', 1: 'a strength day', 2: 'a brisk walk or cycling day', 3: 'a rest day on your plan, or an easy walk', 4: 'a strength day', 5: 'the day for the longer aerobic session', 6: 'a brisk walk or cycling day' }[wd];
    var first = new Date().getHours() < 11 ? 'Start with breakfast' : 'Start with your last meal';
    return day + ' is ' + plan + (wd === 3 ? '. ' : ' on your plan. ') + first + ': type it, dictate it or snap it.';
  }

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
    if (p.op === 'create' && e.kind === 'exercise' && (e.running || e.minutes === null || e.minutes === undefined) && e.counts_as !== 'strength') {
      it.ask = true;
      it.end = e.running ? 'going' : 'unknown';
      it.pace = e.counts_as === 'aerobic' ? 'brisk' : (e.counts_as === 'dinner_walk' ? null : 'easy');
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
        if (it.pace) out.counts_as = it.pace === 'brisk' ? 'aerobic' : 'none';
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
    var c = weekCounts(APP.weekEntries), target = aerobicTarget(), m = parseInt(it.mins, 10);
    if (it.end === 'going') return 'A timer starts from the photo\'s time. End it with one tap on Today, or with a second photo when you are back.';
    if (it.end === 'unknown') return 'Saved as a walk with no minutes. It shows on your week but adds nothing to the aerobic total.';
    if (!(m >= 1 && m <= 300)) return 'Enter the minutes and I will count them toward this week.';
    if (e.counts_as === 'aerobic') return m + ' brisk minutes brings this week to ' + (c.aerobic + m) + ' of ' + target + ' aerobic minutes.';
    if (e.counts_as === 'dinner_walk') return 'The dinner walk for ' + WD_LONG[parseAt(e.at).getDay()] + '.';
    return 'Easy walks help after meals, but only brisk minutes count toward the aerobic goal. This week stays at ' + c.aerobic + ' of ' + target + '.';
  }

  // "Was: 15 min." for a correction.
  function wasText(before, after) {
    if (!before) return '';
    if (before.minutes !== after.minutes && before.kind === 'exercise') return 'Was: ' + (before.minutes ? before.minutes + ' min' : 'no duration') + '.';
    if (before.pounds !== after.pounds && before.kind === 'weight') return 'Was: ' + before.pounds.toFixed(1) + ' lb.';
    if (before.title !== after.title) return 'Was: ' + before.title + '.';
    if (before.at !== after.at) return 'Was: ' + whenText(before.at) + '.';
    if (JSON.stringify(before.tags || []) !== JSON.stringify(after.tags || [])) return 'Was: ' + ((before.tags || []).map(function (t) { return TAG_TEXT[t] || t; }).join(', ') || 'no tags') + '.';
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
    var c = weekCounts(APP.weekEntries), m = parseInt(it.mins, 10), target = aerobicTarget();
    if (it.end === 'going') return [chip('Timer running since ' + clock(e.at), 'plain')];
    if (it.end === 'unknown') return [chip('No duration', 'plain')];
    if (!(m >= 1 && m <= 300)) return [chip('Minutes needed', 'plain')];
    if (e.counts_as === 'aerobic') return [chip('Aerobic ' + (c.aerobic + (inWeek(e.at) ? m : 0)) + ' of ' + target + ' min', 'on')];
    if (e.counts_as === 'dinner_walk') return [chip('Dinner walk', 'on')];
    return [chip('Easy walk, ' + m + ' min', 'plain')];
  }

  // Chips of a proposal, with this week's counts as they would be after Save.
  function previewChips(it, e) {
    if (!inWeek(e.at || nowStr())) return entryChips(e, null);
    var others = APP.weekEntries.filter(function (x) { return !(it.op === 'update' && x.id === it.p.id); });
    var me = Object.assign({ id: 1e9, at: e.at || nowStr() }, e);
    return entryChips(me, weekCounts(others.concat([me]), me));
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
    // Take back what Save did: delete what it created, put corrections back as they were.
    var kept = items.filter(function (it) { return !it.removed; });
    return saved.reduce(function (pr, e, i) {
      var it = kept[i];
      return pr.then(function () {
        if (it && it.op === 'update' && it.p.before) {
          var b = it.p.before, back = {};
          ['title', 'at', 'line', 'tags', 'counts_as', 'minutes', 'running', 'pounds'].forEach(function (k) { if (k in b && b[k] !== undefined) back[k] = b[k]; });
          if (b.kind !== 'exercise') { delete back.counts_as; delete back.minutes; delete back.running; }
          if (b.kind !== 'weight') delete back.pounds;
          if (b.kind !== 'meal' && b.kind !== 'drink') delete back.tags;
          return api('PATCH', '/api/entries/' + e.id, back);
        }
        return api('DELETE', '/api/entries/' + e.id);
      });
    }, Promise.resolve());
  }

  function refreshWeek() {
    return api('GET', '/api/week').then(function (w) {
      APP.week = w;
      return api('GET', '/api/entries?from=' + w.week_start + '&to=' + addDays(w.week_start, 6)).then(function (r) { APP.weekEntries = r.entries || []; });
    }).catch(function () { /* the chips just show less */ });
  }
  function ensurePlan() {
    if (APP.plan) return Promise.resolve();
    return api('GET', '/api/plan').then(function (p) { APP.plan = p; }).catch(function () {});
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
    Promise.all([api('POST', '/api/propose', { text: rv.text, now: nowStr() }, rv.ctrl && rv.ctrl.signal), refreshWeek(), ensurePlan()]).then(function (res) {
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
    if (dropped) s += ' ' + cap(numWord(dropped)) + (dropped === 1 ? ' more broke a rule of the plan and was' : ' more broke a rule of the plan and were') + ' left out.';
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
    Promise.all([api('POST', '/api/propose', body, ph.ctrl && ph.ctrl.signal), refreshWeek(), ensurePlan()]).then(function (res) {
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
      if (res.dropped) $('ph-err').textContent = cap(numWord(res.dropped)) + ' more proposal' + (res.dropped === 1 ? ' broke a rule of the plan and was' : 's broke a rule of the plan and were') + ' left out.';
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
        var first = ph.saved[0] || {}, c = weekCounts(APP.weekEntries), title = 'Saved ' + plural(ph.saved.length, 'entry', 'entries'), note;
        if (ph.saved.length === 1 && first.kind === 'exercise' && first.running) {
          title = 'Timer started at ' + clock(first.at);
          note = 'The walk shows on Today with a running clock. The photo itself was not kept.';
        } else if (ph.saved.length === 1 && first.kind === 'exercise' && first.minutes === null) {
          note = 'Logged without a duration. You can add the minutes later from Today.';
        } else if (ph.saved.length === 1 && first.kind === 'exercise' && first.counts_as === 'aerobic') {
          note = 'Aerobic is now ' + c.aerobic + ' of ' + aerobicTarget() + ' minutes for the week. The photo itself was not kept.';
        } else if (ph.saved.length === 1 && first.kind === 'exercise' && first.counts_as === 'none') {
          note = 'Logged as an easy walk. Aerobic minutes are unchanged.';
        } else if (ph.saved.some(function (e) { return e.kind === 'meal' && (e.tags || []).indexOf('fatty_fish') >= 0; })) {
          note = 'Fatty fish is now ' + c.fish + ' of 2 for the week. The photo itself was not kept.';
        } else {
          note = 'Your week is updated. The photo itself was not kept.';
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

  function loadReminders() {
    return api('GET', '/api/reminders').then(function (r) {
      var plan = clear($('rm-plan')), own = clear($('rm-own'));
      var all = r.reminders || [], mine = all.filter(function (x) { return x.own; });
      all.filter(function (x) { return !x.own; }).forEach(function (x) { plan.appendChild(reminderRow(x)); });
      mine.forEach(function (x) {
        own.appendChild(h('li', null, [
          h('div', { class: 'grow col g2' }, [h('span', { class: 't', text: x.title }), h('span', { class: 'w', text: daysText(x.days) + ', ' + clockHM(x.time) })]),
          h('button', { class: 'b btn s secondary', type: 'button', 'aria-label': 'Delete reminder: ' + x.title, text: 'Delete', onclick: function () {
            api('DELETE', '/api/reminders/' + x.id).then(function () { $('rm-note').textContent = 'Deleted.'; loadReminders(); }, function (e) { $('rm-note').textContent = e.message; });
          } })
        ]));
      });
      show($('rm-none'), mine.length === 0);
    }, function (e) { $('rm-note').textContent = e.message; });
  }

  function reminderRow(x) {
    var onText = h('span', { class: 'onoff', 'aria-hidden': 'true', text: x.enabled ? 'On' : 'Off' });
    var box = h('input', { type: 'checkbox', role: 'switch', 'aria-label': x.title + ' reminder', checked: !!x.enabled });
    box.addEventListener('change', function () {
      var want = box.checked;
      onText.textContent = want ? 'On' : 'Off';
      api('PATCH', '/api/reminders/' + x.id, { enabled: want }).then(function (r) { x.enabled = r.enabled; }, function (e) {
        box.checked = !want; onText.textContent = !want ? 'On' : 'Off';
        var note = $('rm-note'); if (note) note.textContent = e.message;
      });
    });
    return h('li', null, [
      h('div', { class: 'grow col g2' }, [h('span', { class: 't', text: x.title }), h('span', { class: 'w', text: daysText(x.days) + ', ' + clockHM(x.time) })]),
      onText,
      h('label', { class: 'sw' }, [box, h('span')])
    ]);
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
      $('rm-note').textContent = 'Added. It will show on Today at ' + clockHM(time.slice(0, 5)) + '.';
      loadReminders();
    }, function (err) { $('rm-note').textContent = err.message; });
  });

  // ================================================================ Log by hand, and edit an entry
  var MN = { id: null, entry: null };
  (function buildManual() {
    function group(el, name, opts, type) {
      opts.forEach(function (o) {
        el.appendChild(h('label', { class: 'r' }, [h('input', { type: type || 'radio', name: name, value: o[0], checked: !!o[2] }), h('span', { text: o[1] })]));
      });
    }
    group($('mn-sugar'), 'mn-sugar', [['added_sugar:none', 'None'], ['added_sugar:some', 'Some'], ['added_sugar:high', 'High'], ['', 'Not sure', true]]);
    group($('mn-carbs'), 'mn-carbs', [['refined_carbs:minimal', 'Minimal'], ['refined_carbs:small', 'Small'], ['refined_carbs:large', 'Large'], ['', 'Not sure', true]]);
    group($('mn-other'), 'mn-other', [['whole_grain', 'Whole grain'], ['fatty_fish', 'Fatty fish'], ['alcohol', 'Alcohol'], ['fried_food', 'Fried food'], ['late_meal', 'Late meal']], 'checkbox');
    group($('mn-counts'), 'mn-counts', [['aerobic', 'Aerobic, brisk', true], ['strength', 'Strength'], ['dinner_walk', 'Dinner walk'], ['none', 'Other']]);
  })();
  function mnVal(name) { var el = document.querySelector('input[name="' + name + '"]:checked'); return el ? el.value : ''; }
  function mnSet(name, value) { Array.prototype.forEach.call(document.querySelectorAll('input[name="' + name + '"]'), function (el) { el.checked = el.value === value; }); }
  function mnKind() {
    var k = mnVal('mn-kind');
    show($('mn-food'), k === 'meal' || k === 'drink');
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
      mnSet('mn-kind', 'meal'); mnSet('mn-sugar', ''); mnSet('mn-carbs', ''); mnSet('mn-counts', 'aerobic'); mnSet('mn-dur', 'minutes');
      $('mn-at').value = nowStr();
      mnKind();
      return;
    }
    api('GET', '/api/entries/' + id).then(function (e) {
      MN.entry = e;
      mnSet('mn-kind', e.kind);
      $('mn-title').value = e.title || '';
      $('mn-at').value = e.at;
      $('mn-line').value = e.line || '';
      var tags = e.tags || [];
      mnSet('mn-sugar', tags.filter(function (t) { return t.indexOf('added_sugar:') === 0; })[0] || '');
      mnSet('mn-carbs', tags.filter(function (t) { return t.indexOf('refined_carbs:') === 0; })[0] || '');
      Array.prototype.forEach.call(document.querySelectorAll('input[name="mn-other"]'), function (el) { el.checked = tags.indexOf(el.value) >= 0; });
      mnSet('mn-counts', e.counts_as || 'none');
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
    if (kind === 'meal' || kind === 'drink') {
      f.tags = [mnVal('mn-sugar'), mnVal('mn-carbs')].filter(Boolean);
      Array.prototype.forEach.call(document.querySelectorAll('input[name="mn-other"]:checked'), function (el) { f.tags.push(el.value); });
    } else if (kind === 'exercise') {
      f.counts_as = mnVal('mn-counts');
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
