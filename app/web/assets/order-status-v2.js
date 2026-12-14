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
          if (order.licence) showLicence(String(order.licence));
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
