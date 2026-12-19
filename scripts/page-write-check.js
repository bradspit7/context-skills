/*
 * page-write-check.js -- before a page-driven write to a live site, pair every form label with
 * ITS OWN control, and refuse to Save unless the whole form is exactly the intended state.
 *
 * Why (measured once on a live site): a live write climbed from a label to the first ancestor
 * holding a matching control. That ancestor held several fields, so a neighbouring Yes/No was
 * set, and a pre-Save check that printed one blended string was read as a pass.
 *
 * Usage: on the FIRST page of a site, read this file and pass its whole text to the browser's
 * page-script tool (Claude in Chrome javascript_tool, Playwright evaluate); it defines
 * window.pageWriteCheck and prints a one-line reload (if your tool printed nothing, run
 * pageWriteCheck.reloadLine()). On the NEXT pages of the same site in the same tab, run that
 * line instead of the file (Playwright: `async () => { <line> }`); it prints nothing when it
 * loaded, and throws when it did not. Then, on every page:
 *   var before = pageWriteCheck.snapshot(opts);   // before.text: one "Label: value" line per field
 *   pageWriteCheck.set('Wheelchair accessible entrance', 'Yes', opts);  // refuses on 0 or 2+ matches
 *   pageWriteCheck.verify(before, {'Wheelchair accessible entrance': 'Yes'}, opts);
 * Press Save ONLY when verify() returns ok:true; otherwise read its .text and fix first. After
 * Save, still read the result back: the site's own review step can change what lands. After
 * the LAST save, run pageWriteCheck.forget() on each site you loaded it on.
 * opts (optional): {root: element or CSS selector to scope to, labelSelector: CSS for labels,
 *   notChecked: [labels] verify() leaves out of its comparison and lists as NOT CHECKED lines}.
 * verify() refuses a field it cannot read (kind "unobservable"; value null: no control of its
 * own, or ANY of its controls unreadable), since a change there would go unseen: pass a
 * root/labelSelector that pairs it with its control, or, accepting the risk, name it in
 * opts.notChecked (the ok text then says how many fields were not checked).
 * Each snapshot row carries value (display text: parts joined " | ", selections ", ") and state
 * (JSON of the same structured parts). verify() compares state for "changed", so two selections
 * "A" + "B" never pass as one option named "A, B"; an intended field compares its display value
 * to the intended string. verify() throws on a before object whose rows lack state.
 *
 * The reload (2026-11-12: the whole file used to be re-sent on every page). A full load
 * keeps its own code (this function's text, not this comment) in sessionStorage under the key
 * "pwc" (never localStorage: sessionStorage is per tab and per origin, and ends with the tab).
 * The line reads that copy and runs it only when the first 4 bytes of its SHA-256 (over its
 * UTF-8), read as a little-endian 32-bit number (the 8 hex digits after "0x" in the line), equal
 * the full load's; otherwise it throws "no match - paste the full file" and defines nothing. The
 * digest covers every character, so a copy of another length fails it too; a separate length
 * test does not fit in the line's 200 characters and could catch no same-length change the
 * digest misses. If the page refuses eval (a CSP without 'unsafe-eval'; measured in headless
 * Chromium: code run through CDP's Runtime.evaluate, the call javascript_tool makes, is exempt,
 * page code is not), it throws the browser's EvalError text plus " - paste the full file". This
 * catches a copy the page or another script changed; it is no defence against a hostile page,
 * which could replace the functions the line calls. When the copy cannot be stored or the page
 * cannot hash it, the full load prints NO RELOAD LINE and why: paste the full file on every page.
 *
 * Pairing never uses "first ancestor containing a matching control". A label owns: its own
 * for=/wrapped control; else the controls of the SMALLEST ancestor that holds no other label;
 * else unclaimed controls on its own rendered row. A control claimed twice belongs to no one,
 * and a label with no control of its own reads "(NO CONTROL OF ITS OWN)" and cannot be set.
 * A legend whose fieldset holds other labels is a section title, not a field.
 * Controls: native inputs, selects (a multiple select reads every selection) and textareas;
 * ARIA radio/checkbox/switch/pressed buttons; contenteditable; and the ARIA value widgets
 * (combobox, listbox, spinbutton, slider, textbox, searchbox), read as aria-valuetext, else
 * aria-valuenow, else a listbox's selected options, else their own text. A listbox's options are
 * its [role=option] descendants plus the elements its aria-owns ids name; one is selected when
 * aria-selected or aria-checked is "true". A listbox with no options, or whose options carry
 * neither attribute, is UNREADABLE (null), never blank. set() refuses a multiple select or an
 * ARIA value widget it cannot type into: set those by hand. An EMPTY widget wrapping the field's
 * own input (div[role=combobox] > input) is not a second input: set() writes the innermost one,
 * and still refuses a field with two independent inputs, or a wrapper with a value of its own
 * (a contenteditable holding text and an input), before writing anything.
 * Keys: a label two fields share gets "#n" keys, never equal to another field's key, and verify()
 * refuses (kind "duplicate-key") a snapshot that still repeats one.
 */
