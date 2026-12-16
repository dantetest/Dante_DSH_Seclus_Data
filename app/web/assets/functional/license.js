/* W3 授权页：只调用同源 /api/license/*，不加载外部资源 */
(() => {
  const $ = (id) => document.getElementById(id);
  const state = { status: null };

  const EN = /^en/i.test(document.documentElement.lang || '');
  const L = (zh, en) => (EN ? en : zh);
  const TEXT = {
    free: L('未授权', 'Unlicensed'),
    trial: L('试用中', 'Trial'),
    paid: L('已授权', 'Licensed'),
    grace: L('宽限期', 'Grace period'),
  };

  const CREEM_SITE = 'https://seclus.blctek.com';
  const CLAIM_KEY = 'seclus_pending_claim';
  let claimTimer = null;
  let claimToken = '';
  let machineTimer = null;
  let machineBusy = false;

  function newClaimToken() {
    const b = new Uint8Array(16);
    if (window.crypto && crypto.getRandomValues) crypto.getRandomValues(b);
    else for (let i = 0; i < b.length; i += 1) b[i] = Math.floor(Math.random() * 256);
    return Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
  }

  function loadPendingClaim() {
    try {
      const raw = localStorage.getItem(CLAIM_KEY);
      const o = raw ? JSON.parse(raw) : null;
      if (!o || !o.token) return null;
      if (o.at && Date.now() - o.at > 24 * 3600 * 1000) { clearPendingClaim(); return null; }
      return o;
    } catch (e) { return null; }
  }

  function savePendingClaim(token) {
    try { localStorage.setItem(CLAIM_KEY, JSON.stringify({ token, at: Date.now() })); } catch (e) {}
  }

  function clearPendingClaim() {
    try { localStorage.removeItem(CLAIM_KEY); } catch (e) {}
  }

  function stopClaimPolling() {
    if (claimTimer) { clearInterval(claimTimer); claimTimer = null; }
  }

  async function checkClaim(token) {
    const res = await fetch(CREEM_SITE + '/api/claim?token=' + encodeURIComponent(token), { cache: 'no-store' });
    if (!res.ok) return null;
    return res.json();
  }

  async function lookupClaimByMachine(machine) {
    const m = String(machine || '').trim();
    if (!m) return null;
    try {
      const res = await fetch(CREEM_SITE + '/api/claim?machine_code=' + encodeURIComponent(m), { cache: 'no-store' });
      if (!res.ok) return null;
      return await res.json();
    } catch (e) { return null; }
  }

  async function importRecoveredLicence(data) {
    if (!data || data.status !== 'paid' || !data.licence) return false;
    stopClaimPolling();
    stopMachineRecovery();
    clearPendingClaim();
    $('statusMsg').textContent = L('支付成功，正在自动导入授权…', 'Payment received — importing the licence…');
    $('statusMsg').className = 'msg ok';
    await importLicense(data.licence);
    await load();
    const st = String((state.status && state.status.state) || '').toLowerCase();
    if (st === 'paid' || st === 'licensed' || st === 'grace') {
      $('statusMsg').textContent = L('支付成功，授权已自动导入并解锁。', 'Payment received. Licence imported and unlocked.');
      $('statusMsg').className = 'msg ok';
    } else {
      $('statusMsg').textContent = L('支付成功，但自动导入未完成；请点「导入授权」重试或联系 contact@blctek.com。', 'Payment received, but the automatic import did not complete. Retry Import or contact contact@blctek.com.');
      $('statusMsg').className = 'msg err';
    }
    return true;
  }

  function stopMachineRecovery() {
    if (machineTimer) { clearInterval(machineTimer); machineTimer = null; }
  }

  async function recoverPendingFromServer() {
    // Fallback when localStorage lost the pending claim (app restart) or the browser
    // purchase page generated its own claim: look up the latest claim by machine code.
    const status = state.status || {};
    const machine = status.machine_display || status.machine_code || '';
    const st = String(status.state || '').toLowerCase();
    if (!machine || st === 'paid' || machineBusy) return;
    machineBusy = true;
    try {
      const data = await lookupClaimByMachine(machine);
      if (!data || data.status === 'unknown') return;
      if (data.status === 'paid' && data.licence) {
        await importRecoveredLicence(data);
        return;
      }
      if (data.status === 'pending' && data.token && !claimTimer) {
        if (!loadPendingClaim()) savePendingClaim(data.token);
        startClaimPolling(data.token);
      }
    } catch (e) { /* ignore */ } finally { machineBusy = false; }
  }

  function startMachineRecovery() {
    stopMachineRecovery();
    recoverPendingFromServer();
    machineTimer = setInterval(recoverPendingFromServer, 5000);
  }

  function startClaimPolling(token) {
    if (!token) return;
    claimToken = token;
    stopClaimPolling();
    let tries = 0;
    let unknown = 0;
    const tick = async () => {
      tries += 1;
      try {
        const data = await checkClaim(token);
        if (data && data.status === 'paid' && data.licence) {
          await importRecoveredLicence(data);
          return;
        }
        if (data && data.status === 'pending') {
          unknown = 0;
          $('statusMsg').textContent = L('等待支付结果… 付款后本机会自动解锁，无需复制识别码。', 'Waiting for payment… this machine unlocks automatically after payment. No code to copy.');
          $('statusMsg').className = 'msg';
        } else if (data && data.status === 'unknown') {
          unknown += 1;
          if (unknown >= 5) {
            // Server does not know this token (e.g. old local claim): forget it and fall
            // back to the machine lookup, which can still find a paid claim.
            stopClaimPolling();
            clearPendingClaim();
            recoverPendingFromServer();
          }
        }
      } catch (err) { /* keep polling */ }
      if (tries > 600) stopClaimPolling();
    };
    tick();
    claimTimer = setInterval(tick, 3000);
  }

  async function api(path, options = {}) {
    const res = await fetch(path, Object.assign({ cache: 'no-store' }, options));
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok) {
      const err = new Error((data && data.error && data.error.message) || L('请求失败', 'Request failed'));
      err.code = data && data.error && data.error.code;
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
  }

  function fmtDate(value) {
    if (!value) return '—';
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) return String(value);
    return d.toLocaleString(EN ? 'en-US' : 'zh-CN', { hour12: false });
  }

  function render(status) {
    state.status = status || {};
    const s = state.status;
    const st = s.state || 'free';
    const testMode = s.paywall_enabled === false
      || (s.quota && s.quota.enforced === false);
    const badge = $('stateBadge');
    badge.textContent = testMode ? L('测试版', 'Test build') : (TEXT[st] || st);
    badge.className = 'badge ' + (testMode ? 'paid' : (['free', 'trial', 'paid', 'grace'].includes(st) ? st : 'free'));
    $('edition').textContent = testMode ? L('测试版 · 全功能', 'Test build · all features') : (s.edition || L('未授权', 'Unlicensed'));
    const lic = s.license || {};
    const perpetual = lic.term === 'perpetual';
    $('stateText').textContent = testMode ? L('收费门禁未开启（内部测试）', 'Paywall disabled (internal test)')
      : st === 'paid' ? (perpetual ? L('买断授权有效', 'Perpetual licence active') : L('离线授权有效', 'Offline licence active'))
      : st === 'trial' ? L('全功能试用', 'Full-feature trial')
      : st === 'grace' ? L('已到期，宽限期内仍可使用', 'Expired — grace period')
      : (s.trial && s.trial.used) ? L('3 天试用已结束', '3-day trial ended') : '未授权';
    $('expiresText').textContent = perpetual
      ? (lic.updates_until ? L(`永久 · 更新至 ${fmtDate(lic.updates_until).slice(0, 10)}`, `Perpetual · updates until ${fmtDate(lic.updates_until).slice(0, 10)}`) : L('永久', 'Perpetual'))
      : (lic.expires_at ? fmtDate(lic.expires_at) : '—');
    $('machineCode').textContent = s.machine_display || s.machine_code || '—';
    const q = s.quota || {};
    if (testMode) {
      $('quotaText').textContent = L('全功能测试，不限制份数/页数', 'Full-feature test — no limit on files or pages');
    } else if (q.unlimited) {
      $('quotaText').textContent = st === 'trial'
        ? L('不限份数/页数（试用期内）', 'Unlimited files and pages (trial)')
        : L('不限份数/页数', 'Unlimited files and pages');
    } else {
      $('quotaText').textContent = L('无免费额度；请开始 3 天全功能试用或购买个人版', 'No free tier. Start the 3-day full trial or buy a Personal licence.');
    }
    const trial = s.trial || {};
    $('trialRow').style.display = (!testMode && st === 'free' && !trial.used) ? 'block' : 'none';
    if (s.clock_suspect) {
      $('statusMsg').textContent = L('系统时间异常：本机授权状态可能受影响，请校正系统时间。', 'System clock looks wrong: the local licence state may be affected. Please correct the system time.');
      $('statusMsg').className = 'msg err';
    }
    if (s.keyring_ok === false) {
      $('statusMsg').textContent = L('软件组件可能损坏，请使用官方安装包重新安装', 'A software component may be damaged. Please reinstall using the official installer.');
      $('statusMsg').className = 'msg err';
      $('trialRow').style.display = 'none';
    }
    const buy = $('buyLink');
    let url = s.purchase_url || '';
    if (!EN && /\/en\/purchase(\?|$)/.test(url)) url = url.replace('/en/purchase', '/purchase');
    if (/^https?:\/\//i.test(url)) {
      const qs = new URLSearchParams({
        sku: 'personal',
        machine_code: s.machine_display || s.machine_code || '',
        from: 'license',
      });
      buy.href = url + (url.includes('?') ? '&' : '?') + qs.toString();
      buy.target = '_blank';
      buy.rel = 'noopener';
      $('buyHint').textContent = L('将在系统浏览器打开 Creem 结账页；付款完成后本机会自动解锁，无需复制识别码。', 'Opens the Creem checkout in your system browser. This machine unlocks automatically after payment — no code to copy.');
    } else {
      buy.href = EN ? '/en/pricing' : '/pricing';
      $('buyHint').textContent = L('购买入口尚未配置；可先查看价格页，或联系交付顾问人工开通。', 'Purchase entry is not configured yet. View pricing or contact support.');
    }
    // 已授权用户不再展示购买/升级入口，避免续费卡片干扰。
    const paid = !testMode && st === 'paid';
    const grid = document.querySelector('.license-grid');
    if (grid) grid.classList.toggle('paid', paid);
    const upgrade = document.querySelector('.license-upgrade');
    if (upgrade) upgrade.style.display = paid ? 'none' : '';
    document.querySelectorAll('.topnav a, .footer a').forEach((a) => {
      if ((a.textContent || '').trim() === '价格') a.style.display = paid ? 'none' : '';
    });
    const statusCard = document.querySelector('.license-status');
    if (statusCard && paid && !statusCard.querySelector('.paid-no-buy-note')) {
      const note = document.createElement('p');
      note.className = 'hint paid-no-buy-note';
      note.style.marginTop = '10px';
      note.textContent = L('已购买用户不再显示购买入口；如需换机或续费，请联系 contact@blctek.com。', 'Purchase options are hidden once licensed. For a device transfer or renewal, contact contact@blctek.com.');
      statusCard.appendChild(note);
    }
  }

  async function load() {
    try {
      const status = await api('/api/license/status');
      render(status);
      if (status.keyring_ok === false) {
        $('statusMsg').textContent = L('软件组件可能损坏，请使用官方安装包重新安装', 'A software component may be damaged. Please reinstall using the official installer.');
        $('statusMsg').className = 'msg err';
      } else {
        $('statusMsg').textContent = '';
        $('statusMsg').className = 'msg';
      }
    } catch (err) {
      $('statusMsg').textContent = L('无法读取授权状态：', 'Could not read licence status: ') + err.message;
      $('statusMsg').className = 'msg err';
    }
    loadEvents();
  }

  async function loadEvents() {
    try {
      const data = await api('/api/license/events?limit=20');
      const list = $('eventList');
      const events = (data && data.events) || [];
      if (!events.length) { list.innerHTML = L('<li>暂时没有授权事件</li>', '<li>No licence events yet</li>'); return; }
      list.innerHTML = events.slice().reverse().map((ev) => {
        const at = fmtDate(ev.at);
        const kind = esc(ev.event || 'event');
        const extra = ev.license_id ? ' · ' + esc(ev.license_id) : '';
        return `<li>${esc(at)} · ${kind}${extra}</li>`;
      }).join('');
    } catch (err) {
      $('eventList').innerHTML = L('<li>事件读取失败</li>', '<li>Could not load events</li>');
    }
  }

  async function copyMachine() {
    const text = $('machineCode').textContent.trim();
    if (!text || text === '—') return;
    try {
      await navigator.clipboard.writeText(text);
      $('statusMsg').textContent = L('本机识别码已复制。', 'Machine code copied.');
      $('statusMsg').className = 'msg ok';
    } catch (err) {
      const range = document.createRange();
      range.selectNodeContents($('machineCode'));
      const sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
      $('statusMsg').textContent = L('已选中识别码，请按 Ctrl+C 复制。', 'Machine code selected — press Ctrl+C to copy.');
      $('statusMsg').className = 'msg ok';
    }
  }

  async function importLicense(text) {
    const content = String(text || '').trim();
    if (!content) {
      setImportMsg(L('请选择授权文件或粘贴授权文本。', 'Choose a licence file or paste the licence text.'), true);
      return;
    }
    setImportMsg(L('正在校验签名和机器绑定…', 'Verifying the signature and device binding…'), false);
    try {
      const data = await api('/api/license/import', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content }),
      });
      const prev = state.status || {};
      render(Object.assign({}, prev, data, { quota: data.quota || prev.quota }));
      $('verifiedStamp').classList.add('on');
      setImportMsg(L('导入成功，已核验本机授权。', 'Imported — licence verified on this machine.'), false);
      $('licenseText').value = '';
    } catch (err) {
      setImportMsg(L('导入失败：', 'Import failed: ') + err.message, true);
    }
  }

  function setImportMsg(text, isErr) {
    const el = $('importMsg');
    el.textContent = text;
    el.className = 'msg' + (isErr ? ' err' : ' ok');
  }

  async function backupLicense() {
    try {
      const data = await api('/api/license/file');
      const blob = new Blob([data.content || ''], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = data.filename || 'license.json';
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 2000);
      setImportMsg(L('已生成授权备份。', 'Licence backup created.'), false);
    } catch (err) {
      setImportMsg(L('没有可备份的授权文件：', 'No licence to back up: ') + err.message, true);
    }
  }

  async function startTrial() {
    const btn = $('btnStartTrial');
    btn.disabled = true;
    try {
      await api('/api/trial/start', { method: 'POST' });
      await load();
      $('statusMsg').textContent = L('试用已开始，3 天内全功能。', 'Trial started — full features for 3 days.');
      $('statusMsg').className = 'msg ok';
    } catch (err) {
      $('statusMsg').textContent = err.message || L('试用启用失败', 'Could not start the trial');
      $('statusMsg').className = 'msg err';
      btn.disabled = false;
    }
  }

  function readFile(file) {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => { $('licenseText').value = String(reader.result || ''); };
    reader.onerror = () => setImportMsg(L('文件读取失败。', 'Could not read the file.'), true);
    reader.readAsText(file);
  }

  function bind() {
    const buy = $('buyLink');
    if (buy) {
      buy.addEventListener('click', (ev) => {
        let url = (state.status && state.status.purchase_url) || '';
        if (!EN && /\/en\/purchase(\?|$)/.test(url)) url = url.replace('/en/purchase', '/purchase');
        if (!/^https?:\/\//i.test(url)) return;
        ev.preventDefault();
        const machine = (state.status && (state.status.machine_display || state.status.machine_code)) || '';
        const pend = loadPendingClaim();
        let token = (pend && pend.token) || '';
        if (!token) { token = newClaimToken(); savePendingClaim(token); }
        const qs = new URLSearchParams({
          sku: 'personal', machine_code: machine, from: 'license', claim: token,
        });
        const full = url + (url.includes('?') ? '&' : '?') + qs.toString();
        window.open(full, '_blank', 'noopener');
        $('statusMsg').textContent = L('已打开 Creem 结账页；付款完成后本机会自动解锁。', 'Opened the Creem checkout; this machine unlocks automatically after payment.');
        $('statusMsg').className = 'msg';
        startClaimPolling(token);
      });
    }
    const pendOnLoad = loadPendingClaim();
    if (pendOnLoad && pendOnLoad.token) startClaimPolling(pendOnLoad.token);
    $('btnCopyMachine').addEventListener('click', copyMachine);
    $('btnImport').addEventListener('click', () => importLicense($('licenseText').value));
    $('btnBackup').addEventListener('click', backupLicense);
    $('btnStartTrial').addEventListener('click', startTrial);
    $('licenseFile').addEventListener('change', (ev) => readFile(ev.target.files && ev.target.files[0]));
    const drop = $('licenseDrop');
    drop.addEventListener('click', () => $('licenseFile').click());
    drop.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); $('licenseFile').click(); }
    });
    ['dragenter', 'dragover'].forEach((name) => drop.addEventListener(name, (ev) => {
      ev.preventDefault(); drop.classList.add('hot');
    }));
    ['dragleave', 'drop'].forEach((name) => drop.addEventListener(name, (ev) => {
      ev.preventDefault(); drop.classList.remove('hot');
    }));
    drop.addEventListener('drop', (ev) => readFile(ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0]));
  }

  bind();
  load().then(() => startMachineRecovery());
})();
