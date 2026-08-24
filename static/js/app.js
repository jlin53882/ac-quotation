/* app.js - sidebar + 報價列表 + 狀態流操作 */
var currentTab = 'all';
var ALL_QUOTES = [];

var SIDEBAR_ITEMS = [
  {id: 'quotes', label: '📊 報價單管理', children: [
    {id: 'all', label: '所有報價單'},
    {id: 'draft', label: '📝 草稿'},
    {id: 'sent', label: '📤 已發送'},
    {id: 'accepted', label: '✅ 已接受'},
    {id: 'rejected', label: '❌ 已拒絕'},
    {id: 'expired', label: '⏰ 已失效'},
  ]},
  {id: 'customers', label: '👥 客戶管理'},
  {id: 'products', label: '📦 產品/服務'},
  {id: 'orders', label: '📋 訂單管理'},
  {id: 'dashboard', label: '📊 儀表板'},
  {id: 'report', label: '📈 報表分析'},
  {id: 'settings', label: '⚙️ 系統設定'},
];

function buildSidebar() {
  var sb = document.getElementById('sidebar');
  var html = '';
  SIDEBAR_ITEMS.forEach(function(item) {
    if (item.children) {
      html += '<h3>' + esc(item.label) + '</h3>';
      item.children.forEach(function(c) {
        html += '<div class="nav-item' + (currentTab === c.id ? ' active' : '') + '" data-tab="' + c.id + '">' + esc(c.label) + '</div>';
      });
    } else {
      html += '<div class="nav-item' + (currentTab === item.id ? ' active' : '') + '" data-tab="' + item.id + '">' + esc(item.label) + '</div>';
    }
  });
  sb.innerHTML = html;
  sb.querySelectorAll('.nav-item').forEach(function(el) {
    el.onclick = function() {
      currentTab = el.dataset.tab;
      buildSidebar();
      if (['all','draft','sent','accepted','rejected','expired'].indexOf(currentTab) >= 0) loadQuotes();
      else if (currentTab === 'orders') loadOrders();
      else if (currentTab === 'dashboard') loadDashboard();
      else if (currentTab === 'report') loadReport();
      else if (currentTab === 'settings') loadSettings();
      else renderPlaceholder(currentTab);
    };
  });
}

function renderPlaceholder(id) {
  var labels = {customers: '👥 客戶管理', products: '📦 產品/服務'};
  document.getElementById('mainContent').innerHTML = '<div class="top-bar"><h2>' + (labels[id]||id) + '</h2></div><p style="color:#888;padding:20px;">功能即將上線</p>';
}

function loadQuotes() {
  api('GET', '/api/quotes?status=' + currentTab).then(function(data) {
    ALL_QUOTES = data;
    renderQuotesList();
  });
}

function renderQuotesList() {
  var tabs = ['all','draft','sent','accepted','rejected','expired'];
  var tabLabels = {all:'所有',draft:'📝 草稿',sent:'📤 已發送',accepted:'✅ 已接受',rejected:'❌ 已拒絕',expired:'⏰ 已失效'};
  var html = '<div class="top-bar"><h2>報價單管理</h2><button class="btn-new" onclick="showNewQuote()">＋ 新增報價單</button></div>';
  // status tabs
  html += '<div class="status-tabs">';
  tabs.forEach(function(t) {
    html += '<div class="status-tab' + (currentTab === t ? ' active' : '') + '" onclick="switchTab(\'' + t + '\')">' + tabLabels[t] + '</div>';
  });
  html += '</div>';
  // table
  if (ALL_QUOTES.length === 0) {
    html += '<p style="color:#888;padding:20px;">尚無報價單</p>';
  } else {
    html += '<div class="quote-table-wrap"><table class="quote-table"><thead><tr><th>報價單號</th><th>客戶</th><th>專案</th><th>金額</th><th>狀態</th><th>日期</th><th>操作</th></tr></thead><tbody>';
    ALL_QUOTES.forEach(function(q) {
      html += '<tr>';
      html += '<td><strong>' + esc(q.quote_no) + '</strong></td>';
      html += '<td>' + esc(q.customer_name || '-') + '</td>';
      html += '<td>' + esc(q.project_name || '-') + '</td>';
      html += '<td>' + formatMoney(q.total) + '</td>';
      html += '<td><span class="st-badge st-' + q.status + '">' + statusLabel(q.status) + '</span></td>';
      html += '<td>' + esc(q.quote_date) + '</td>';
      html += '<td>' + actionBtns(q) + '</td>';
      html += '</tr>';
    });
    html += '</tbody></table></div>';
  }
  document.getElementById('mainContent').innerHTML = html;
}

function statusLabel(s) {
  var m = {draft:'草稿',sent:'已發送',accepted:'已接受',rejected:'已拒絕',expired:'已失效',converted:'已轉訂單'};
  return m[s] || s;
}