(function pageWriteCheckMain() {
  'use strict';
  var DEFAULT_LABELS = 'legend, label, [data-pwc-label]';
  var ROLE_WIDGETS = '[role=combobox], [role=listbox], [role=spinbutton], [role=slider],' +
    ' [role=textbox], [role=searchbox]';
  var CONTROLS = 'input:not([type=hidden]):not([type=submit]):not([type=button])' +
    ':not([type=reset]):not([type=image]), select, textarea, [role=radio], [role=checkbox],' +
    ' [role=switch], button[aria-pressed], [contenteditable=true], ' + ROLE_WIDGETS;
  var CHOICE = 'input[type=radio], input[type=checkbox], [role=radio], [role=checkbox],' +
    ' [role=switch], button[aria-pressed]';

  function norm(s) { return String(s == null ? '' : s).replace(/\s+/g, ' ').trim(); }
  function key(s) { return norm(s).toLowerCase(); }
  function list(nodes) { return Array.prototype.slice.call(nodes); }

  function ownText(el) {            // the label's text without any control text inside it
    var c = el.cloneNode(true);
    list(c.querySelectorAll(CONTROLS + ', option')).forEach(function (n) { n.remove(); });
    return norm(c.textContent);
  }

  function rootOf(opts) {
    var r = opts && opts.root;
    r = typeof r === 'string' ? document.querySelector(r) : r;
    if (opts && opts.root && !r) throw new Error('pageWriteCheck: root ' + opts.root + ' not found');
    return r || document.body;
  }

  function findLabels(root, selector) {
    var radioOption = function (el) {   // "Yes" beside a radio is an option, not a field label
      var c = el.tagName === 'LABEL' && (el.control || el.querySelector('input'));
      return !!c && c.type === 'radio';
    };
    var labels = list(root.querySelectorAll(selector)).filter(function (el) {
      return !radioOption(el) && ownText(el);
    });
    var groups = new Map();             // label element -> the group it names (aria-labelledby)
    list(root.querySelectorAll('[role=radiogroup][aria-labelledby], [role=group][aria-labelledby]'))
      .forEach(function (g) {
        g.getAttribute('aria-labelledby').split(/\s+/).forEach(function (id) {
          var t = document.getElementById(id);
          if (t && root.contains(t) && ownText(t)) {
            groups.set(t, g);
            if (labels.indexOf(t) < 0) labels.push(t);
          }
        });
      });
    // A legend whose own fieldset holds another kept label titles a section, not a field. This
    // runs after the radio-option filter, so a radio fieldset's legend stays its field's label.
    labels = labels.filter(function (l) {
      var fs = l.tagName === 'LEGEND' && l.parentElement && l.parentElement.tagName === 'FIELDSET'
        ? l.parentElement : null;
      return !fs || groups.has(l) ||
        !labels.some(function (o) { return o !== l && !l.contains(o) && fs.contains(o); });
    });
    labels = labels.filter(function (l) {         // keep the outermost of nested labels
      return !labels.some(function (o) { return o !== l && o.contains(l); });
    });
    return { labels: labels, groups: groups };
  }

  // Give each field its own controls. Rule order: own pointer, smallest one-label box, row.
  function pair(fields, labels, groups, all, root) {
    fields.forEach(function (f) {
      var group = groups.get(f.el);
      if (group) { f.controls = all.filter(function (c) { return group.contains(c); }); f.how = 'aria-labelledby'; return; }
      if (f.el.tagName === 'LABEL' && f.el.control) { f.controls = [f.el.control]; f.how = 'for'; return; }
      for (var box = f.el; box; box = box === root ? null : box.parentElement) {
        var inBox = labels.filter(function (l) { return box.contains(l); }).length;
        if (inBox > 1) { f.wide = box; break; }   // this box would span another field: stop
        var cs = all.filter(function (c) { return box.contains(c); });
        if (cs.length) { f.controls = cs; f.how = 'container'; return; }
      }
    });
    var taken = new Set();
    fields.forEach(function (f) { f.controls.forEach(function (c) { taken.add(c); }); });
    var rows = new Map();               // control -> labels whose rendered row it sits on
    fields.filter(function (f) { return !f.controls.length && f.wide; }).forEach(function (f) {
      var r = f.el.getBoundingClientRect(), mid = (r.top + r.bottom) / 2;
      if (!r.height) return;
      all.forEach(function (c) {
        var q = c.getBoundingClientRect();
        if (taken.has(c) || !f.wide.contains(c) || !q.height || mid < q.top || mid > q.bottom) return;
        rows.set(c, (rows.get(c) || []).concat([f]));
      });
    });
    rows.forEach(function (fs, c) {
      if (fs.length === 1) { fs[0].controls.push(c); fs[0].how = 'row'; }
    });
    var claims = new Map();             // a control claimed by two fields belongs to neither
    fields.forEach(function (f) { f.controls.forEach(function (c) { claims.set(c, (claims.get(c) || 0) + 1); }); });
    fields.forEach(function (f) {
      var mine = f.controls.filter(function (c) { return claims.get(c) === 1; });
      if (mine.length !== f.controls.length) f.how += ' (shared controls dropped)';
      f.controls = mine;
    });
  }

  function fields(opts) {
    var root = rootOf(opts);
    var found = findLabels(root, (opts && opts.labelSelector) || DEFAULT_LABELS);
    var all = list(root.querySelectorAll(CONTROLS));
    var out = found.labels.map(function (el) { return { label: ownText(el), el: el, controls: [], how: '' }; });
    pair(out, found.labels, found.groups, all, root);
    var owned = new Set();
    out.forEach(function (f) { f.controls.forEach(function (c) { owned.add(c); }); });
    all.filter(function (c) { return !owned.has(c); }).forEach(function (c, i) {
      var name = norm(c.getAttribute('aria-label') || c.name || c.id || c.textContent);
      out.push({ label: '(unlabelled ' + (i + 1) + ' ' + c.tagName.toLowerCase() + (name ? ' ' + name : '') + ')',
                 el: c, controls: [c], how: 'unlabelled' });
    });
    return out;
  }

  function isOn(c) {
    if (c.tagName === 'INPUT') return c.checked;
    return (c.getAttribute('aria-checked') || c.getAttribute('aria-pressed')) === 'true';
  }
  function choiceName(c) {
    if (c.tagName === 'INPUT') { var l = c.labels && c.labels[0]; return norm(l ? ownText(l) : c.value); }
    return norm(c.getAttribute('aria-label') || c.textContent || c.value);
  }
  function isToggle(choices) {      // one checkbox/switch/pressed-button: its value is on/off
    return choices.length === 1 && !choices[0].matches('input[type=radio], [role=radio]');
  }
  function texts(nodes) { return list(nodes).map(function (n) { return norm(n.textContent); }); }
  function listboxOptions(c) {      // [role=option] descendants, then what aria-owns points at
    var os = list(c.querySelectorAll('[role=option]'));
    (c.getAttribute('aria-owns') || '').split(/\s+/).forEach(function (id) {
      var o = id && document.getElementById(id);
      if (!o) return;
      var inner = list(o.querySelectorAll('[role=option]'));   // an owned group: its options
      (inner.length ? inner : [o]).forEach(function (x) { if (os.indexOf(x) < 0) os.push(x); });
    });
    return os;
  }
  function picked(o) {
    return o.getAttribute('aria-selected') === 'true' || o.getAttribute('aria-checked') === 'true';
  }
  // One control's value: a string, an array of the selected options' texts, or null when the
  // helper cannot read it (never '' for an unreadable control: blank would pass as unchanged).
  function controlValue(c) {
    if (c.tagName === 'SELECT') return texts(c.selectedOptions);   // every selection, not the first
    if (c.tagName === 'INPUT' || c.tagName === 'TEXTAREA') return String(c.value);
    if (c.matches(ROLE_WIDGETS)) {
      if (c.hasAttribute('aria-valuetext')) return norm(c.getAttribute('aria-valuetext'));
      if (c.hasAttribute('aria-valuenow')) return norm(c.getAttribute('aria-valuenow'));
      if (c.matches('[role=listbox]')) {
        var os = listboxOptions(c);
        var marked = os.some(function (o) { return o.hasAttribute('aria-selected') || o.hasAttribute('aria-checked'); });
        return marked ? texts(os.filter(picked)) : null;   // no options, or none marks selection
      }
      return ownText(c);              // its own text: a control nested inside is read on its own
    }
    return norm(c.textContent);
  }
  function display(v) { return Array.isArray(v) ? v.join(', ') : v; }
  // A field's {value: display text, state: comparison key}. The display joins parts with " | "
  // and selections with ", ", so it can collide ("A" + "B" selected vs one option named "A, B");
  // the state is the JSON of the same structured parts and keeps every boundary. Both are null
  // when the field has no control or any of its controls cannot be read.
  function readField(f) {
    if (!f.controls.length) return { value: null, state: null };
    var choices = f.controls.filter(function (c) { return c.matches(CHOICE); });
    var parts = [], unreadable = false;
    if (isToggle(choices)) parts.push(['toggle', isOn(choices[0]) ? 'on' : 'off']);
    else if (choices.length) parts.push(['choices', choices.filter(isOn).map(choiceName)]);
    f.controls.forEach(function (c) {
      if (c.matches(CHOICE)) return;
      var v = controlValue(c);
      if (v === null) { unreadable = true; return; }
      var wraps = f.controls.some(function (o) { return o !== c && c.contains(o); });
      if (!(wraps && display(v) === '')) parts.push([Array.isArray(v) ? 'list' : 'text', v]);   // an empty widget wrapping this field's own input
    });
    if (unreadable) return { value: null, state: null, unreadable: true };
    return { value: parts.map(function (p) { return display(p[1]); }).join(' | '), state: JSON.stringify(parts) };
  }
  function readValue(f) { return readField(f).value; }
  function show(v, unreadable) {
    return v == null ? (unreadable ? '(UNREADABLE)' : '(NO CONTROL OF ITS OWN)') : v === '' ? '(blank)' : v;
  }
  function showRow(r) { return show(r.value, r.unreadable); }

  function snapshot(opts) {
    var fs = fields(opts), count = {}, next = {}, used = new Set();
    fs.forEach(function (f) {
      count[key(f.label)] = (count[key(f.label)] || 0) + 1;
      used.add(key(f.label));          // a generated key may never equal any real label
    });
    var rows = fs.map(function (f) {
      var k = key(f.label), name = f.label;
      if (count[k] > 1) {              // "Phone #1", "Phone #2"; skip a number another key holds
        do { next[k] = (next[k] || 0) + 1; name = f.label + ' #' + next[k]; } while (used.has(key(name)));
        used.add(key(name));
      }
      var read = readField(f);
      var row = { label: f.label, key: name, value: read.value, state: read.state, how: f.how };
      if (read.unreadable) row.unreadable = true;
      return row;
    });
    return { fields: rows, count: rows.length,
             text: rows.map(function (r) { return r.key + ': ' + showRow(r); }).join('\n') };
  }

  function refuse(msg) { return { ok: false, refused: msg, clicked: false }; }

  function unwritable(c) {          // why writeText() cannot set this control, or ''
    if (c.tagName === 'SELECT' && c.multiple) return 'is a multiple select (one value would deselect the rest)';
    if (c.tagName === 'SELECT' || c.tagName === 'INPUT' || c.tagName === 'TEXTAREA' || c.isContentEditable) return '';
    return 'is a ' + (c.getAttribute('role') || c.tagName.toLowerCase()) + ' widget the helper cannot type into';
  }

  function writeText(c, value) {
    if (c.tagName === 'SELECT') {
      var o = list(c.options).filter(function (x) { return key(x.textContent) === key(value); });
      if (o.length !== 1) return 'option "' + value + '" matches ' + o.length + ' options';
      c.value = o[0].value;
    } else if (c.tagName === 'INPUT' || c.tagName === 'TEXTAREA') {
      var proto = c.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, 'value').set.call(c, value);   // seen by React too
      c.dispatchEvent(new Event('input', { bubbles: true }));
    } else {
      c.textContent = value;
      c.dispatchEvent(new Event('input', { bubbles: true }));
    }
    c.dispatchEvent(new Event('change', { bubbles: true }));
    return '';
  }

  function set(label, value, opts) {
    var hits = fields(opts).filter(function (f) { return key(f.label) === key(label); });
    if (hits.length !== 1) return refuse('label "' + label + '" matches ' + hits.length + ' fields; clicked nothing');
    var f = hits[0];
    if (!f.controls.length) return refuse('"' + label + '" has no control of its own; clicked nothing');
    var choices = f.controls.filter(function (c) { return c.matches(CHOICE); });
    var inputs = f.controls.filter(function (c) { return !c.matches(CHOICE); });
    if (choices.length && inputs.length) return refuse('"' + label + '" mixes choices and text inputs; set it by hand');
    inputs = inputs.filter(function (c) {   // an EMPTY wrapper (div[role=combobox] around an input)
      var wraps = inputs.some(function (o) { return o !== c && c.contains(o); });   // is not a 2nd
      var v = controlValue(c);              // input; one with a value of its own (a contenteditable
      return !(wraps && v !== null && display(v) === '');   // holding text and an input) still is,
    });                                     // the same rule readField() uses to skip a wrapper
    if (inputs.length > 1) return refuse('"' + label + '" has ' + inputs.length + ' text inputs; set it by hand');
    var clicked = false;
    if (inputs.length) {
      var no = unwritable(inputs[0]);
      if (no) return refuse('"' + label + '" ' + no + '; set it by hand; changed nothing');
      var err = writeText(inputs[0], value);
      if (err) return refuse('"' + label + '": ' + err);
    } else if (isToggle(choices)) {
      var want = key(value);
      if (want !== 'on' && want !== 'off') return refuse('"' + label + '" is a toggle; pass "on" or "off"');
      if (isOn(choices[0]) !== (want === 'on')) { choices[0].click(); clicked = true; }
    } else {
      var opt = choices.filter(function (c) { return key(choiceName(c)) === key(value); });
      if (opt.length !== 1) return refuse('option "' + value + '" matches ' + opt.length + ' controls in "' + label + '"; clicked nothing');
      if (!isOn(opt[0])) { opt[0].click(); clicked = true; }
    }
    var now = readValue(f);
    if (key(now) !== key(value)) return { ok: false, refused: '"' + label + '" reads "' + show(now) + '" after the write', clicked: clicked };
    return { ok: true, label: f.label, value: now, clicked: clicked, how: f.how };
  }

  function verify(before, intended, opts) {
    if (!before || !Array.isArray(before.fields) ||
        before.fields.some(function (r) { return !r || !('state' in r); }))   // an older copy's snapshot
      throw new Error('pageWriteCheck.verify: pass the object snapshot() returned (rows carry .state)');
    var now = snapshot(opts), problems = [], named = new Set();
    [['before', before.fields], ['now', now.fields]].forEach(function (s) {   // before the Maps:
      var seen = new Set(), told = new Set();                                 // a Map keeps one row per key
      s[1].forEach(function (r) {
        if (seen.has(r.key) && !told.has(r.key)) {
          told.add(r.key);
          problems.push({ label: r.key, kind: 'duplicate-key', detail: 'names two fields in the ' + s[0] + ' snapshot; neither can be compared' });
        }
        seen.add(r.key);
      });
    });
    if (problems.length) return result(problems, [], now);
    var unchecked = [].concat((opts && opts.notChecked) || []).map(key);
    var skipped = function (r) { return unchecked.indexOf(key(r.label)) >= 0 || unchecked.indexOf(key(r.key)) >= 0; };
    var was = new Map(before.fields.map(function (r) { return [r.key, r]; }));
    var is = new Map(now.fields.map(function (r) { return [r.key, r]; }));
    var names = Object.keys(intended || {});
    if (!names.length) problems.push({ label: '(intended)', kind: 'empty', detail: 'names no field' });
    if (!now.fields.length) problems.push({ label: '(form)', kind: 'empty', detail: 'no fields found: wrong root or labelSelector' });
    names.forEach(function (label) {
      var hits = now.fields.filter(function (r) { return key(r.label) === key(label); });
      hits.forEach(function (r) { named.add(r.key); });
      if (hits.length !== 1) problems.push({ label: label, kind: 'not-one-field', detail: 'matches ' + hits.length + ' fields' });
      else if (hits[0].value !== String(intended[label]))   // exact: the gate is not lenient
        problems.push({ label: label, kind: 'not-intended', detail: 'intended "' + intended[label] + '", is "' + showRow(hits[0]) + '"' });
    });
    var notChecked = [];                // named fields are checked against intended, never skipped
    was.forEach(function (r, k) { if (!named.has(k) && skipped(r)) notChecked.push(k); });
    is.forEach(function (r, k) { if (!named.has(k) && skipped(r) && notChecked.indexOf(k) < 0) notChecked.push(k); });
    var compared = function (k) { return !named.has(k) && notChecked.indexOf(k) < 0; };
    was.forEach(function (r, k) {
      if (!compared(k)) return;
      if (!is.has(k)) { problems.push({ label: k, kind: 'disappeared', detail: 'was "' + showRow(r) + '"' }); return; }
      var n = is.get(k), a = showRow(r), b = showRow(n);
      if (n.state !== r.state || n.value !== r.value)   // the state keeps selection boundaries
        problems.push({ label: k, kind: 'changed', detail: '"' + a + '" -> "' + b + '"' +
          (a === b ? ' (same text, different parts: ' + r.state + ' -> ' + n.state + ')' : '') });
    });
    is.forEach(function (r, k) {
      if (!was.has(k) && compared(k)) problems.push({ label: k, kind: 'appeared', detail: 'now "' + showRow(r) + '"' });
    });
    var blind = new Set();              // a field read as null could have changed unseen
    before.fields.concat(now.fields).forEach(function (r) {
      if (r.value != null || !compared(r.key) || blind.has(r.key)) return;
      blind.add(r.key);
      problems.push({ label: r.key, kind: 'unobservable', detail: 'the helper cannot read its value, so a change' +
        ' there would go unseen; pass a labelSelector/root that pairs it with its control, or name it in' +
        ' opts.notChecked to accept it unchecked' });
    });
    return result(problems, notChecked, now);
  }

  function result(problems, notChecked, now) {
    var of = function (kind) { return problems.filter(function (p) { return p.kind === kind; }).map(function (p) { return p.label; }); };
    var n = notChecked.length;
    var head = problems.length ? problems.map(function (p) { return 'REFUSE ' + p.label + ': ' + p.kind + ' ' + p.detail; })
      : [n ? 'OK: every intended field is at its value and no other checked field changed; ' + n +
             (n === 1 ? ' field' : ' fields') + ' NOT CHECKED (opts.notChecked):'
           : 'OK: every intended field is at its value and nothing else changed'];
    return {
      ok: problems.length === 0, problems: problems,
      notIntended: of('not-intended').concat(of('not-one-field')), changed: of('changed'),
      unobservable: of('unobservable'), notChecked: notChecked,
      text: head.concat(notChecked.map(function (k) { return 'NOT CHECKED ' + k; })).join('\n'),
      snapshot: now.text
    };
  }

  // The store-once reload (header: "The reload"). The stored copy is this function's own text,
  // so what is stored is what ran, byte for byte, and the line's digest is of exactly that text.
  // No result here holds both "=" and ";" or "&": Claude in Chrome's javascript_tool (1.0.109)
  // withholds such a string as "[BLOCKED: Cookie/query string data]".
  var STORE_KEY = 'pwc';
  var SOURCE = '(' + pageWriteCheckMain.toString() + ')()';
  var storeError = '';
  try { window.sessionStorage.setItem(STORE_KEY, SOURCE); }
  catch (e) { storeError = 'this page keeps no sessionStorage copy (' + e.name + ')'; }

  // SHA-256 (FIPS 180-4), synchronous: a page-script tool in REPL mode does not await a Promise
  // result, so the full load must print the line itself. The line checks with crypto.subtle, so
  // a fault here makes the line refuse the good copy; it does not loosen the check.
  var SHA256_K = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2];
  function rotr(x, r) { return x >>> r | x << (32 - r); }
  function sha256Word0(text) {      // the first 32-bit word (big-endian) of SHA-256(UTF-8 text)
    var bytes = new TextEncoder().encode(text), n = bytes.length, i, t;
    var m = new Uint32Array(((n + 72) >> 6) << 4), w = new Uint32Array(64);   // padded blocks
    for (i = 0; i < n; i++) m[i >> 2] |= bytes[i] << (24 - 8 * (i & 3));
    m[n >> 2] |= 0x80 << (24 - 8 * (n & 3));
    m[m.length - 2] = Math.floor(n / 0x20000000);   // the length in bits, as two big-endian words
    m[m.length - 1] = n * 8;
    var H = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    for (var off = 0; off < m.length; off += 16) {
      for (t = 0; t < 64; t++) {
        w[t] = t < 16 ? m[off + t] : (rotr(w[t - 15], 7) ^ rotr(w[t - 15], 18) ^ w[t - 15] >>> 3) +
          (rotr(w[t - 2], 17) ^ rotr(w[t - 2], 19) ^ w[t - 2] >>> 10) + w[t - 7] + w[t - 16];
      }
      var a = H[0], b = H[1], c = H[2], d = H[3], e = H[4], f = H[5], g = H[6], h = H[7];
      for (t = 0; t < 64; t++) {
        var t1 = h + (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) + (e & f ^ ~e & g) + SHA256_K[t] + w[t];
        var t2 = (rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) + (a & b ^ a & c ^ b & c);
        h = g; g = f; f = e; e = d + t1 | 0; d = c; c = b; b = a; a = t1 + t2 | 0;
      }
      H = [H[0] + a | 0, H[1] + b | 0, H[2] + c | 0, H[3] + d | 0,
           H[4] + e | 0, H[5] + f | 0, H[6] + g | 0, H[7] + h | 0];
    }
    return H[0] >>> 0;
  }
  // The 8 hex digits the line compares: the digest's first 4 bytes read as a LITTLE-endian 32-bit
  // number, which is what the line's new Uint32Array(digest)[0] reads on every Chrome platform.
  function linePrefix(text) {
    var v = sha256Word0(text);
    var le = ((v & 0xff) << 24 | (v >>> 8 & 0xff) << 16 | (v >>> 16 & 0xff) << 8 | v >>> 24) >>> 0;
    return ('0000000' + le.toString(16)).slice(-8);
  }

  function noLine(why) { return 'NO RELOAD LINE: ' + why + ' - paste the full file on every page'; }

  // The one line for the next pages of this site, or NO RELOAD LINE and the reason.
  function reloadLine() {
    var copy;
    if (storeError) return noLine(storeError);
    try { copy = window.sessionStorage.getItem(STORE_KEY); }
    catch (e) { return noLine('sessionStorage cannot be read (' + e.name + ')'); }
    if (copy !== SOURCE) return noLine('the stored copy is gone or changed, so run the full file again');
    if (!(window.crypto && window.crypto.subtle)) return noLine('this page has no crypto.subtle (not https)');
    var hex = linePrefix(SOURCE);
    if (hex === linePrefix('')) return noLine('the digest prefix equals an empty copy');   // a missing copy reads as ''
    return "try{let s=sessionStorage." + STORE_KEY + ",k=eval(new Uint32Array(await crypto.subtle.digest(" +
      "'SHA-256',new TextEncoder().encode(s)))[0]-0x" + hex + "?`throw'no match'`:s)}" +
      "catch(e){throw e+' - paste the full file'}";
  }

  function forget() {               // after the last save: remove the stored copy from this tab
    try { window.sessionStorage.removeItem(STORE_KEY); }
    catch (e) { throw new Error('pageWriteCheck.forget: could not remove the stored copy (' + e.name + ')'); }
    if (window.sessionStorage.getItem(STORE_KEY) !== null) throw new Error('pageWriteCheck.forget: the stored copy is still there');
    return 'pageWriteCheck: the stored copy is removed from this tab';
  }

  window.pageWriteCheck = { fields: fields, snapshot: snapshot, set: set, verify: verify,
                            reloadLine: reloadLine, forget: forget };
  return reloadLine();
})();
