(function () {
  'use strict';

  var WELCOME = "Welcome to D4D AI Shopping Assistant! 🛍️ Looking for the best deals? Tell me what you need, and I'll search offers from stores across Doha.";
  var CHIPS = [
    'Find rice offers below 20 QAR', 'Cheapest chicken this week', 'Show me iPhone 16 deals',
    'What offers does LuLu have?', 'Which offers end today?', 'أرخص دجاج في الدوحة'
  ];
  var ARABIC = /[؀-ۿ]/;
  var params = new URLSearchParams(location.search);
  if (params.get('embed') === '1') document.body.classList.add('embed');

  var messagesEl = document.getElementById('messages');
  var chipsEl = document.getElementById('chips');
  var form = document.getElementById('form');
  var input = document.getElementById('input');
  var sendBtn = document.getElementById('send');
  var history = [];
  var busy = false;

  // ---------- helpers ----------
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function isArabic(s) { return ARABIC.test(s || ''); }
  function money(n) { return 'QAR ' + Number(n).toFixed(2); }
  function scrollDown() { messagesEl.scrollTop = messagesEl.scrollHeight; }

  // Text with line breaks and **bold**; never raw HTML.
  function renderRichText(container, text) {
    String(text || '').split('\n').forEach(function (line, i) {
      if (i) container.appendChild(document.createElement('br'));
      line.split(/(\*\*[^*]+\*\*)/).forEach(function (part) {
        if (/^\*\*[^*]+\*\*$/.test(part)) container.appendChild(el('strong', null, part.slice(2, -2)));
        else if (part) container.appendChild(document.createTextNode(part));
      });
    });
  }

  function addMessage(role) {
    var m = el('div', 'msg ' + (role === 'user' ? 'user' : 'bot'));
    messagesEl.appendChild(m);
    return m;
  }
  function addBubble(msg, text) {
    var b = el('div', 'bubble');
    if (isArabic(text)) b.dir = 'rtl';
    renderRichText(b, text);
    msg.appendChild(b);
    return b;
  }

  function linkBtn(href, label) {
    if (!/^https?:\/\//i.test(href || '')) return document.createDocumentFragment();
    var a = el('a', 'btn', label);
    a.href = href;
    a.target = '_blank';
    a.rel = 'noopener';
    return a;
  }

  function imageBox(src, alt) {
    var box = el('div', 'img');
    function fallback() { box.textContent = '🛍️'; }
    if (!src) { fallback(); return box; }
    var img = document.createElement('img');
    img.loading = 'lazy';
    img.alt = alt || '';
    img.addEventListener('error', function () { img.remove(); fallback(); });
    img.src = src;
    box.appendChild(img);
    return box;
  }

  // ---------- cards ----------
  function productCard(c, rtl) {
    var name = (c.display_name || '').trim() || String(c.description || '').trim().slice(0, 60);
    var card = el('div', 'card');
    card.appendChild(imageBox(c.image, name));
    var body = el('div', 'card-body');
    body.appendChild(el('div', 'card-title', name));
    if (c.price != null && isFinite(c.price)) {
      var pl = el('div', 'price-line');
      pl.appendChild(el('span', 'price', money(c.price)));
      if (c.was_price) pl.appendChild(el('span', 'was', money(c.was_price)));
      if (c.discount_pct) pl.appendChild(el('span', 'badge', '-' + Math.round(c.discount_pct) + '%'));
      body.appendChild(pl);
    }
    body.appendChild(el('div', 'store', c.store || ''));
    var br = c.branches || [];
    if (br.length) {
      var t = br.slice(0, 2).join(', ');
      if (br.length > 2) t += ' +' + (br.length - 2) + ' more';
      body.appendChild(el('div', 'meta', t));
    }
    if (c.validity) body.appendChild(el('div', 'meta', rtl ? 'صالح حتى ' + String(c.validity).replace(/^till\s+/i, '') : 'Valid ' + (/^till/i.test(c.validity) ? c.validity.charAt(0).toLowerCase() + c.validity.slice(1) : 'till ' + c.validity)));
    body.appendChild(linkBtn(c.url, rtl ? 'عرض في النشرة' : 'View on flyer'));
    card.appendChild(body);
    return card;
  }

  function flyerCard(f, rtl) {
    var card = el('div', 'card');
    card.appendChild(imageBox(f.thumb, f.title));
    var body = el('div', 'card-body');
    body.appendChild(el('div', 'store', f.store || ''));
    body.appendChild(el('div', 'card-title', f.title || ''));
    if (f.ends_at) {
      var s = /(Z|[+-]\d\d:?\d\d)$/.test(f.ends_at) ? f.ends_at : f.ends_at + 'Z';
      var d = new Date(s);
      if (!isNaN(d)) body.appendChild(el('div', 'meta', (rtl ? 'ينتهي ' : 'Ends ') + d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })));
    }
    if (f.pages) {
      var pg = el('div', 'meta');
      if (rtl) {
        var num = el('bdi', null, String(f.pages));
        pg.appendChild(num);
        pg.appendChild(document.createTextNode(' صفحة'));
      } else pg.textContent = f.pages + ' pages';
      body.appendChild(pg);
    }
    body.appendChild(linkBtn(f.url, rtl ? 'افتح النشرة' : 'Open flyer'));
    card.appendChild(body);
    return card;
  }

  function cardRow(items, build, rtl, label) {
    var frag = document.createDocumentFragment();
    frag.appendChild(el('div', 'section-label', label));
    var row = el('div', 'row' + (rtl ? ' rtl-cards' : ''));
    items.forEach(function (i) { row.appendChild(build(i, rtl)); });
    frag.appendChild(row);
    return frag;
  }

  function totalsTable(totals, rtl) {
    var wrap = el('div', 'totals-wrap');
    var t = el('table', 'totals');
    var hr = document.createElement('tr');
    (rtl ? ['المتجر', 'المنتجات', 'المجموع (QAR)'] : ['Store', 'Items found', 'Total (QAR)']).forEach(function (h) { hr.appendChild(el('th', null, h)); });
    var thead = document.createElement('thead'); thead.appendChild(hr); t.appendChild(thead);
    var tb = document.createElement('tbody');
    totals.forEach(function (r, i) {
      var tr = document.createElement('tr');
      if (i === 0) tr.className = 'best';
      tr.appendChild(el('td', null, r.store));
      tr.appendChild(el('td', 'num', String(r.found)));
      tr.appendChild(el('td', 'num', Number(r.total).toFixed(2)));
      tb.appendChild(tr);
    });
    t.appendChild(tb); wrap.appendChild(t);
    return wrap;
  }

  // ---------- chat ----------
  function renderAnswer(msg, ev, rtl) {
    addBubble(msg, ev.text);
    if (ev.totals && ev.totals.length) msg.appendChild(totalsTable(ev.totals, rtl));
    if (ev.cards && ev.cards.length) msg.appendChild(cardRow(ev.cards, productCard, rtl, rtl ? 'العروض' : 'Offers'));
    if (ev.flyer_cards && ev.flyer_cards.length) msg.appendChild(cardRow(ev.flyer_cards, flyerCard, rtl, rtl ? 'النشرات' : 'Flyers'));
  }

  function setBusy(b) {
    busy = b;
    input.disabled = b;
    sendBtn.disabled = b;
    if (!b) input.focus();
  }

  function handleEvent(ev, state) {
    if (ev.type === 'searching') {
      if (!state.ind) {
        state.ind = el('div', 'searching');
        var dots = el('span', 'dots'); dots.appendChild(el('i')); dots.appendChild(el('i')); dots.appendChild(el('i'));
        state.ind.appendChild(dots);
        state.label = el('span');
        state.ind.appendChild(state.label);
        state.msg.appendChild(state.ind);
      }
      state.label.textContent = ev.query ? 'Searching D4D for "' + ev.query + '"…' : 'Searching D4D…';
    } else if (ev.type === 'answer' || ev.type === 'limit' || ev.type === 'error') {
      state.done = true;
      if (state.ind) state.ind.remove();
      if (ev.type === 'answer') {
        try { renderAnswer(state.msg, ev, state.rtl); }
        catch (e) { if (!state.msg.querySelector('.bubble')) addBubble(state.msg, ev.text || 'Sorry, something went wrong. Please try again.'); }
        history.push({ role: 'assistant', content: ev.text });
      } else {
        addBubble(state.msg, ev.text);
        if (ev.type === 'limit') history.push({ role: 'assistant', content: ev.text });
        else history.pop(); // failed turn: drop the unanswered user message so the next send stays valid
      }
    }
    scrollDown();
  }

  async function send(text) {
    text = text.trim();
    if (!text || busy) return;
    setBusy(true);
    chipsEl.style.display = 'none';
    history.push({ role: 'user', content: text });
    addBubble(addMessage('user'), text);
    var state = { msg: addMessage('bot'), rtl: isArabic(text), ind: null, done: false };
    // show the indicator immediately, before the first event
    handleEvent({ type: 'searching' }, state);
    try {
      if (params.get('mock') === '1') {
        await mockStream(function (ev) { handleEvent(ev, state); });
      } else {
        var res = await fetch('/api/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ messages: history })
        });
        if (!res.ok || !res.body) throw new Error('HTTP ' + res.status);
        var reader = res.body.getReader();
        var dec = new TextDecoder();
        var buf = '';
        for (;;) {
          var r = await reader.read();
          if (r.done) break;
          buf += dec.decode(r.value, { stream: true }).replace(/\r\n/g, '\n');
          var idx;
          while ((idx = buf.indexOf('\n\n')) >= 0) {
            var chunk = buf.slice(0, idx); buf = buf.slice(idx + 2);
            chunk.split('\n').forEach(function (line) {
              if (line.indexOf('data:') !== 0) return;
              var ev = null;
              try { ev = JSON.parse(line.slice(5).trim()); } catch (e) { /* skip malformed */ }
              if (ev) handleEvent(ev, state);
            });
          }
        }
      }
      if (!state.done) throw new Error('stream ended');
    } catch (e) {
      if (!state.done) handleEvent({ type: 'error', text: 'Sorry, something went wrong. Please try again.' }, state);
    }
    setBusy(false);
  }

  // ---------- dev-only mock (?mock=1): replays canned events, no backend ----------
  async function mockStream(emit) {
    var wait = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };
    var cdn = 'https://cdn.d4donline.com/';
    await wait(500);
    var ar = params.get('lang') === 'ar';
    emit({ type: 'searching', query: ar ? 'دجاج' : 'rice' });
    await wait(900);
    emit({
      type: 'answer',
      text: ar ? 'وجدت لك **عروض مميزة** في الدوحة:\nريتيل مارت لديها أرخص سلة اليوم.'
        : 'I found some **great rice deals** in Doha:\nRetail Mart has the cheapest basket today.',
      cards: [
        { id: '101592926', display_name: 'Royal Crown Jasmine Rice 5kg', description: '', store: 'Retail Mart', price: 18.75, was_price: 24.5, discount_pct: 23.5,
          validity: 'Till 24th November', valid_to: '2026-11-24 20:59:00', branches: ['Retail Mart-Wakra Old Br.', 'Retail Mart-Wakra New Br.', 'Retail Mart-Mesaieed'],
          image: cdn + 'u/a/26/11/19/6285b212a161dfa33324aa7e35cfda3f.jpg', url: 'https://d4donline.com/en/qatar/doha/offers', category_id: '38' },
        { id: '101592927', display_name: '', description: 'Basmati rice premium quality long grain 5kg pack special offer', store: 'LuLu Hypermarket', price: 22, was_price: null, discount_pct: null,
          validity: 'Till 27th November', valid_to: '2026-11-27 20:59:00', branches: ['LuLu-Al Gharafa'],
          image: 'https://invalid.example/missing.jpg', url: 'https://d4donline.com/en/qatar/doha/offers', category_id: '38' }
      ],
      flyer_cards: [
        { id: '10291040', store: 'Retail Mart', title: 'Weekend Super Savers', ends_at: '2026-11-24T20:59:00Z', pages: 12,
          thumb: cdn + 'u/a/26/11/19/t/257d1e728643dd7643c3ee93217f5ac6.jpg', url: 'https://d4donline.com/en/qatar/doha/offers' }
      ],
      totals: [
        { store: 'Retail Mart', total: 18.75, found: 2, ids: ['101592926'] },
        { store: 'LuLu Hypermarket', total: 22, found: 2, ids: ['101592927'] }
      ]
    });
  }

  // ---------- init ----------
  function init() {
    addBubble(addMessage('bot'), WELCOME);
    CHIPS.forEach(function (c) {
      var b = el('button', 'chip', c);
      b.type = 'button';
      if (isArabic(c)) b.dir = 'rtl';
      b.addEventListener('click', function () { send(c); });
      chipsEl.appendChild(b);
    });
    if (params.get('mock') === '1') {
      var first = params.get('lang') === 'ar' ? CHIPS[CHIPS.length - 1] : CHIPS[0];
      setTimeout(function () { send(first); }, 300);
    }
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var v = input.value;
      input.value = ''; input.style.height = 'auto'; input.dir = 'ltr';
      send(v);
    });
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
    });
    input.addEventListener('input', function () {
      input.style.height = 'auto';
      input.style.height = Math.min(input.scrollHeight, 120) + 'px';
      input.dir = isArabic(input.value) ? 'rtl' : 'ltr';
    });
  }
  init();
})();
