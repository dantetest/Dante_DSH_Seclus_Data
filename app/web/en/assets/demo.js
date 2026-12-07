/* Read-only demo interactions (design prototype, not production code)
   Principles: no upload, no network, no storage, no export; all samples are preset fictional data. */
(function () {
  'use strict';

  var SAMPLES = {
    contract: {
      fileName: 'Agency_Agreement_demo.pdf',
      meta: '12 pages · 1.8 MB · demo file',
      docTitle: 'Agency agreement',
      count: '8 types / 14 places',
      paras: [
        'Party A authorises Party B to represent the case at first instance, and Party B assigns a lawyer to handle it.',
        'The disputed amount, payment method and service address for this contract follow what is listed on this page.'
      ],
      rows: [
        { label: 'Client (Party A)', value: 'John Smith', pseudo: 'Party A', width: 36, sensitive: true },
        { label: 'ID number', value: '5101 01XX XXXX XXXX 00', pseudo: '5101 01XX XXXX XXXX 01', width: 160, sensitive: true },
        { label: 'Address', value: 'XX Road, XX District, Chengdu, Sichuan', pseudo: 'Some Road, Some District', width: 180, sensitive: true },
        { label: 'Phone', value: '138 0000 0000', pseudo: '138 **** 0000', width: 104, sensitive: true },
        { label: 'Law firm (Party B)', value: 'XX Law Firm', pseudo: 'XX Law Firm', width: 0, sensitive: false },
        { label: 'Bank', value: 'XX Bank, Chengdu XX Branch', pseudo: 'XX Bank, Some Branch', width: 132, sensitive: true },
        { label: 'Bank account', value: '6222 02XX XXXX 8888', pseudo: '6222 **** **** 8888', width: 150, sensitive: true },
        { label: 'Disputed amount', value: '$128,000.00', pseudo: '$***,***.00', width: 84, sensitive: true },
        { label: 'Case no.', value: '(2026) Chuan 01XX Min Chu XXXX', pseudo: '(2026) Chuan 01XX Min Chu XXXX', width: 0, sensitive: false }
      ],
      entities: [['Name', 2], ['ID', 1], ['Address', 1], ['Phone', 1], ['Bank account', 1], ['Amount', 1], ['Organisation', 1], ['Case no.', 1]]
    },
    medical: {
      fileName: 'Inpatient_Record_demo.pdf',
      meta: '8 pages · 1.2 MB · demo file',
      docTitle: 'Admission record (demo)',
      count: '7 types / 11 places',
      paras: [
        'The patient was admitted for “recurrent chest tightness for 3 days”, and further examinations were completed after admission.',
        'This page only demonstrates document formatting and redaction positions; it is not medical advice.'
      ],
      rows: [
        { label: 'Patient name', value: 'Mary Chen', pseudo: 'Patient A', width: 34, sensitive: true },
        { label: 'ID number', value: '5101 02XX XXXX XXXX 00', pseudo: '5101 02XX XXXX XXXX 01', width: 160, sensitive: true },
        { label: 'Record no.', value: 'MR-2026-XXXX', pseudo: 'MR-****-XXXX', width: 116, sensitive: true },
        { label: 'Admission no.', value: 'ZY-2026-XXXX', pseudo: 'ZY-****-XXXX', width: 116, sensitive: true },
        { label: 'Phone', value: '139 0000 0000', pseudo: '139 **** 0000', width: 104, sensitive: true },
        { label: 'Home address', value: 'XX Street, XX District, XX City, Sichuan', pseudo: 'Some Street, Some District', width: 174, sensitive: true },
        { label: 'Department', value: 'Cardiology (demo)', pseudo: 'Cardiology (demo)', width: 0, sensitive: false },
        { label: 'Admission date', value: '2026-XX-XX', pseudo: '2026-XX-XX', width: 0, sensitive: false }
      ],
      entities: [['Name', 1], ['ID', 1], ['Record no.', 1], ['Admission no.', 1], ['Phone', 1], ['Address', 1], ['Date', 1]]
    },
    bank: {
      fileName: 'Bank_Statement_demo.xlsx',
      meta: '1 sheet · 46 rows · demo file',
      docTitle: 'Bank statement (demo)',
      count: '6 types / 9 places',
      paras: [
        'Account transactions including account holder, account number, bank, counterparty and amount.',
        'This page only demonstrates redaction positions for spreadsheet files; in the real product amounts and formulas are written back as numbers.'
      ],
      rows: [
        { label: 'Account holder', value: 'Alex Wang', pseudo: 'Customer A', width: 34, sensitive: true },
        { label: 'Bank account', value: '6222 03XX XXXX 6666', pseudo: '6222 **** **** 6666', width: 150, sensitive: true },
        { label: 'Bank', value: 'XX Bank, XX Branch', pseudo: 'XX Bank, Some Branch', width: 122, sensitive: true },
        { label: 'Transaction date', value: '2026-XX-XX', pseudo: '2026-XX-XX', width: 0, sensitive: false },
        { label: 'Counterparty', value: 'XX Construction Co., Ltd.', pseudo: 'Company A', width: 120, sensitive: true },
        { label: 'Description', value: 'Construction payment (demo)', pseudo: 'Construction payment (demo)', width: 0, sensitive: false },
        { label: 'Transaction amount', value: '$86,500.00', pseudo: '$**,***.00', width: 82, sensitive: true },
        { label: 'Balance', value: '$1,024,300.00', pseudo: '$*,***,***.00', width: 94, sensitive: true }
      ],
      entities: [['Name', 1], ['Bank account', 1], ['Bank', 1], ['Counterparty', 1], ['Amount', 2], ['Date', 1]]
    }
  };

  var state = { sample: 'contract', mode: 'ai' };

  var $ = function (id) { return document.getElementById(id); };
  var shell = $('demoShell');
  var fileName = $('fileName');
  var fileMeta = $('fileMeta');
  var originalBody = $('originalBody');
  var outputBody = $('outputBody');
  var outputLabel = $('outputLabel');
  var outputTag = $('outputTag');
  var outputStamp = $('outputStamp');
  var entityList = $('entityList');
  var entityCount = $('entityCount');
  var toggleEntities = $('toggleEntities');
  var exportBtn = $('exportBtn');
  var readModeBtn = $('readModeBtn');
  var modal = $('exportModal');
  var modalTitle = $('modalTitle');
  var modalBody = modal.querySelector('.modal-card p');
  var lastFocus = null;

  function esc(value) {
    return String(value).replace(/[&<>"']/g, function (ch) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch];
    });
  }

  function docHtml(sample, kind) {
    var html = '<div class="doc-title">' + esc(sample.docTitle) + '</div>';
    html += '<div class="doc-sub">Demo file · all information is fictional</div>';
    sample.rows.forEach(function (row) {
      var value;
      if (!row.sensitive) {
        value = esc(row.value);
      } else if (kind === 'original') {
        value = '<span class="mark">' + esc(row.value) + '</span>';
      } else if (state.mode === 'ai') {
        value = '<span class="pseudo">' + esc(row.pseudo) + '</span>';
      } else {
        value = '<span class="blackbar" style="width:' + row.width + 'px" aria-label="redacted"></span>';
      }
      html += '<div class="doc-row"><span class="lab">' + esc(row.label) + '</span><span class="val">' + value + '</span></div>';
    });
    html += '<div class="doc-para">' + sample.paras.map(esc).join(' ') + '</div>';
    return html;
  }

  function render() {
    var sample = SAMPLES[state.sample];
    fileName.textContent = sample.fileName;
    fileMeta.textContent = sample.meta;
    originalBody.innerHTML = docHtml(sample, 'original');
    outputBody.innerHTML = docHtml(sample, 'output');
    entityCount.textContent = sample.count;
    entityList.innerHTML = sample.entities.map(function (item) {
      return '<span class="entity-chip">' + esc(item[0]) + ' <b>×' + item[1] + '</b></span>';
    }).join('');

    var isAi = state.mode === 'ai';
    outputLabel.textContent = isAi ? 'Rename copy · for AI' : 'Black-bar copy · for people';
    outputTag.textContent = isAi ? 'Rename copy · for AI' : 'Black-bar copy · for people';
    outputStamp.textContent = isAi ? 'RESTORABLE' : 'IRREVERSIBLE';
    shell.setAttribute('data-mode', state.mode);

    document.querySelectorAll('[data-sample]').forEach(function (btn) {
      var on = btn.getAttribute('data-sample') === state.sample;
      btn.classList.toggle('on', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    document.querySelectorAll('[data-mode]').forEach(function (btn) {
      var on = btn.getAttribute('data-mode') === state.mode;
      btn.classList.toggle('on', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  function openModal(kind) {
    lastFocus = document.activeElement;
    if (kind === 'export') {
      modalTitle.textContent = 'This demo cannot deliver files';
      modalBody.textContent = 'This is a read-only demo: no file is generated, downloaded or saved. The real product exports on your own computer and uploads nothing.';
    } else {
      modalTitle.textContent = 'This is a read-only demo';
      modalBody.textContent = 'The samples are preset fictional files; this page has no upload, no real processing and no export. For real work, download the desktop app and process your files on your machine.';
    }
    modal.hidden = false;
    document.body.style.overflow = 'hidden';
    var closeBtn = modal.querySelector('.modal-close');
    if (closeBtn) closeBtn.focus();
  }

  function closeModal() {
    modal.hidden = true;
    document.body.style.overflow = '';
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }

  document.querySelectorAll('[data-sample]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      state.sample = btn.getAttribute('data-sample');
      render();
    });
  });

  document.querySelectorAll('[data-mode]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      state.mode = btn.getAttribute('data-mode');
      render();
    });
  });

  toggleEntities.addEventListener('click', function () {
    var collapsed = entityList.classList.toggle('collapsed');
    toggleEntities.textContent = collapsed ? 'Expand' : 'Collapse';
    toggleEntities.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
  });

  exportBtn.addEventListener('click', function () { openModal('export'); });
  readModeBtn.addEventListener('click', function () { openModal('read'); });

  modal.querySelectorAll('[data-close]').forEach(function (el) {
    el.addEventListener('click', closeModal);
  });

  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && !modal.hidden) closeModal();
  });

  render();
})();


