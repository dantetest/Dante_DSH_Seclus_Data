/* Licence recovery + transfer forms. No external dependencies. */
(function () {
  'use strict';

  function byId(id) { return document.getElementById(id); }

  /* ---------- recover ---------- */
  var rcBtn = byId('rc-submit');
  if (rcBtn) {
    var rcErr = byId('rc-error');
    var rcShow = function (m) { if (rcErr) { rcErr.textContent = m; rcErr.hidden = false; } };
    rcBtn.addEventListener('click', function () {
      var order = (byId('rc-order').value || '').trim();
      var email = (byId('rc-email').value || '').trim();
      if (!order || !email) { rcShow('Enter both the Creem order ID and the email used at checkout.'); return; }
      if (rcErr) rcErr.hidden = true;
      rcBtn.disabled = true;
      fetch('/api/order?order_id=' + encodeURIComponent(order) + '&email=' + encodeURIComponent(email), { cache: 'no-store' })
        .then(function (res) { return res.json(); })
        .then(function (o) {
          rcBtn.disabled = false;
          if (o && o.checkout_id && (o.status === 'paid' || o.status === 'complete')) {
            window.location.href = '/en/order-complete?checkout_id=' + encodeURIComponent(o.checkout_id);
            return;
          }
          if (o && (o.status === 'refunded' || o.status === 'disputed')) {
            rcShow('This order was refunded. Email contact@blctek.com if you need help.');
            return;
          }
          rcShow('No paid order found for that order ID and email. Check the Creem receipt, or email contact@blctek.com.');
        })
        .catch(function () { rcBtn.disabled = false; rcShow('Network error. Try again.'); });
    });
  }

  /* ---------- transfer ---------- */
  var trBtn = byId('tr-submit');
  if (trBtn) {
    var trErr = byId('tr-error'), trRes = byId('tr-result'), trKey = byId('tr-licence'), trCopy = byId('tr-copy');
    var trShow = function (m) { if (trErr) { trErr.textContent = m; trErr.hidden = false; } };
    var messages = {
      machine_code_invalid: 'A machine code must look like V3-XXXX-XXXX-XXXX-XXXX.',
      order_not_found: 'No order with that ID. Check the Creem receipt.',
      order_not_paid: 'Payment for this order is not confirmed.',
      licence_not_bound: 'This licence is not bound to a device yet. Open the order page first and bind it.',
      machine_code_mismatch: 'The current machine code does not match the device this licence is bound to.',
      transfer_limit_reached: 'This licence has already used its free transfer. Email contact@blctek.com to arrange another transfer (a fee applies).'
    };
    trBtn.addEventListener('click', function () {
      var order = (byId('tr-order').value || '').trim();
      var oldm = (byId('tr-old').value || '').trim();
      var newm = (byId('tr-new').value || '').trim();
      if (!order || !oldm || !newm) { trShow('Fill in the order ID and both machine codes.'); return; }
      if (trErr) trErr.hidden = true;
      trBtn.disabled = true;
      fetch('/api/order/rebind', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ order_id: order, machine_code: oldm, new_machine_code: newm })
      }).then(function (res) { return res.json().then(function (j) { return { ok: res.ok, body: j }; }); })
        .then(function (r) {
          trBtn.disabled = false;
          if (r.ok && r.body && r.body.licence) {
            if (trKey) trKey.textContent = r.body.licence;
            if (trRes) trRes.hidden = false;
            return;
          }
          var code = (r.body && r.body.error && (r.body.error.message || r.body.error.code)) || 'error';
          trShow(messages[code] || 'Could not transfer the licence. Email contact@blctek.com with your Creem order ID.');
        })
        .catch(function () { trBtn.disabled = false; trShow('Network error. Try again.'); });
    });
    if (trCopy) {
      trCopy.addEventListener('click', function () {
        var lic = trKey ? trKey.textContent : '';
        if (lic && navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(lic).then(function () {
            trCopy.textContent = 'Copied'; trCopy.disabled = true;
          }).catch(function () {});
        }
      });
    }
  }
})();