function actionBtns(q) {
  var btns = [];
  if (q.status === 'draft') {
    btns.push('<button class="act-btn primary" onclick="sendQuote(' + q.id + ')">📤 發送</button>');
    btns.push('<button class="act-btn" onclick="deleteQuote(' + q.id + ')">🗑 刪除</button>');
  } else if (q.status === 'sent') {
    btns.push('<button class="act-btn" style="color:#27ae60" onclick="acceptQuote(' + q.id + ')">✅ 接受</button>');
    btns.push('<button class="act-btn" style="color:#e74c3c" onclick="rejectQuote(' + q.id + ')">❌ 拒絕</button>');
  } else if (q.status === 'accepted') {
    btns.push('<button class="act-btn primary" onclick="convertQuote(' + q.id + ')">📋 轉訂單</button>');
  }
  btns.push('<button class="act-btn" onclick="copyQuote(' + q.id + ')">📄 複製</button>');
  return btns.join(' ');
}

function switchTab(t) { currentTab = t; buildSidebar(); loadQuotes(); }

function sendQuote(id) {
  if (!confirm('確定發送此報價單？')) return;
  api('POST', '/api/quotes/' + id + '/send').then(function() { loadQuotes(); });
}
function acceptQuote(id) {
  if (!confirm('確定接受此報價單？')) return;
  api('POST', '/api/quotes/' + id + '/accept').then(function() { loadQuotes(); });
}
function rejectQuote(id) {
  if (!confirm('確定拒絕此報價單？')) return;
  api('POST', '/api/quotes/' + id + '/reject').then(function() { loadQuotes(); });
}
function convertQuote(id) {
  if (!confirm('確定轉為訂單？')) return;
  api('POST', '/api/quotes/' + id + '/convert').then(function(d) {
    alert('已轉為訂單：' + d.order_no);
    loadQuotes();
  });
}
function copyQuote(id) {
  api('POST', '/api/quotes/' + id + '/copy').then(function(d) {
    alert('已複製：' + d.quote_no);
    loadQuotes();
  });
}
function deleteQuote(id) {
  if (!confirm('確定刪除此草稿？')) return;
  api('DELETE', '/api/quotes/' + id).then(function() { loadQuotes(); });
}
function showNewQuote() {
  alert('新增報價單表單即將上線（Phase 3 前端）');
}

// init
buildSidebar();
loadQuotes();

// --- 訂單頁 ---
function loadOrders() {
  api('GET', '/api/orders').then(function(data) { renderOrdersList(data); });
}

function renderOrdersList(orders) {
  var html = '<div class="top-bar"><h2>📋 訂單管理</h2></div>';
  if (orders.length === 0) {
    html += '<p style="color:#888;padding:20px;">尚無訂單</p>';
  } else {
    html += '<div class="quote-table-wrap"><table class="quote-table"><thead><tr><th>訂單號</th><th>客戶</th><th>來源報價</th><th>金額</th><th>狀態</th><th>日期</th><th>操作</th></tr></thead><tbody>';
    orders.forEach(function(o) {
      html += '<tr>';
      html += '<td><strong>' + esc(o.order_no) + '</strong></td>';
      html += '<td>' + esc(o.customer_name || '-') + '</td>';
      html += '<td>' + esc(o.quote_no || '-') + '</td>';
      html += '<td>' + formatMoney(o.total) + '</td>';
      html += '<td><span class="st-badge st-' + o.status + '">' + orderStatusLabel(o.status) + '</span></td>';
      html += '<td>' + esc(o.order_date) + '</td>';
      html += '<td>' + orderActionBtns(o) + '</td>';
      html += '</tr>';
    });
    html += '</tbody></table></div>';
  }
  document.getElementById('mainContent').innerHTML = html;
}

function orderStatusLabel(s) {
  var m = {confirmed:'已確認',delivered:'已交貨',paid:'已付款',cancelled:'已取消'};
  return m[s] || s;
}

function orderActionBtns(o) {
  var btns = [];
  if (o.status !== 'cancelled') {
    if (o.status === 'confirmed') btns.push('<button class="act-btn" onclick="changeOrderStatus(' + o.id + ',\'delivered\')">🚚 已交貨</button>');
    if (o.status !== 'paid') btns.push('<button class="act-btn" onclick="changeOrderStatus(' + o.id + ',\'paid\')">💰 已付款</button>');
    btns.push('<button class="act-btn" style="color:#e74c3c" onclick="changeOrderStatus(' + o.id + ',\'cancelled\')">❌ 取消</button>');
  }
  return btns.join(' ');
}

function changeOrderStatus(id, status) {
  if (!confirm('確定變更訂單狀態為「' + orderStatusLabel(status) + '」？')) return;
  api('POST', '/api/orders/' + id + '/status', {status: status}).then(function() { loadOrders(); });
}
