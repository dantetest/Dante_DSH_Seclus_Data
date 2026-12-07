/* Template-field schema panel (bilingual UI glue).
 * Polls the local job list and shows blank/filled contract fields returned by
 * the V3 template detector. It never invents a redaction target. */
(function () {
  'use strict';
  var isEn = (document.documentElement.lang || '').toLowerCase().indexOf('en') === 0;
  var FIELD_EN = {
    '甲方名称': 'Party A name', '乙方姓名': 'Party B name',
    '法定代表人': 'Legal representative', '注册地址': 'Registered address',
    '联系电话': 'Phone', '身份证号': 'ID number', '岗位': 'Position',
    '工资': 'Wage', '合同期限': 'Contract term'
  };
  var panel = document.createElement('div');
  panel.id = 'templateFieldsPanel';
  panel.style.cssText = 'position:fixed;left:18px;bottom:44px;z-index:60;max-width:320px;max-height:42vh;overflow:auto;background:#17130e;color:#efe8d8;border:1px solid #514534;padding:12px 14px;font:12px/1.5 system-ui,sans-serif;display:none;box-shadow:0 8px 30px rgba(0,0,0,.35)';
  document.body.appendChild(panel);

  function label(name) {
    return isEn ? (FIELD_EN[name] || name) : name;
  }

  function render(fields) {
    if (!fields || !fields.length) { panel.style.display = 'none'; return; }
    var title = isEn ? 'Template fields' : '模板字段';
    var blank = fields.filter(function (f) { return !f.filled; }).length;
    var html = '<div style="font-weight:700;letter-spacing:.06em;margin-bottom:6px">' +
      title + ' · ' + fields.length + '</div>';
    html += '<div style="color:#b9ab8f;margin-bottom:8px">' +
      (isEn ? blank + ' blank · filled fields are redacted' : blank + ' 个空字段 · 仅填写值才脱敏') +
      '</div>';
    fields.forEach(function (f) {
      var filled = !!f.filled;
      html += '<div style="display:flex;justify-content:space-between;gap:12px;border-top:1px solid #332b20;padding:4px 0">' +
        '<span>' + label(f.field || f.label || '') + '</span>' +
        '<span style="color:' + (filled ? '#c8ff3d' : '#877d6c') + '">' +
        (filled ? (isEn ? 'filled' : '已填写') : (isEn ? 'blank' : '空')) +
        '</span></div>';
    });
    panel.innerHTML = html;
    panel.style.display = 'block';
  }

  var last = '';
  function poll() {
    fetch('/api/jobs', { cache: 'no-store' }).then(function (r) { return r.json(); })
      .then(function (data) {
        var jobs = (data && data.jobs) || [];
        var hit = null;
        for (var i = 0; i < jobs.length; i++) {
          var fs = jobs[i].template_fields;
          if (fs && fs.length) { hit = fs; break; }
        }
        var sig = hit ? JSON.stringify(hit) : '';
        if (sig !== last) { last = sig; render(hit); }
      }).catch(function () {});
  }
  poll();
  setInterval(poll, 2000);
})();
