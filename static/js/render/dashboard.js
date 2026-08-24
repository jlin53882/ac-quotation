/* dashboard.js - 儀表板卡片 + 報表分析 */
function loadDashboard() {
  api('GET', '/api/stats/dashboard').then(function(d) {
    var html = '<div class="top-bar"><h2>📊 儀表板</h2></div>';
    // 卡片
    html += '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin-bottom:20px">';
    html += dashCard('📋 報價單總數', d.quotes.total, '#1e3a5f');
    html += dashCard('📝 草稿', d.quotes.draft, '#2980b9');
    html += dashCard('📤 已發送', d.quotes.sent, '#e67e22');
    html += dashCard('✅ 已接受', d.quotes.accepted, '#27ae60');
    html += dashCard('💰 已接受金額', formatMoney(d.amounts.total), '#8e44ad');
    html += dashCard('⏳ 待回覆金額', formatMoney(d.amounts.pending), '#e67e22');
    html += dashCard('👥 客戶數', d.customers, '#16a085');
    html += dashCard('📦 產品/服務', d.products, '#2c3e50');
    html += dashCard('📋 訂單數', d.orders.total, '#d35400');
    html += dashCard('💰 訂單金額', formatMoney(d.orders.amount), '#d35400');
    html += '</div>';
    // 狀態分佈
    html += '<div class="q-section"><div class="q-section-head">報價單狀態分佈</div><div class="q-section-body">';
    html += '<div style="display:flex;gap:16px;flex-wrap:wrap">';
    var statuses = [{s:'draft',l:'草稿',c:'#2980b9'},{s:'sent',l:'已發送',c:'#e67e22'},{s:'accepted',l:'已接受',c:'#27ae60'},{s:'rejected',l:'已拒絕',c:'#e74c3c'},{s:'expired',l:'已失效',c:'#95a5a6'},{s:'converted',l:'已轉訂單',c:'#8e44ad'}];
    statuses.forEach(function(st) {
      var cnt = d.quotes[st.s] || 0;
      html += '<div style="text-align:center;min-width:80px"><div style="font-size:24px;font-weight:700;color:'+st.c+'">'+cnt+'</div><div style="font-size:12px;color:#888">'+st.l+'</div></div>';
    });
    html += '</div></div></div>';
    document.getElementById('mainContent').innerHTML = html;
  });
}

function dashCard(title, value, color) {
  return '<div style="background:#fff;border-radius:10px;padding:14px;box-shadow:0 1px 4px rgba(0,0,0,.06);border-top:3px solid '+color+'"><div style="font-size:12px;color:#888;margin-bottom:4px">'+title+'</div><div style="font-size:20px;font-weight:700;color:'+color+'">'+value+'</div></div>';
}

function loadReport() {
  api('GET', '/api/report/summary').then(function(d) {
    var html = '<div class="top-bar"><h2>📈 報表分析</h2></div>';
    // 總覽
    var s = d.summary;
    html += '<div class="q-section"><div class="q-section-head">報價總覽</div><div class="q-section-body">';
    html += '<div style="display:flex;gap:20px;flex-wrap:wrap">';
    html += '<div><strong>'+s.total_quotes+'</strong> 張報價單</div>';
    html += '<div>總金額 <strong>'+formatMoney(s.total_amount)+'</strong></div>';
    html += '<div>稅金 <strong>'+formatMoney(s.total_tax)+'</strong></div>';
    html += '<div style="color:#27ae60">接受 '+s.accepted_count+'</div>';
    html += '<div style="color:#8e44ad">轉訂單 '+s.converted_count+'</div>';
    html += '<div style="color:#e74c3c">拒絕 '+s.rejected_count+'</div>';
    html += '</div></div></div>';
    // 月份統計
    if (d.monthly.length > 0) {
      html += '<div class="q-section"><div class="q-section-head">月度統計</div><div class="q-section-body"><div class="quote-table-wrap"><table class="quote-table"><thead><tr><th>月份</th><th>報價數</th><th>金額</th></tr></thead><tbody>';
      d.monthly.forEach(function(m) {
        html += '<tr><td>'+esc(m.month)+'</td><td>'+m.cnt+'</td><td>'+formatMoney(m.amount)+'</td></tr>';
      });
      html += '</tbody></table></div></div></div>';
    }
    // 客戶排名
    if (d.by_customer.length > 0) {
      html += '<div class="q-section"><div class="q-section-head">客戶排名（Top 10）</div><div class="q-section-body"><div class="quote-table-wrap"><table class="quote-table"><thead><tr><th>客戶</th><th>報價數</th><th>金額</th></tr></thead><tbody>';
      d.by_customer.forEach(function(c) {
        html += '<tr><td>'+esc(c.customer_name)+'</td><td>'+c.cnt+'</td><td>'+formatMoney(c.amount)+'</td></tr>';
      });
      html += '</tbody></table></div></div></div>';
    }
    document.getElementById('mainContent').innerHTML = html;
  });
}