/* ============================================================
   v2 · motion layer (design prototype, not production code)
   No network, no upload, no export, no storage; DOM/CSS only.
   ============================================================ */
(function () {
  'use strict';

  document.documentElement.classList.add('js-v2');

  var shell = document.getElementById('demoShell');
  var demoSection = document.getElementById('demo');
  var scanPct = document.getElementById('scanPct');
  var progress = document.getElementById('scanProgress');
  var replayBtn = document.getElementById('replayBtn');
  var reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var raf = null;
  var timer = null;
  var played = false;

  function setProgress(value) {
    if (progress) progress.style.width = value + '%';
  }

  function setPct(value) {
    if (scanPct) scanPct.textContent = Math.round(value) + '%';
  }

  function markEntities() {
    var chips = document.querySelectorAll('.entity-chip');
    for (var i = 0; i < chips.length; i++) {
      chips[i].style.setProperty('--i', String(i));
    }
  }

  function finishScan() {
    if (!shell) return;
    shell.classList.remove('is-scanning');
    shell.classList.add('is-ready');
    setProgress(100);
    setPct(100);
    markEntities();
  }

  function playScan() {
    if (!shell) return;
    if (reduced) {
      finishScan();
      return;
    }
    if (raf) window.cancelAnimationFrame(raf);
    if (timer) window.clearTimeout(timer);
    shell.classList.remove('is-ready');
    shell.classList.remove('is-scanning');
    void shell.offsetWidth;
    shell.classList.add('is-scanning');
    setProgress(0);
    setPct(0);
    var start = performance.now();
    function tick(now) {
      var p = Math.min(100, ((now - start) / 1500) * 100);
      setProgress(p);
      setPct(p);
      if (p < 100) raf = window.requestAnimationFrame(tick);
    }
    raf = window.requestAnimationFrame(tick);
    timer = window.setTimeout(finishScan, 1620);
  }

  function playWipe() {
    if (!shell) return;
    shell.classList.remove('is-ready');
    void shell.offsetWidth;
    shell.classList.add('is-ready');
    markEntities();
  }

  document.querySelectorAll('[data-sample]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      window.setTimeout(playScan, 20);
    });
  });

  document.querySelectorAll('[data-mode]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      window.setTimeout(playWipe, 20);
    });
  });

  if (replayBtn) replayBtn.addEventListener('click', playScan);

  // Play once when the demo enters the viewport; afterwards use “Replay scan”.
  if (demoSection && 'IntersectionObserver' in window) {
    var demoObs = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting && !played) {
          played = true;
          window.setTimeout(playScan, 260);
        }
      });
    }, { threshold: 0.18 });
    demoObs.observe(demoSection);
  } else {
    window.setTimeout(playScan, 500);
  }

  // Reveal on scroll
  var revealEls = document.querySelectorAll('[data-reveal]');
  if ('IntersectionObserver' in window) {
    var revealObs = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
          revealObs.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12 });
    revealEls.forEach(function (el) { revealObs.observe(el); });
  } else {
    revealEls.forEach(function (el) { el.classList.add('is-visible'); });
  }

  // Pointer spotlight for the demo shell (desktop pointers)
  if (shell && window.matchMedia && window.matchMedia('(pointer: fine)').matches) {
    shell.addEventListener('pointermove', function (event) {
      var rect = shell.getBoundingClientRect();
      var mx = ((event.clientX - rect.left) / rect.width) * 100;
      var my = ((event.clientY - rect.top) / rect.height) * 100;
      shell.style.setProperty('--mx', mx.toFixed(2) + '%');
      shell.style.setProperty('--my', my.toFixed(2) + '%');
    }, { passive: true });
  }

  // Slight tilt on the hero note card
  var heroNote = document.querySelector('.hero-note');
  if (heroNote && window.matchMedia && window.matchMedia('(pointer: fine)').matches && !reduced) {
    heroNote.addEventListener('pointermove', function (event) {
      var rect = heroNote.getBoundingClientRect();
      var px = (event.clientX - rect.left) / rect.width - 0.5;
      var py = (event.clientY - rect.top) / rect.height - 0.5;
      heroNote.style.transform = 'perspective(900px) rotateX(' + (py * -4).toFixed(2) + 'deg) rotateY(' + (px * 5).toFixed(2) + 'deg)';
    }, { passive: true });
    heroNote.addEventListener('pointerleave', function () {
      heroNote.style.transform = '';
    });
  }

  markEntities();
})();
