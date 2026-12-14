/* Order status polling. Shows pending only when an order id is present. */
(function () {
  'use strict';
  var pending = document.querySelector('[data-order-state="pending"]');
  if (!pending) return;

  var params = new URLSearchParams(window.location.search);
  var checkoutId = params.get('checkout_id') || params.get('order_id') || params.get('checkout');
  if (!checkoutId) return;

  var timer = null;
  var attempts = 0;
  pending.hidden = false;

  function stop() {
    if (timer) { clearInterval(timer); timer = null; }
  }

  function showLicence(licence) {
    var panel = document.querySelector('[data-licence-panel]');
    var key = document.querySelector('[data-licence-key]');
    var copy = document.querySelector('[data-licence-copy]');
    var bind = document.querySelector('[data-bind-panel]');
    if (bind) bind.hidden = true;
    if (!panel || !key) return;
    key.textContent = licence;
    panel.hidden = false;
    if (copy) {
      copy.addEventListener('click', function () {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(licence).then(function () {
            copy.textContent = 'Copied';
            copy.disabled = true;
          }).catch(function () {});
        }
      });
    }
  }

  function showBind() {
    var bind = document.querySelector('[data-bind-panel]');
    if (bind) bind.hidden = false;
  }

  function bindLicence(machine) {
    var bind = document.querySelector('[data-bind-panel]');
    var err = document.querySelector('[data-bind-error]');
    var btn = document.querySelector('[data-bind-submit]');
    if (err) err.hidden = true;
    if (btn) btn.disabled = true;
    fetch('/api/order/bind', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ checkout_id: checkoutId, machine_code: machine })
    }).then(function (res) { return res.json().then(function (j) { return { ok: res.ok, body: j }; }); })
      .then(function (r) {
        if (btn) btn.disabled = false;
        if (r.ok && r.body && r.body.licence) { showLicence(String(r.body.licence)); return; }
        var code = (r.body && r.body.error && (r.body.error.message || r.body.error.code)) || 'error';
        var msg = {
          machine_code_invalid: 'That does not look like a machine code. Copy it from the app: Licence page, machine code starts with V3-.',
          license_already_bound: 'This licence is already bound to another device. Email contact@blctek.com to transfer it.',
          order_not_found: 'We cannot find this order yet. Wait a moment and try again, or email contact@blctek.com.',
          order_not_paid: 'The payment is not confirmed yet. Wait a moment and try again.'
        }[code] || 'Could not bind the licence. Email contact@blctek.com with your Creem order ID.';
        if (err) { err.textContent = msg; err.hidden = false; }
      })
      .catch(function () {
        if (btn) btn.disabled = false;
        if (err) { err.textContent = 'Network error. Try again or email contact@blctek.com.'; err.hidden = false; }
      });
  }

  var bindBtn = document.querySelector('[data-bind-submit]');
  if (bindBtn) {
    bindBtn.addEventListener('click', function () {
      var input = document.querySelector('#bind-machine');
      var machine = input ? input.value.trim() : '';
      if (!machine) {
        var err = document.querySelector('[data-bind-error]');
        if (err) { err.textContent = 'Paste the machine code from the app first.'; err.hidden = false; }
        return;
      }
      bindLicence(machine);
    });
  }

  var licenceShown = false;
  function check() {
    attempts += 1;
    fetch('/api/order?checkout_id=' + encodeURIComponent(checkoutId), { cache: 'no-store' })
      .then(function (res) { return res.ok ? res.json() : null; })
      .then(function (order) {
        if (!order) return;
        var status = String(order.status || '').toLowerCase();
        if (status === 'paid' || status === 'complete') {
          pending.hidden = true;
          stop();
          if (order.licence) { if (!licenceShown) { licenceShown = true; showLicence(String(order.licence)); } }
          else showBind();
        } else if (status === 'failed' || status === 'cancelled' || status === 'refunded') {
          pending.innerHTML = '<p><b>Payment was not completed.</b> Return to <a href="/en/purchase">purchase</a> or contact support.</p>';
          stop();
        }
      })
      .catch(function () { /* keep pending visible; do not fake success */ });
    if (attempts >= 100) stop();
  }

  check();
  timer = window.setInterval(check, 3000);
})();
