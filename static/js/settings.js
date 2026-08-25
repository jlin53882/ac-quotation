/* settings.js - 系統設定頁 + 變更密碼 */
function loadSettings() {
  api('GET', '/api/settings').then(function(s) {
    var html = '<div class="top-bar"><h2>⚙️ 系統設定</h2></div>';
    // 報價設定
    html += '<div class="q-section" style="max-width:600px"><div class="q-section-head">報價設定</div><div class="q-section-body">';
    html += '<div class="q-grid">';
    html += '<div class="q-field"><label>稅率（小數）</label><input id="set-tax" type="number" step="0.01" min="0" max="1" value="'+(s.tax_rate||0.05)+'"></div>';
    html += '<div class="q-field"><label>有效期限（天）</label><input id="set-days" type="number" min="1" value="'+(s.default_validity_days||30)+'"></div>';
    html += '</div>';
    html += '<div class="q-field" style="margin-top:12px"><label>公司名稱</label><input id="set-company" value="'+esc(s.company_name||'')+'"></div>';
    html += '<div style="margin-top:12px"><button class="act-btn primary" onclick="saveSettings()">💾 儲存設定</button></div>';
    html += '</div></div>';
    // 變更密碼
    html += '<div class="q-section" style="max-width:600px;margin-top:20px"><div class="q-section-head">🔑 變更密碼</div><div class="q-section-body">';
    html += '<div class="q-field"><label>舊密碼</label><input id="old-pw" type="password"></div>';
    html += '<div class="q-field"><label>新密碼（至少 6 碼）</label><input id="new-pw" type="password" minlength="6"></div>';
    html += '<div class="q-field"><label>確認新密碼</label><input id="confirm-pw" type="password"></div>';
    html += '<div style="margin-top:12px"><button class="act-btn primary" onclick="doChangePassword()">🔑 變更密碼</button></div>';
    html += '</div></div>';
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

function doChangePassword() {
  var old = document.getElementById('old-pw').value;
  var np = document.getElementById('new-pw').value;
  var cp = document.getElementById('confirm-pw').value;
  if (!old || !np) { alert('請填寫所有欄位'); return; }
  if (np !== cp) { alert('兩次密碼不一致'); return; }
  if (np.length < 6) { alert('密碼至少 6 碼'); return; }
  api('PUT', '/api/auth/password', {old_password: old, new_password: np})
    .then(function() { alert('密碼已變更'); document.getElementById('old-pw').value=''; document.getElementById('new-pw').value=''; document.getElementById('confirm-pw').value=''; })
    .catch(function(e) { alert('變更失敗：' + (e.detail || e.message)); });
}
