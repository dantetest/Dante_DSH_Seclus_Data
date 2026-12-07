(function(){
  var reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function swap(fake, real){
    return '<span class="swap" data-fake="' + fake + '" data-real="' + real + '">' + fake + '</span>';
  }

  var scenes = {
    contract: {
      id: 'contract',
      label: 'Contract review',
      tab: '01',
      title: 'contract review',
      file: 'Agency agreement',
      prompt: 'Please review this contract, list the 3 risk points on payment, breach and jurisdiction, and suggest revisions.',
      original: [
        ['Client', '<span class="hl">John Smith</span>'],
        ['ID number', '<span class="hl">5101…0012</span>'],
        ['Phone', '<span class="hl">138…0000</span>'],
        ['Law firm', '<span class="hl">Sichuan XX Law Firm</span>'],
        ['Amount', '$128,000.00'],
        ['Payment due', 'before 2026-12-31']
      ],
      renamed: [
        ['Client', '<span class="fake">Party A</span>'],
        ['ID number', '<span class="fake">ID-A</span>'],
        ['Phone', '<span class="fake">PHONE-A</span>'],
        ['Law firm', '<span class="fake">Party B</span>'],
        ['Amount', '$128,000.00'],
        ['Payment due', 'before 2026-12-31']
      ],
      black: [
        ['Client', 48], ['ID number', 108], ['Phone', 84], ['Law firm', 130],
        ['Amount', 86], ['Payment due', 'before 2026-12-31']
      ],
      mapping: [['John Smith','Party A'],['Sichuan XX Law Firm','Party B'],['5101…0012','ID-A'],['138…0000','PHONE-A']],
      success: [
        ['Risk 1 | payment milestone', swap('Party A','John Smith') + ' should pay ' + swap('Party B','Sichuan XX Law Firm') + ' <b>$128,000.00</b> before 2026-12-31; the late-payment penalty is only 0.05% per day, below the usual level for similar contracts — raise it and state the start date.'],
        ['Risk 2 | liability', 'The contract covers only ' + swap('Party A','John Smith') + '\u2019s late payment; it says nothing about ' + swap('Party B','Sichuan XX Law Firm') + '\u2019s liability for failing to deliver the service. Add a reciprocal clause.'],
        ['Risk 3 | jurisdiction', 'Jurisdiction is assigned to the court at the “place of signing”, but the place of signing is not stated; specify ' + swap('Party B','Sichuan XX Law Firm') + '\u2019s location or ' + swap('Party A','John Smith') + '\u2019s location.']
      ],
      fail: [
        'Payment party is blacked out: cannot confirm who Party A is',
        'Amount is blacked out: cannot calculate or compare amounts',
        'Counterparty is blacked out: cannot judge the liability relationship'
      ],
      failTip: 'Only generic advice is possible: please supply the contract parties, amounts and payment milestones.',
      note: 'Rename copy: AI can review the clauses; black-bar copy: AI only sees black blocks and cannot judge parties or amounts.'
    },
    medical: {
      id: 'medical',
      label: 'Medical summary',
      tab: '02',
      title: 'medical summary',
      file: 'Outpatient record',
      prompt: 'Extract the chief complaint, diagnosis and medication, write a 200-word summary, and flag medication conflicts.',
      original: [
        ['Patient', '<span class="hl">Mary Chen</span>'],
        ['Record no.', '<span class="hl">BL-2026-0317</span>'],
        ['Chief complaint', 'Recurrent dizziness for 2 weeks'],
        ['Diagnosis', 'Hypertension stage 2 (moderate risk)'],
        ['Medication', 'Amlodipine 5 mg once daily'],
        ['Follow-up', '2026-12-01']
      ],
      renamed: [
        ['Patient', '<span class="fake">Patient A</span>'],
        ['Record no.', '<span class="fake">Record A</span>'],
        ['Chief complaint', 'Recurrent dizziness for 2 weeks'],
        ['Diagnosis', 'Hypertension stage 2 (moderate risk)'],
        ['Medication', 'Amlodipine 5 mg once daily'],
        ['Follow-up', '2026-12-01']
      ],
      black: [
        ['Patient', 42], ['Record no.', 104], ['Chief complaint', 'Recurrent dizziness for 2 weeks'], ['Diagnosis', 'Hypertension stage 2 (moderate risk)'],
        ['Medication', 'Amlodipine 5 mg'], ['Follow-up', '2026-12-01']
      ],
      mapping: [['Mary Chen','Patient A'],['BL-2026-0317','Record A'],['Follow-up date','Date A']],
      success: [
        ['Summary', swap('Patient A','Mary Chen') + ', record no. ' + swap('Record A','BL-2026-0317') + ', chief complaint of recurrent dizziness for 2 weeks, diagnosis of hypertension stage 2 (moderate risk). Currently on amlodipine 5 mg once daily; blood-pressure control needs home monitoring.'],
        ['Medication note', 'Amlodipine commonly causes ankle oedema and facial flushing; if marked low blood pressure or syncope appears, consider a follow-up adjustment.'],
        ['Next steps', 'Add a 7-day home blood-pressure log and assess combination therapy at follow-up; keep a low-salt diet.']
      ],
      fail: [
        'Patient name is blacked out: cannot confirm whose summary this is',
        'Record number is blacked out: cannot link follow-up records',
        'Chief complaint and diagnosis remain visible, but a patient-level summary cannot be produced',
        'Only generic hypertension advice is possible; a fillable record summary cannot be generated'
      ],
      note: 'Rename copy: AI can produce a patient-level summary; black-bar copy: the patient identity cannot be linked.'
    },
    finance: {
      id: 'finance',
      label: 'Finance reconciliation',
      tab: '03',
      title: 'finance reconciliation',
      file: 'Bank statement',
      prompt: 'Find the 3 unmatched transactions and explain the amount, date and possible cause.',
      original: [
        ['Company', '<span class="hl">Chengdu XX Trading Co., Ltd.</span>'],
        ['Account', '<span class="hl">6222…8888</span>'],
        ['Bank', '<span class="hl">XX Bank Chengdu Branch</span>'],
        ['Entry 1', '2026-11-03 · $12,800 · goods payment'],
        ['Entry 2', '2026-11-05 · $8,600 · refund'],
        ['Entry 3', '2026-11-06 · $45,000 · transfer']
      ],
      renamed: [
        ['Company', '<span class="fake">Company A</span>'],
        ['Account', '<span class="fake">Account A</span>'],
        ['Bank', '<span class="fake">Bank A</span>'],
        ['Entry 1', '2026-11-03 · $12,800 · goods payment'],
        ['Entry 2', '2026-11-05 · $8,600 · refund'],
        ['Entry 3', '2026-11-06 · $45,000 · transfer']
      ],
      black: [
        ['Company', 120], ['Account', 96], ['Bank', 88], ['Entry 1', '2026-11-03 · $12,800'],
        ['Entry 2', '2026-11-05 · $8,600'], ['Entry 3', '2026-11-06 · $45,000']
      ],
      mapping: [['Chengdu XX Trading Co., Ltd.','Company A'],['6222…8888','Account A'],['XX Bank Chengdu Branch','Bank A']],
      success: [
        ['Difference 1 | 11-03', swap('Company A','Chengdu XX Trading Co., Ltd.') + ' received $12,800 with the note “goods payment”, but the order system has no matching receivable; check the offline contract.'],
        ['Difference 2 | 11-05', swap('Company A','Chengdu XX Trading Co., Ltd.') + ' paid out $8,600 with the note “refund”, but the refund number is empty; record the original refund document.'],
        ['Difference 3 | 11-06', '$45,000 was transferred to an account with the same name as ' + swap('Company A','Chengdu XX Trading Co., Ltd.') + ', note “transfer”; confirm whether this is an internal transfer to avoid double booking.']
      ],
      fail: [
        'Company name is blacked out: cannot confirm which company the transactions belong to',
        'Account is blacked out: cannot match the bank account',
        'Bank is blacked out: cannot tell cross-bank from same-bank',
        'Only generic classification by amount is possible; reconciliation cannot be completed'
      ],
      note: 'Rename copy: AI can reconcile; black-bar copy: AI cannot confirm the company or account.'
    }
  };

  var current = 'contract';
  var restoreOn = false;
  var scanTimer = null;

  function $(id){ return document.getElementById(id); }

  function docHtml(scene, kind){
    var rows = kind === 'original' ? scene.original : kind === 'renamed' ? scene.renamed : scene.black;
    var tag = kind === 'original' ? '<span class="tag">ORIGINAL</span><span>Local only</span><span class="spacer"></span><span>Real values</span>'
      : kind === 'renamed' ? '<span class="tag gold">RENAME COPY</span><span>For AI</span><span class="spacer"></span><span class="tag red">RESTORABLE</span>'
      : '<span class="tag red">BLACK-BAR COPY</span><span>For people</span><span class="spacer"></span><span class="tag red">IRREVERSIBLE</span>';
    var title = kind === 'original' ? 'Original file' : kind === 'renamed' ? 'AI view' : 'Releasable copy';
    var paperRows = rows.map(function(r){
      var v = (typeof r[1] === 'number') ? '<span class="black" style="width:' + r[1] + 'px"></span>' : r[1];
      return '<div class="row"><span class="k">' + r[0] + '</span><span class="v">' + v + '</span></div>';
    }).join('');
    var note = kind === 'original' ? 'AI never sees this page.' : kind === 'renamed' ? 'Amounts, dates and clause structure are kept; AI only reads Party A / Party B, and real names stay local.' : 'Really deleted and irreversible; for people to read or send out.';
    var stamp = kind === 'renamed' ? '<div class="stamp-sm">RESTORABLE</div>' : kind === 'black' ? '<div class="stamp-sm">REDACTED</div>' : '';
    return '<section class="doc ' + (kind === 'black' ? 'blackdoc' : kind) + '"><div class="ph">' + tag + '</div><div class="paper"><h3>' + scene.file + '</h3>' + paperRows + stamp + '<div class="note">' + note + '</div></div></section>';
  }

  function renderMapping(scene){
    $('mappingPairs').innerHTML = scene.mapping.map(function(p){
      return '<div class="pair" data-fake="' + p[1] + '"><span>' + p[0] + '</span><span class="arr">→</span><span>' + p[1] + '</span></div>';
    }).join('');
  }

  function userMsg(text){
    return '<div class="msg user"><div class="bubble">' + text + '</div></div>';
  }

  function renderSuccess(scene){
    var risks = '<div class="risk">' + scene.success.map(function(r){
      return '<div class="n">' + r[0] + '</div><div class="t">' + r[1] + '</div>';
    }).join('') + '</div>';
    var restore = 'Restorable locally (after the AI result comes back): ' + scene.mapping.map(function(p){ return p[1] + ' → ' + p[0]; }).join('; ');
    var tools = '<span class="tool ok">Read rename copy</span><span class="tool ok">Identified ' + scene.mapping.length + ' parties</span><span class="tool ok">Completed ' + scene.success.length + ' analyses</span>';
    $('successThread').innerHTML = userMsg(scene.prompt) +
      '<div class="msg assistant"><div class="agent-avatar">S</div><div class="msg-main">' +
      '<div class="agent-line">Sanitized Data Agent <span>Read-only demo · rename copy</span></div>' +
      '<div class="toolrow">' + tools + '</div>' +
      '<div class="bubble"><p class="agent-result">Finished the ' + scene.title + '.</p>' + risks + '<div class="restore-line">' + restore + '</div></div>' +
      '<div class="msg-meta">AI only reads Party A / Party B throughout · preset demo · no online model is called</div>' +
      '</div></div>';
  }

  function renderFail(scene){
    var tools = '<span class="tool bad">Read black-bar copy</span><span class="tool bad">Subjects not visible</span><span class="tool bad">Amounts not visible</span>';
    var list = '<ul>' + scene.fail.map(function(x){ return '<li>' + x + '</li>'; }).join('') + '</ul>';
    $('failThread').innerHTML = userMsg(scene.prompt) +
      '<div class="msg assistant"><div class="agent-avatar bad">S</div><div class="msg-main">' +
      '<div class="agent-line">Sanitized Data Agent <span class="bad">Read-only demo · read failed</span></div>' +
      '<div class="toolrow">' + tools + '</div>' +
      '<div class="bubble"><p class="agent-result bad">Could not complete the same task.</p><p>I read this black-bar copy first, but the key fields have been deleted, so I cannot complete the same task.</p>' + list + '<div class="restore-line">' + scene.failTip + '</div></div>' +
      '<div class="msg-meta">Irreversible · the black-bar copy is a destructive rewrite</div>' +
      '</div></div>';
  }

  function updateRestore(){
    var btn = $('restoreBtn');
    btn.setAttribute('aria-checked', restoreOn ? 'true' : 'false');
    btn.querySelector('.label').textContent = restoreOn ? 'Names restored locally' : 'Restore real names locally';
    Array.prototype.forEach.call(document.querySelectorAll('#successThread .swap'), function(el){
      el.textContent = restoreOn ? el.getAttribute('data-real') : el.getAttribute('data-fake');
      el.classList.toggle('restored', restoreOn);
    });
    Array.prototype.forEach.call(document.querySelectorAll('#mappingPairs .pair'), function(el){
      el.classList.toggle('on', restoreOn);
    });
  }

  function renderScene(id, animate){
    current = id;
    var scene = scenes[id];
    Array.prototype.forEach.call(document.querySelectorAll('.tab'), function(b){ var on = b.getAttribute('data-scene') === id; b.classList.toggle('on', on); b.setAttribute('aria-selected', on ? 'true' : 'false'); });
    $('rootDoc').innerHTML = docHtml(scene,'original');
    $('renamedDoc').innerHTML = docHtml(scene,'renamed');
    $('blackDoc').innerHTML = docHtml(scene,'black');
    renderSuccess(scene);
    renderFail(scene);
    renderMapping(scene);
    restoreOn = false;
    updateRestore();
    var cards = document.querySelectorAll('.doc, .chat-card');
    Array.prototype.forEach.call(cards, function(c){ c.classList.remove('in'); void c.offsetWidth; c.classList.add('in'); });
    if (!animate) return;
    runScan();
  }

  function runScan(){
    if (reduced) return;
    var overlay = $('scan');
    var pct = $('scanPct');
    if (!overlay || !pct) return;
    if (scanTimer) { clearInterval(scanTimer); scanTimer = null; }
    overlay.classList.add('on');
    var v = 0;
    pct.textContent = 'SCANNING 00%';
    scanTimer = setInterval(function(){
      v += 7 + Math.floor(Math.random()*8);
      if (v > 100) v = 100;
      pct.textContent = 'SCANNING ' + (v < 10 ? '0' : '') + v + '%';
      if (v >= 100) {
        clearInterval(scanTimer); scanTimer = null;
        setTimeout(function(){ overlay.classList.remove('on'); }, 380);
      }
    }, 75);
  }

  document.addEventListener('DOMContentLoaded', function(){
    Array.prototype.forEach.call(document.querySelectorAll('.tab'), function(b){
      b.addEventListener('click', function(){ renderScene(b.getAttribute('data-scene'), true); });
    });
    $('restoreBtn').addEventListener('click', function(){
      restoreOn = !restoreOn; updateRestore();
    });
    $('replayBtn').addEventListener('click', function(){ runScan(); });
    $('watchWorkspace').addEventListener('click', function(){ window.location.href = '/en/demo/workspace'; });
    renderScene('contract', true);
  });
})();
