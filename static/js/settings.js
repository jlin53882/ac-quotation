/* settings.js - 系統設定頁 */
function loadSettings() {
  api('GET', '/api/settings').then(function(s) {
    var html = '<div class="top-bar"><h2>⚙️ 系統設定</h2></div>';
    html += '<div class="q-section" style="max-width:600px"><div class="q-section-head">報價設定</div><div class="q-section-body">';
    html += '<div class="q-grid">';
    html += '<div class="q-field"><label>稅率（小數）</label><input id="set-tax" type="number" step="0.01" min="0" max="1" value="'+(s.tax_rate||0.05)+'"></div>';
    html += '<div class="q-field"><label>有效期限（天）</label><input id="set-days" type="number" min="1" value="'+(s.default_validity_days||30)+'"></div>';
    html += '</div>';
    html += '<div class="q-field" style="margin-top:12px"><label>公司名稱</label><input id="set-company" value="'+esc(s.company_name||'')+'"></div>';
    html += '</div></div>';
    html += '<div style="margin-top:12px"><button class="act-btn primary" onclick="saveSettings()">💾 儲存設定</button></div>';
    document.getElementById('mainContent').innerHTML = html;
  });
}

function saveSettings() {
  var data = {
    settings: {
      tax_rate: document.getElementById('set-tax').value,
      default_validity_days: document.getElementById('set-days').value,
      company_name: document.getElementById('set-company').value,
    }
  };
  api('PUT', '/api/settings', data).then(function() {
    alert('設定已儲存');
  }).catch(function(e) { alert('儲存失敗：'+e.message); });
}
