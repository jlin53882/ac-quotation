/* app.js - sidebar + 報價列表 + 狀態流操作 + 客戶/產品頁 */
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
      else if (currentTab === 'customers') loadCustomers();
      else if (currentTab === 'products') loadProducts();
      else if (currentTab === 'orders') loadOrders();
      else if (currentTab === 'dashboard') loadDashboard();
      else if (currentTab === 'report') loadReport();
      else if (currentTab === 'settings') loadSettings();
    };
  });
}

// ==================== 報價單 ====================

function loadQuotes() {
  api('GET', '/api/quotes?status=' + currentTab).then(function(data) {
    ALL_QUOTES = data;
    renderQuotesList();
  });
}

function renderQuotesList() {
  var tabs = ['all','draft','sent','accepted','rejected','expired'];
  var tabLabels = {all:'所有',draft:'📝 草稿',sent:'📤 已發送',accepted:'✅ 已接受',rejected:'❌ 已拒絕',expired:'⏰ 已失效'};
  var html = '<div class="top-bar"><h2>報價單管理</h2>';
  html += '<div class="top-actions">';
  html += '<button class="btn-new" onclick="showNewQuote()">＋ 新增報價單</button>';
  html += '<button class="act-btn" onclick="exportQuotes()">📥 匯出 Excel</button>';
  html += '</div></div>';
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
  btns.push('<button class="act-btn" onclick="showQuoteDetail(' + q.id + ')">📋 查看</button>');
  if (q.status === 'draft') {
    btns.push('<button class="act-btn" onclick="showEditQuote(' + q.id + ')">✏️ 編輯</button>');
    btns.push('<button class="act-btn primary" onclick="sendQuote(' + q.id + ')">📤 發送</button>');
  } else if (q.status === 'sent') {
    btns.push('<button class="act-btn" onclick="revertQuote(' + q.id + ')">↩️ 退回編輯</button>');
    btns.push('<button class="act-btn" style="color:#27ae60" onclick="acceptQuote(' + q.id + ')">✅ 接受</button>');
    btns.push('<button class="act-btn" style="color:#e74c3c" onclick="rejectQuote(' + q.id + ')">❌ 拒絕</button>');
  } else if (q.status === 'accepted') {
    btns.push('<button class="act-btn primary" onclick="convertQuote(' + q.id + ')">📋 轉訂單</button>');
  }
  btns.push('<button class="act-btn" onclick="copyQuote(' + q.id + ')">📄 複製</button>');
  btns.push('<button class="act-btn" style="color:#e74c3c" onclick="deleteQuote(' + q.id + ')">🗑 刪除</button>');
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
function revertQuote(id) {
  if (!confirm('確定退回編輯？報價單將回到草稿狀態。')) return;
  api('POST', '/api/quotes/' + id + '/revert').then(function() { loadQuotes(); })
    .catch(function(e) { alert('退回失敗：' + (e.detail || e.message)); });
}

function deleteQuote(id) {
  if (!confirm('確定刪除此草稿？')) return;
  api('DELETE', '/api/quotes/' + id).then(function() { loadQuotes(); });
}

// showNewQuote 由 quote-form.js 覆蓋定義（後載入）

function exportQuotes() {
  var token = localStorage.getItem('qte_token');
  fetch('/api/export/quotes', {headers: {'Authorization': 'Bearer ' + token}})
    .then(function(r) {
      if (!r.ok) throw new Error('匯出失敗');
      return r.blob();
    })
    .then(function(blob) {
      var url = URL.createObjectURL(blob);
      var a = document.createElement('a');
      a.href = url; a.download = '報價單匯出.xlsx'; a.click();
      URL.revokeObjectURL(url);
    })
    .catch(function(e) { alert('匯出失敗：' + e.message); });
}

// ==================== 客戶管理 ====================

function loadCustomers() {
  api('GET', '/api/customers').then(function(data) {
    renderCustomersList(data);
  });
}

function renderCustomersList(customers) {
  var html = '<div class="top-bar"><h2>👥 客戶管理</h2><button class="btn-new" onclick="showNewCustomer()">＋ 新增客戶</button></div>';
  if (customers.length === 0) {
    html += '<p style="color:#888;padding:20px;">尚無客戶</p>';
  } else {
    html += '<div class="quote-table-wrap"><table class="quote-table"><thead><tr><th>客戶名稱</th><th>聯絡人</th><th>電話</th><th>Email</th><th>地址</th><th>操作</th></tr></thead><tbody>';
    customers.forEach(function(c) {
      html += '<tr>';
      html += '<td><strong>' + esc(c.name) + '</strong></td>';
      html += '<td>' + esc(c.contact || '-') + '</td>';
      html += '<td>' + esc(c.phone || '-') + '</td>';
      html += '<td>' + esc(c.email || '-') + '</td>';
      html += '<td>' + esc(c.address || '-') + '</td>';
      html += '<td><button class="act-btn" onclick="editCustomer(' + c.id + ')">✏️ 編輯</button> <button class="act-btn" style="color:#e74c3c" onclick="deleteCustomer(' + c.id + ')">🗑 刪除</button></td>';
      html += '</tr>';
    });
    html += '</tbody></table></div>';
  }
  document.getElementById('mainContent').innerHTML = html;
}

function showNewCustomer() {
  var html = '<div class="modal-overlay" id="custModal" onclick="if(event.target===this)closeCustModal()">';
  html += '<div class="modal"><div class="modal-header"><h3>新增客戶</h3><span class="modal-close" onclick="closeCustModal()">✕</span></div>';
  html += '<div class="modal-body">';
  html += '<div class="q-grid">';
  html += '<div class="q-field"><label>名稱 *</label><input id="c-name" required></div>';
  html += '<div class="q-field"><label>聯絡人</label><input id="c-contact"></div>';
  html += '<div class="q-field"><label>電話</label><input id="c-phone"></div>';
  html += '<div class="q-field"><label>Email</label><input id="c-email"></div>';
  html += '<div class="q-field"><label>地址</label><input id="c-address"></div>';
  html += '</div></div>';
  html += '<div class="modal-footer"><button class="act-btn" onclick="closeCustModal()">取消</button> <button class="btn-new" onclick="saveCustomer()">儲存</button></div>';
  html += '</div></div>';
  document.body.insertAdjacentHTML('beforeend', html);
}

function editCustomer(id) {
  api('GET', '/api/customers/' + id).then(function(c) {
    var html = '<div class="modal-overlay" id="custModal" onclick="if(event.target===this)closeCustModal()">';
    html += '<div class="modal"><div class="modal-header"><h3>編輯客戶</h3><span class="modal-close" onclick="closeCustModal()">✕</span></div>';
    html += '<div class="modal-body">';
    html += '<input type="hidden" id="c-id" value="' + c.id + '">';
    html += '<div class="q-grid">';
    html += '<div class="q-field"><label>名稱 *</label><input id="c-name" value="' + esc(c.name) + '" required></div>';
    html += '<div class="q-field"><label>聯絡人</label><input id="c-contact" value="' + esc(c.contact || '') + '"></div>';
    html += '<div class="q-field"><label>電話</label><input id="c-phone" value="' + esc(c.phone || '') + '"></div>';
    html += '<div class="q-field"><label>Email</label><input id="c-email" value="' + esc(c.email || '') + '"></div>';
    html += '<div class="q-field"><label>地址</label><input id="c-address" value="' + esc(c.address || '') + '"></div>';
    html += '</div></div>';
    html += '<div class="modal-footer"><button class="act-btn" onclick="closeCustModal()">取消</button> <button class="btn-new" onclick="saveCustomer()">儲存</button></div>';
    html += '</div></div>';
    document.body.insertAdjacentHTML('beforeend', html);
  });
}

function saveCustomer() {
  var idEl = document.getElementById('c-id');
  var data = {
    name: document.getElementById('c-name').value.trim(),
    contact: document.getElementById('c-contact').value.trim(),
    phone: document.getElementById('c-phone').value.trim(),
    email: document.getElementById('c-email').value.trim(),
    address: document.getElementById('c-address').value.trim(),
  };
  if (!data.name) { alert('請填寫客戶名稱'); return; }
  var p;
  if (idEl) {
    p = api('PATCH', '/api/customers/' + idEl.value, data);
  } else {
    p = api('POST', '/api/customers', data);
  }
  p.then(function() { closeCustModal(); loadCustomers(); })
   .catch(function(e) { alert('儲存失敗：' + e.message); });
}

function deleteCustomer(id) {
  Promise.all([
    api('GET', '/api/customers'),
    api('GET', '/api/quotes'),
    api('GET', '/api/orders'),
  ]).then(function(res) {
    var cust = res[0].find(function(c) { return c.id === id; });
    var qCnt = res[1].filter(function(q) { return q.customer_id === id; }).length;
    var oCnt = res[2].filter(function(o) { return o.customer_id === id; }).length;
    var msg = '確定刪除此客戶「' + (cust ? cust.name : '') + '」？';
    if (qCnt > 0 || oCnt > 0) {
      msg += '\n\n⚠️ 此客戶有 ' + qCnt + ' 張報價單、' + oCnt + ' 張訂單，\n確定連同關聯資料一起刪除？';
    }
    if (!confirm(msg)) return;
    api('DELETE', '/api/customers/' + id).then(function() { loadCustomers(); })
      .catch(function(e) { alert('刪除失敗：' + (e.detail || e.message)); });
  });
}

function closeCustModal() {
  var m = document.getElementById('custModal');
  if (m) m.remove();
}

// ==================== 產品/服務 ====================

function loadProducts() {
  api('GET', '/api/products_services').then(function(data) {
    renderProductsList(data);
  });
}

function renderProductsList(products) {
  var html = '<div class="top-bar"><h2>📦 產品/服務</h2><button class="btn-new" onclick="showNewProduct()">＋ 新增產品</button></div>';
  if (products.length === 0) {
    html += '<p style="color:#888;padding:20px;">尚無產品</p>';
  } else {
    html += '<div class="quote-table-wrap"><table class="quote-table"><thead><tr><th>名稱</th><th>規格</th><th>單位</th><th>單價</th><th>分類</th><th>操作</th></tr></thead><tbody>';
    products.forEach(function(p) {
      html += '<tr>';
      html += '<td><strong>' + esc(p.name) + '</strong></td>';
      html += '<td>' + esc(p.spec || '-') + '</td>';
      html += '<td>' + esc(p.unit || '-') + '</td>';
      html += '<td>' + formatMoney(p.unit_price) + '</td>';
      html += '<td>' + esc(p.category || '-') + '</td>';
      html += '<td><button class="act-btn" onclick="editProduct(' + p.id + ')">✏️</button> <button class="act-btn" style="color:#e74c3c" onclick="deleteProduct(' + p.id + ')">🗑</button></td>';
      html += '</tr>';
    });
    html += '</tbody></table></div>';
  }
  document.getElementById('mainContent').innerHTML = html;
}

function _buildCategoryDatalist() {
  // 移除舊的（避免重複 id）
  var old = document.getElementById('p-category-list');
  if (old) old.remove();
  api('GET', '/api/product_categories').then(function(cats) {
    var dl = document.createElement('datalist');
    dl.id = 'p-category-list';
    cats.forEach(function(c) {
      var opt = document.createElement('option');
      opt.value = c.name;
      dl.appendChild(opt);
    });
    document.body.appendChild(dl);
  });
}

function showNewProduct() {
  _buildCategoryDatalist();
  var html = '<div class="modal-overlay" id="prodModal" onclick="if(event.target===this)closeProdModal()">';
  html += '<div class="modal"><div class="modal-header"><h3>新增產品/服務</h3><span class="modal-close" onclick="closeProdModal()">✕</span></div>';
  html += '<div class="modal-body">';
  html += '<div class="q-grid">';
  html += '<div class="q-field"><label>名稱 *</label><input id="p-name" required></div>';
  html += '<div class="q-field"><label>規格</label><input id="p-spec"></div>';
  html += '<div class="q-field"><label>單位</label><input id="p-unit" value="式"></div>';
  html += '<div class="q-field"><label>單價</label><input id="p-price" type="number" value="0"></div>';
  html += '<div class="q-field"><label>分類</label><input id="p-category" list="p-category-list" placeholder="選擇或輸入分類"></div>';
  html += '</div></div>';
  html += '<div class="modal-footer"><button class="act-btn" onclick="closeProdModal()">取消</button> <button class="btn-new" onclick="saveProduct()">儲存</button></div>';
  html += '</div></div>';
  document.body.insertAdjacentHTML('beforeend', html);
}

function editProduct(id) {
  _buildCategoryDatalist();
  api('GET', '/api/products_services').then(function(list) {
    var p = list.find(function(x){return x.id===id;});
    if (!p) return;
    var html = '<div class="modal-overlay" id="prodModal" onclick="if(event.target===this)closeProdModal()">';
    html += '<div class="modal"><div class="modal-header"><h3>編輯產品</h3><span class="modal-close" onclick="closeProdModal()">✕</span></div>';
    html += '<div class="modal-body">';
    html += '<input type="hidden" id="p-id" value="' + p.id + '">';
    html += '<div class="q-grid">';
    html += '<div class="q-field"><label>名稱 *</label><input id="p-name" value="' + esc(p.name) + '" required></div>';
    html += '<div class="q-field"><label>規格</label><input id="p-spec" value="' + esc(p.spec || '') + '"></div>';
    html += '<div class="q-field"><label>單位</label><input id="p-unit" value="' + esc(p.unit || '式') + '"></div>';
    html += '<div class="q-field"><label>單價</label><input id="p-price" type="number" value="' + (p.unit_price||0) + '"></div>';
    html += '<div class="q-field"><label>分類</label><input id="p-category" list="p-category-list" value="' + esc(p.category || '') + '" placeholder="選擇或輸入分類"></div>';
    html += '</div></div>';
    html += '<div class="modal-footer"><button class="act-btn" onclick="closeProdModal()">取消</button> <button class="btn-new" onclick="saveProduct()">儲存</button></div>';
    html += '</div></div>';
    document.body.insertAdjacentHTML('beforeend', html);
  });
}

function saveProduct() {
  var idEl = document.getElementById('p-id');
  var catName = document.getElementById('p-category').value.trim();
  var data = {
    name: document.getElementById('p-name').value.trim(),
    spec: document.getElementById('p-spec').value.trim(),
    unit: document.getElementById('p-unit').value.trim() || '式',
    unit_price: parseFloat(document.getElementById('p-price').value) || 0,
    category: catName,
  };
  if (!data.name) { alert('請填寫產品名稱'); return; }

  // 若分類名稱不在現有列表中，自動建立
  var catPromise = Promise.resolve();
  if (catName) {
    catPromise = api('GET', '/api/product_categories').then(function(cats) {
      var exists = cats.some(function(c) { return c.name === catName; });
      if (!exists) {
        return api('POST', '/api/product_categories', {name: catName, sort_order: 99})
          .catch(function() { /* viewer 無權建分類，跳過 */ });
      }
    });
  }

  catPromise.then(function() {
    var p;
    if (idEl) {
      p = api('PATCH', '/api/products_services/' + idEl.value, data);
    } else {
      p = api('POST', '/api/products_services', data);
    }
    p.then(function() { closeProdModal(); loadProducts(); })
     .catch(function(e) { alert('儲存失敗：' + e.message); });
  });
}

function deleteProduct(id) {
  if (!confirm('確定刪除此產品？')) return;
  api('DELETE', '/api/products_services/' + id).then(function() { loadProducts(); })
    .catch(function(e) { alert('刪除失敗：' + (e.detail || e.message)); });
}

function closeProdModal() {
  var m = document.getElementById('prodModal');
  if (m) m.remove();
}

// ==================== 查看詳情 Modal ====================

function showQuoteDetail(qid) {
  api('GET', '/api/quotes/' + qid).then(function(q) {
    var stMap = {draft:'📝 草稿',sent:'📤 已發送',accepted:'✅ 已接受',rejected:'❌ 已拒絕',expired:'⏰ 已失效',converted:'已轉訂單'};
    var stLabel = stMap[q.status] || q.status;
    var stCls = 'st-' + q.status;
    var html = '<div class="modal-overlay" id="detailModal" onclick="if(event.target===this)closeDetailModal()">';
    html += '<div class="modal">';
    html += '<div class="modal-header"><h2>📋 ' + esc(q.quote_no) + '</h2><button class="modal-close" onclick="closeDetailModal()">✕ 關閉</button></div>';
    html += '<div class="modal-body">';
    // 基本資訊
    html += '<div class="q-grid" style="margin-bottom:16px">';
    html += '<div class="q-field"><label>狀態</label><span class="st-badge ' + stCls + '">' + stLabel + '</span></div>';
    html += '<div class="q-field"><label>客戶</label><div>' + esc(q.customer_name || '-') + '</div></div>';
    html += '<div class="q-field"><label>聯絡人</label><div>' + esc(q.contact || '-') + '</div></div>';
    html += '<div class="q-field"><label>聯絡電話</label><div>' + esc(q.phone || '-') + '</div></div>';
    html += '<div class="q-field" style="grid-column:span 2"><label>電子郵件</label><div>' + esc(q.email || '-') + '</div></div>';
    html += '</div>';
    html += '<div class="q-grid three" style="margin-bottom:16px">';
    html += '<div class="q-field"><label>報價日期</label><div>' + esc(q.quote_date) + '</div></div>';
    html += '<div class="q-field"><label>有效期限</label><div>' + esc(q.expiry_date) + '</div></div>';
    html += '<div class="q-field"><label>建立者</label><div>' + (q.created_by || '-') + '</div></div>';
    html += '</div>';
    html += '<div class="q-grid" style="margin-bottom:16px">';
    html += '<div class="q-field" style="grid-column:span 2"><label>專案名稱</label><div>' + esc(q.project_name || '-') + '</div></div>';
    html += '<div class="q-field" style="grid-column:span 2"><label>地址</label><div>' + esc(q.address || '-') + '</div></div>';
    html += '</div>';
    // 項目明細
    if (q.items && q.items.length > 0) {
      html += '<div style="margin-bottom:16px"><h3 style="font-size:14px;margin-bottom:8px;color:#555">項目明細</h3>';
      html += '<table class="quote-table"><thead><tr><th>項次</th><th>項目名稱</th><th>規格</th><th>數量</th><th>單位</th><th>單價</th><th>折扣%</th><th>小計</th></tr></thead><tbody>';
      q.items.forEach(function(item) {
        html += '<tr>';
        html += '<td style="text-align:center">' + item.line_no + '</td>';
        html += '<td>' + esc(item.name) + '</td>';
        html += '<td>' + esc(item.spec || '-') + '</td>';
        html += '<td style="text-align:right">' + item.qty + '</td>';
        html += '<td>' + esc(item.unit) + '</td>';
        html += '<td style="text-align:right">' + formatMoney(item.unit_price) + '</td>';
        html += '<td style="text-align:right">' + item.price_pct + '%</td>';
        html += '<td style="text-align:right;font-weight:600">' + formatMoney(item.subtotal) + '</td>';
        html += '</tr>';
      });
      html += '</tbody></table></div>';
    }
    // 總覽
    html += '<div class="summary-panel">';
    html += '<div class="summary-row"><label>小計</label><span>' + formatMoney(q.subtotal) + '</span></div>';
    if (q.discount_amount > 0) html += '<div class="summary-row"><label>折扣</label><span>-' + formatMoney(q.discount_amount) + '</span></div>';
    html += '<div class="summary-row"><label>未稅</label><span>' + formatMoney(q.pre_tax) + '</span></div>';
    if (q.tax > 0) html += '<div class="summary-row"><label>稅金 (' + ((q.tax_rate||0.05)*100) + '%)</label><span>' + formatMoney(q.tax) + '</span></div>';
    html += '<div class="summary-row total"><label>總計</label><span>' + formatMoney(q.total) + '</span></div>';
    html += '</div>';
    // 備註
    if (q.remark) {
      html += '<div style="margin-top:16px"><h3 style="font-size:14px;margin-bottom:4px;color:#555">備註</h3><p style="color:#666;font-size:13px;white-space:pre-wrap">' + esc(q.remark) + '</p></div>';
    }
    html += '</div>';
    html += '<div class="modal-footer">';
    html += '<button class="act-btn" onclick="closeDetailModal()">關閉</button>';
    html += '</div>';
    html += '</div></div>';
    document.body.insertAdjacentHTML('beforeend', html);
  });
}

function showOrderDetail(oid) {
  api('GET', '/api/orders/' + oid).then(function(o) {
    var stMap = {confirmed:'✅ 已確認',delivered:'🚚 已交貨',paid:'💰 已付款',cancelled:'❌ 已取消'};
    var stLabel = stMap[o.status] || o.status;
    var stCls = 'st-' + o.status;
    var html = '<div class="modal-overlay" id="detailModal" onclick="if(event.target===this)closeDetailModal()">';
    html += '<div class="modal">';
    html += '<div class="modal-header"><h2>📋 ' + esc(o.order_no) + '</h2><button class="modal-close" onclick="closeDetailModal()">✕ 關閉</button></div>';
    html += '<div class="modal-body">';
    // 基本資訊
    html += '<div class="q-grid" style="margin-bottom:16px">';
    html += '<div class="q-field"><label>狀態</label><span class="st-badge ' + stCls + '">' + stLabel + '</span></div>';
    html += '<div class="q-field"><label>客戶</label><div>' + esc(o.customer_name || '-') + '</div></div>';
    html += '<div class="q-field"><label>訂單日期</label><div>' + esc(o.order_date) + '</div></div>';
    html += '<div class="q-field"><label>來源報價</label><div>' + esc(o.quote_no || '-') + '</div></div>';
    html += '</div>';
    // 項目明細
    if (o.items && o.items.length > 0) {
      html += '<div style="margin-bottom:16px"><h3 style="font-size:14px;margin-bottom:8px;color:#555">訂單明細</h3>';
      html += '<table class="quote-table"><thead><tr><th>項次</th><th>項目名稱</th><th>規格</th><th>數量</th><th>單位</th><th>單價</th><th>小計</th></tr></thead><tbody>';
      o.items.forEach(function(item) {
        html += '<tr>';
        html += '<td style="text-align:center">' + item.line_no + '</td>';
        html += '<td>' + esc(item.name) + '</td>';
        html += '<td>' + esc(item.spec || '-') + '</td>';
        html += '<td style="text-align:right">' + item.qty + '</td>';
        html += '<td>' + esc(item.unit) + '</td>';
        html += '<td style="text-align:right">' + formatMoney(item.unit_price) + '</td>';
        html += '<td style="text-align:right;font-weight:600">' + formatMoney(item.subtotal) + '</td>';
        html += '</tr>';
      });
      html += '</tbody></table></div>';
    }
    // 總覽
    html += '<div class="summary-panel">';
    html += '<div class="summary-row total"><label>總計</label><span>' + formatMoney(o.total) + '</span></div>';
    html += '</div>';
    // 備註
    if (o.remark) {
      html += '<div style="margin-top:16px"><h3 style="font-size:14px;margin-bottom:4px;color:#555">備註</h3><p style="color:#666;font-size:13px;white-space:pre-wrap">' + esc(o.remark) + '</p></div>';
    }
    html += '</div>';
    html += '<div class="modal-footer">';
    html += '<button class="act-btn" onclick="closeDetailModal()">關閉</button>';
    html += '</div>';
    html += '</div></div>';
    document.body.insertAdjacentHTML('beforeend', html);
  });
}

function closeDetailModal() {
  var m = document.getElementById('detailModal');
  if (m) m.remove();
}

// ==================== 訂單頁 ====================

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
  btns.push('<button class="act-btn" onclick="showOrderDetail(' + o.id + ')">📋 查看</button>');
  if (o.status !== 'cancelled') {
    if (o.status === 'confirmed') btns.push('<button class="act-btn" onclick="changeOrderStatus(' + o.id + ',\'delivered\')">🚚 已交貨</button>');
    if (o.status !== 'paid') btns.push('<button class="act-btn" onclick="changeOrderStatus(' + o.id + ',\'paid\')">💰 已付款</button>');
    btns.push('<button class="act-btn" style="color:#e74c3c" onclick="changeOrderStatus(' + o.id + ',\'cancelled\')">❌ 取消</button>');
  }
  btns.push('<button class="act-btn" style="color:#e74c3c" onclick="deleteOrder(' + o.id + ')">🗑 刪除</button>');
  return btns.join(' ');
}

function deleteOrder(id) {
  if (!confirm('確定刪除此訂單？')) return;
  api('DELETE', '/api/orders/' + id).then(function() { loadOrders(); });
}

function changeOrderStatus(id, status) {
  if (!confirm('確定變更訂單狀態為「' + orderStatusLabel(status) + '」？')) return;
  api('POST', '/api/orders/' + id + '/status', {status: status}).then(function() { loadOrders(); });
}

// init
buildSidebar();
loadQuotes();
