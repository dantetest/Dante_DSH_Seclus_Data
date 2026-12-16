/* Checkout interactions. No external dependencies; S0 remains fully usable without JS. */
(function () {
  'use strict';

  function showCheckoutState(kind, message) {
    var base = document.getElementById('checkout-state');
    if (base) base.hidden = true;
    var nodes = document.querySelectorAll('[data-checkout-state]');
    var found = null;
    nodes.forEach(function (node) {
      node.hidden = node.getAttribute('data-checkout-state') !== kind;
      if (node.getAttribute('data-checkout-state') === kind) found = node;
    });
    if (found && message) found.textContent = message;
    return found;
  }

  var params = new URLSearchParams(window.location.search);
  var error = (params.get('error') || '').toLowerCase();
  if (error === 'unavailable' || error === 'not_configured') {
    showCheckoutState('unavailable');
  } else if (error === 'failed' || error === 'cancelled' || error === 'declined') {
    showCheckoutState('error');
  }

  // Opened from the desktop app: carry the machine code and a claim token into
  // /api/checkout so the server can bind the licence and the app can auto-unlock.
  // A discount code in the page URL is forwarded as well (works with or without the app).
  var appMachine = (params.get('machine_code') || params.get('machine') || '').trim();
  var appClaim = (params.get('claim') || '').trim();
  var discountCode = (params.get('discount_code') || params.get('discount') || '').trim();
  // If the app only forwarded the machine code (plain link click / older build), create
  // the claim here so the server can bind the licence and the app can pick it up by machine.
  if (appMachine && /^V3-[0-9A-F]{4}(?:-[0-9A-F]{4}){3}$/i.test(appMachine) && !/^[A-Za-z0-9_-]{16,64}$/.test(appClaim)) {
    var rb = new Uint8Array(16);
    if (window.crypto && window.crypto.getRandomValues) window.crypto.getRandomValues(rb);
    else for (var bi = 0; bi < rb.length; bi += 1) rb[bi] = Math.floor(Math.random() * 256);
    appClaim = Array.prototype.map.call(rb, function (x) { return ('0' + x.toString(16)).slice(-2); }).join('');
  }
  if ((appMachine && appClaim) || discountCode) {
    document.querySelectorAll('a[data-checkout]').forEach(function (link) {
      var product = link.getAttribute('data-checkout') || 'annual';
      var href = '/api/checkout?product=' + encodeURIComponent(product);
      if (appMachine && appClaim) {
        href += '&machine=' + encodeURIComponent(appMachine) + '&claim=' + encodeURIComponent(appClaim);
      }
      if (discountCode) href += '&discount_code=' + encodeURIComponent(discountCode);
      link.setAttribute('href', href);
    });
    if (appMachine && appClaim) {
      var baseState = document.getElementById('checkout-state');
      if (baseState) {
        var en = /^en/i.test(document.documentElement.lang || '');
        baseState.textContent = en
          ? 'Opened from the app. After payment this device unlocks automatically — you can close this tab and return to the app.'
          : '已从应用打开：付款完成后本机会自动解锁，可关闭此页返回应用。';
      }
    }
  }

  document.querySelectorAll('a[data-checkout]').forEach(function (link) {
    link.addEventListener('click', function () {
      // Deliberately do not preventDefault: the real href is the fallback.
      // The server will either 302 to Creem or 302 back with ?error=unavailable.
      showCheckoutState('opening');
      document.querySelectorAll('a[data-checkout]').forEach(function (el) {
        el.setAttribute('aria-disabled', 'true');
      });
    });
  });

  function licenceStatus() {
    var panel = document.getElementById('current-licence');
    if (!panel) return;
    fetch('/api/license/status', { cache: 'no-store' })
      .then(function (res) { return res.ok ? res.json() : null; })
      .then(function (status) {
        if (!status) return;
        var state = String(status.state || '').toLowerCase();
        var trial = status.trial || {};
        var card = panel.querySelector('[data-licence="trial"]');
        var licensed = panel.querySelector('[data-licence="licensed"]');
        if (state === 'trial' || state === 'free' && trial.used) {
          var days = Number(trial.days_left);
          var label = isFinite(days) ? Math.max(0, Math.ceil(days)) : null;
          if (card) {
            var title = card.querySelector('b');
            if (title) title.textContent = label === null
              ? 'Trial · active'
              : 'Trial · ' + label + ' day' + (label === 1 ? '' : 's') + ' left';
            card.hidden = false;
          }
          if (licensed) licensed.hidden = true;
          panel.hidden = false;
        } else if (state === 'paid' || state === 'licensed' || state === 'grace') {
          var code = String(status.machine_display || status.machine_code || '');
          var suffix = code.length > 8 ? '…' + code.slice(-8) : code;
          var expires = String(status.expires || (status.license || {}).expires_at || '');
          if (licensed) {
            var title = licensed.querySelector('b');
            if (title) title.textContent = suffix ? 'Licensed to ' + suffix : 'Licensed';
            var note = licensed.querySelector('span');
            if (note) note.textContent = expires ? 'Licensed until ' + expires + ' · one device.' : 'Perpetual licence · one device.';
            licensed.hidden = false;
          }
          if (card) card.hidden = true;
          panel.hidden = false;
        }
      })
      .catch(function () { /* keep S5 hidden when local status is unavailable */ });
  }

  licenceStatus();
})();
