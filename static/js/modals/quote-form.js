/* quote-form.js - 新增/編輯報價單完整表單（混合式客戶輸入 + 自動建立）*/
var FORM_CUSTOMERS = [];
var FORM_PRODUCTS = [];
var FORM_ITEMS = [];  // [{line_no,name,spec,qty,unit,unit_price,price_pct,subtotal}]
var FORM_TAX_RATE = 0.05;
var FORM_TAX_ON = true;  // 含稅開關：true=加稅, false=不含稅
var FORM_EDIT_ID = null;

function showNewQuote() {
  FORM_EDIT_ID = null;
  FORM_ITEMS = [{line_no:1,name:'',spec:'',qty:1,unit:'式',unit_price:0,price_pct:0,subtotal:0}];
  Promise.all([
    api('GET','/api/customers'),
    api('GET','/api/products_services'),
    api('GET','/api/settings'),
  ]).then(function(res) {
    FORM_CUSTOMERS = res[0];
    FORM_PRODUCTS = res[1];
    FORM_TAX_RATE = res[2].tax_rate || 0.05;
    renderQuoteForm(false);
  });
}

function showEditQuote(qid) {
  FORM_EDIT_ID = qid;
  Promise.all([
    api('GET','/api/customers'),
    api('GET','/api/products_services'),
    api('GET','/api/settings'),
    api('GET','/api/quotes/'+qid),
  ]).then(function(res) {
    FORM_CUSTOMERS = res[0];
    FORM_PRODUCTS = res[1];
    FORM_TAX_RATE = res[2].tax_rate || 0.05;
    var q = res[3];
    FORM_TAX_ON = q.tax_rate > 0;  // 根據已有 tax_rate 設定開關
    FORM_ITEMS = q.items.map(function(item,i){
      return {line_no:i+1,name:item.name,spec:item.spec,qty:item.qty,unit:item.unit,unit_price:item.unit_price,price_pct:item.price_pct,subtotal:item.subtotal};
    });
    renderQuoteForm(true, q);
  });
}

function renderQuoteForm(isEdit, q) {
  var today = q ? q.quote_date : new Date().toISOString().slice(0,10);
  var exp = q ? q.expiry_date : new Date(Date.now()+30*86400000).toISOString().slice(0,10);

  // datalist：選已有客戶
  var customerDatalist = '<datalist id="q-customer-list">';
  FORM_CUSTOMERS.forEach(function(c) {
    customerDatalist += '<option value="'+esc(c.name)+'"></option>';
  });
  customerDatalist += '</datalist>';

  var html = '<div class="modal-overlay" id="quoteModal">';
  html += '<div class="modal">';
  html += '<div class="modal-header"><h2>' + (isEdit ? '✏️ 編輯報價單' : '📊 新增報價單') + (isEdit && q ? ' — '+esc(q.quote_no) : '') + '</h2><button class="modal-close" onclick="closeQuoteModal()">✕ 關閉</button></div>';
  html += '<div class="modal-body">';

  // 區塊 1+2 並排
  html += '<div class="q-two-col">';
  html += '<div>';

  // 區塊 1: 客戶資訊
  html += '<div class="q-section"><div class="q-section-head"><span class="q-num">1</span> 客戶資訊</div><div class="q-section-body">';
  html += customerDatalist;
  html += '<div class="q-field"><label>客戶名稱 *</label><input id="q-customer" list="q-customer-list" placeholder="選擇或輸入客戶名稱" onchange="onCustomerChange()"></div>';
  html += '<div class="q-grid" style="margin-top:8px">';
  html += '<div class="q-field"><label>聯絡人 *</label><input id="q-contact"></div>';
  html += '<div class="q-field"><label>聯絡電話 *</label><input id="q-phone"></div>';
  html += '<div class="q-field" style="grid-column:span 2"><label>電子郵件</label><input id="q-email"></div>';
  html += '</div></div></div>';

  // 區塊 2: 報價單資訊
  html += '<div class="q-section"><div class="q-section-head"><span class="q-num">2</span> 報價單資訊</div><div class="q-section-body">';
  html += '<div class="q-grid three">';
  html += '<div class="q-field"><label>報價單號</label><input value="(自動產生)" readonly style="background:#f0f2f5"></div>';
  html += '<div class="q-field"><label>報價單日期 *</label><input type="date" id="q-date" value="'+today+'"></div>';
  html += '<div class="q-field"><label>有效期限 *</label><input type="date" id="q-expiry" value="'+exp+'"></div>';
  html += '</div>';
  html += '<div class="q-field" style="margin-top:8px"><label>專案名稱 *</label><input id="q-project" placeholder="例：○○辦公室空調工程" value="'+esc((q&&q.project_name)||'')+'" required></div>';
  html += '<div class="q-field" style="margin-top:8px"><label>地址 *</label><input id="q-address" placeholder="例：台北市中正區○○路 123 號" value="'+esc((q&&q.address)||'')+'" required></div>';
  html += '</div></div>';

  // 區塊 3: 項目明細
  html += '<div class="q-section"><div class="q-section-head"><span class="q-num">3</span> 項目明細</div><div class="q-section-body">';
  html += '<div style="margin-bottom:8px"><select id="q-product-picker" onchange="addProductToItems()" style="padding:6px;border:1px solid #d1d5db;border-radius:6px;font-size:13px;width:100%">';
  html += '<option value="">— 從產品庫選擇 —</option>';
  FORM_PRODUCTS.forEach(function(p) {
    html += '<option value="'+p.id+'">'+esc(p.name)+' ('+esc(p.unit)+' $'+p.unit_price+')</option>';
  });
  html += '</select></div>';
  html += '<div style="overflow-x:auto"><table class="items-table" id="q-items-table">';
  html += '<thead><tr><th>項次</th><th>項目名稱</th><th>規格描述</th><th>數量</th><th>單位</th><th>單價</th><th>折扣%</th><th>小計</th><th></th></tr></thead>';
  html += '<tbody id="q-items-body"></tbody>';
  html += '</table></div>';
  html += '<button class="btn-add-row" onclick="addEmptyItem()">＋ 新增項目</button>';
  html += '</div></div>';

  // 區塊 4: 備註
  html += '<div class="q-section"><div class="q-section-head"><span class="q-num">4</span> 備註</div><div class="q-section-body">';
  html += '<textarea id="q-remark" rows="3" placeholder="補充說明…">'+esc((q&&q.remark)||'')+'</textarea>';
  html += '</div></div>';

  html += '</div>'; // left col

  // 右側
  html += '<div>';

  // 區塊 5: 報價總覽
  html += '<div class="summary-panel"><div class="q-section-head" style="margin:-16px -16px 12px;border-radius:10px 10px 0 0"><span class="q-num">5</span> 報價總覽</div>';
  html += '<div class="summary-row"><label>小計</label><span id="sum-subtotal">$0</span></div>';
  html += '<div class="summary-row"><label>折扣</label><span id="sum-discount">-$0</span></div>';
  html += '<div class="summary-row"><label>未稅</label><span id="sum-preTax">$0</span></div>';
  html += '<div id="tax-row" class="summary-row"><label>稅金 5%</label><span id="sum-tax">$0</span></div>';
  html += '<div class="summary-row total"><label>總計</label><span id="sum-total">$0</span></div>';
  // 含稅開關
  html += '<div style="margin-top:10px;text-align:center"><button id="tax-toggle" class="act-btn" onclick="toggleTax()" style="width:100%;padding:6px;font-size:12px">🏷️ 含稅 5%：ON</button></div>';
  html += '<div id="sum-donut" style="text-align:center;margin-top:12px"></div>';
  html += '</div>';

  // 區塊 6: 快速操作
  html += '<div class="summary-panel" style="margin-top:12px"><div class="q-section-head" style="margin:-16px -16px 12px;border-radius:10px 10px 0 0"><span class="q-num">6</span> 快速操作</div>';
  html += '<div class="qk-btns">';
  html += '<div class="qk-btn">📄 複製報價單</div>';
  html += '<div class="qk-btn" title="客戶接受報價後，將報價單轉為正式訂單，進入交貨/付款流程">📋 轉換為訂單<br><small style="color:#888">客戶接受後，轉為正式訂單</small></div>';
  html += '<div class="qk-btn">📥 下載 PDF</div>';
  html += '<div class="qk-btn">🔗 分享連結</div>';
  html += '</div></div>';

  html += '</div>'; // right col
  html += '</div>'; // two-col

  // footer legend
  html += '<div class="q-legend">';
  html += '<span><span class="q-num">1</span> 客戶資訊</span>';
  html += '<span><span class="q-num">2</span> 報價單資訊</span>';
  html += '<span><span class="q-num">3</span> 項目明細</span>';
  html += '<span><span class="q-num">4</span> 備註</span>';
  html += '<span><span class="q-num">5</span> 報價總覽</span>';
  html += '<span><span class="q-num">6</span> 快速操作</span>';
  html += '</div>';

  html += '</div>'; // modal-body

  // footer buttons
  html += '<div class="modal-footer">';
  html += '<button class="modal-close" onclick="closeQuoteModal()">取消</button>';
  if (isEdit) {
    html += '<button class="act-btn primary" onclick="updateDraft()">💾 儲存修改</button>';
  } else {
    html += '<button class="act-btn" onclick="saveDraft()">💾 儲存草稿</button>';
    html += '<button class="act-btn primary" onclick="sendNow()">📤 發送報價單</button>';
  }
  html += '</div>';

  html += '</div></div>';

  // append to body
  var div = document.createElement('div');
  div.innerHTML = html;
  document.body.appendChild(div.firstChild);

  // edit 模式預填客戶名稱 + 聯絡資訊
  if (isEdit && q) {
    setTimeout(function() {
      var custInput = document.getElementById('q-customer');
      if (custInput && q.customer_name) custInput.value = q.customer_name;
      var contactInput = document.getElementById('q-contact');
      if (contactInput) contactInput.value = q.contact || '';
      var phoneInput = document.getElementById('q-phone');
      if (phoneInput) phoneInput.value = q.phone || '';
      var emailInput = document.getElementById('q-email');
      if (emailInput) emailInput.value = q.email || '';
      var addrInput = document.getElementById('q-address');
      if (addrInput) addrInput.value = q.address || '';
    }, 50);
  }

  renderItems();
  recalcSummary();
}

function onCustomerChange() {
  var input = document.getElementById('q-customer');
  var val = input.value.trim();
  var c = FORM_CUSTOMERS.find(function(x){return x.name === val;});
  if (c) {
    // 選已有客戶 → 帶入聯絡資訊
    document.getElementById('q-contact').value = c.contact || '';
    document.getElementById('q-phone').value = c.phone || '';
    document.getElementById('q-email').value = c.email || '';
  }
  // 手動輸入時不清空（讓使用者自己填）
}

function addProductToItems() {
  var sel = document.getElementById('q-product-picker');
  var opt = sel.options[sel.selectedIndex];
  if (!opt || !opt.value) return;
  var p = FORM_PRODUCTS.find(function(x){return x.id==opt.value;});
  if (!p) return;
  var sub = Math.round(1 * p.unit_price * 100) / 100;
  FORM_ITEMS.push({line_no:FORM_ITEMS.length+1,name:p.name,spec:p.spec,qty:1,unit:p.unit,unit_price:p.unit_price,price_pct:0,subtotal:sub});
  sel.selectedIndex = 0;
  renderItems();
  recalcSummary();
}

function addEmptyItem() {
  FORM_ITEMS.push({line_no:FORM_ITEMS.length+1,name:'',spec:'',qty:1,unit:'式',unit_price:0,price_pct:0,subtotal:0});
  renderItems();
}

function removeItem(idx) {
  FORM_ITEMS.splice(idx, 1);
  FORM_ITEMS.forEach(function(item,i){item.line_no=i+1;});
  renderItems();
  recalcSummary();
}

function onItemChange(idx, field, val) {
  var item = FORM_ITEMS[idx];
  if (field==='qty'||field==='unit_price'||field==='price_pct') {
    item[field] = parseFloat(val)||0;
  } else {
    item[field] = val;
  }
  // recalc line subtotal
  item.subtotal = Math.round(item.qty * item.unit_price * ((item.price_pct > 0 ? item.price_pct : 100)/100) * 100) / 100;
  document.getElementById('line-sub-'+idx).textContent = '$' + item.subtotal.toLocaleString();
  recalcSummary();
}

function renderItems() {
  var tbody = document.getElementById('q-items-body');
  var html = '';
  FORM_ITEMS.forEach(function(item, i) {
    // 防禦性重算
    item.subtotal = Math.round(item.qty * item.unit_price * ((item.price_pct > 0 ? item.price_pct : 100)/100) * 100) / 100;
    html += '<tr>';
    html += '<td style="text-align:center">'+(i+1)+'</td>';
    html += '<td><input class="name-col" value="'+esc(item.name)+'" onchange="onItemChange('+i+',\'name\',this.value)"></td>';
    html += '<td><input class="spec-col" value="'+esc(item.spec)+'" onchange="onItemChange('+i+',\'spec\',this.value)"></td>';
    html += '<td><input type="number" value="'+item.qty+'" min="0" step="1" onchange="onItemChange('+i+',\'qty\',this.value)"></td>';
    html += '<td><input value="'+esc(item.unit)+'" style="width:50px" onchange="onItemChange('+i+',\'unit\',this.value)"></td>';
    html += '<td><input type="number" value="'+item.unit_price+'" min="0" step="1" onchange="onItemChange('+i+',\'unit_price\',this.value)"></td>';
    html += '<td><input type="number" value="'+item.price_pct+'" min="0" max="100" step="1" onchange="onItemChange('+i+',\'price_pct\',this.value)"></td>';
    html += '<td class="subtotal-cell" id="line-sub-'+i+'">$'+item.subtotal.toLocaleString()+'</td>';
    html += '<td><button class="btn-del-row" onclick="removeItem('+i+')">✕</button></td>';
    html += '</tr>';
  });
  tbody.innerHTML = html;
}

function recalcSummary() {
  var subtotal = 0;
  FORM_ITEMS.forEach(function(item) { subtotal += item.subtotal; });
  subtotal = Math.round(subtotal*100)/100;
  var afterTax = subtotal;
  var tax = FORM_TAX_ON ? Math.round(afterTax * FORM_TAX_RATE * 100)/100 : 0;
  var total = Math.round((afterTax + tax)*100)/100;
  document.getElementById('sum-subtotal').textContent = '$' + subtotal.toLocaleString();
  document.getElementById('sum-discount').textContent = '-$0';
  document.getElementById('sum-preTax').textContent = '$' + afterTax.toLocaleString();
  document.getElementById('sum-tax').textContent = '$' + tax.toLocaleString();
  document.getElementById('sum-total').textContent = '$' + total.toLocaleString();
  // 含稅開關 UI
  var taxRow = document.getElementById('tax-row');
  var toggleBtn = document.getElementById('tax-toggle');
  if (taxRow) taxRow.style.display = FORM_TAX_ON ? '' : 'none';
  if (toggleBtn) toggleBtn.textContent = FORM_TAX_ON ? '🏷️ 含稅 5%：ON' : '🏷️ 含稅：OFF（不含稅）';
  renderDonut(subtotal, tax);
}

function toggleTax() {
  FORM_TAX_ON = !FORM_TAX_ON;
  recalcSummary();
}

function renderDonut(sub, tax) {
  var total = sub+tax;
  if (total<=0) { document.getElementById('sum-donut').innerHTML=''; return; }
  var pct = Math.round(sub/total*100);
  var size=80, r=34, c=2*Math.PI*r;
  var svg = '<svg width="'+size+'" height="'+size+'" viewBox="0 0 '+size+' '+size+'">';
  svg += '<circle cx="'+(size/2)+'" cy="'+(size/2)+'" r="'+r+'" fill="none" stroke="#e8ecf0" stroke-width="8"/>';
  svg += '<circle cx="'+(size/2)+'" cy="'+(size/2)+'" r="'+r+'" fill="none" stroke="#1e3a5f" stroke-width="8" stroke-dasharray="'+(c*pct/100)+' '+c+'" stroke-dashoffset="'+(c/4)+'" transform="rotate(-90 '+(size/2)+' '+(size/2)+')"/>';
  svg += '<text x="'+(size/2)+'" y="'+(size/2+5)+'" text-anchor="middle" font-size="14" font-weight="700" fill="#1e3a5f">'+pct+'%</text>';
  svg += '</svg>';
  document.getElementById('sum-donut').innerHTML = '<div style="font-size:12px;color:#888;margin-bottom:4px">未稅佔比</div>'+svg;
}

function closeQuoteModal() {
  var m = document.getElementById('quoteModal');
  if (m) m.remove();
}

function _gatherForm() {
  var customerName = document.getElementById('q-customer').value.trim();
  if (!customerName) { alert('請填寫客戶名稱'); return null; }

  var contact = document.getElementById('q-contact').value.trim();
  var phone = document.getElementById('q-phone').value.trim();
  if (!contact) { alert('聯絡人為必填'); return null; }
  if (!phone) { alert('聯絡電話為必填'); return null; }

  var date = document.getElementById('q-date').value;
  var expiry = document.getElementById('q-expiry').value;
  if (!date || !expiry) { alert('請填寫日期'); return null; }

  var projectName = document.getElementById('q-project').value.trim();
  if (!projectName) { alert('專案名稱為必填'); return null; }

  var validItems = FORM_ITEMS.filter(function(i){return i.name.trim()!=='';});
  if (validItems.length===0) { alert('至少需要一個項目'); return null; }

  var matched = FORM_CUSTOMERS.find(function(x){return x.name === customerName;});

  return {
    _customerName: customerName,
    _isNewCustomer: !matched,
    _contact: contact,
    _phone: phone,
    _email: document.getElementById('q-email').value.trim(),
    _address: document.getElementById('q-address').value.trim(),
    quote_date: date,
    expiry_date: expiry,
    project_name: projectName,
    address: document.getElementById('q-address').value.trim(),
    tax_rate: FORM_TAX_ON ? -1 : 0,  // OFF=0%稅, ON=-1(用設定值)
    remark: document.getElementById('q-remark').value,
    items: validItems.map(function(item,i){
      return {line_no:i+1,name:item.name,spec:item.spec,qty:item.qty,unit:item.unit,unit_price:item.unit_price,price_pct:item.price_pct};
    }),
  };
}

function _submitQuote(data, method, url, onSuccess) {
  var promise;
  if (data._isNewCustomer) {
    // 新客戶：先建立客戶
    promise = api('POST', '/api/customers', {
      name: data._customerName,
      contact: data._contact,
      phone: data._phone,
      email: data._email,
      address: data._address || '',
    }).then(function(result) {
      data.customer_id = result.id;
      delete data._customerName; delete data._isNewCustomer;
      delete data._contact; delete data._phone; delete data._email; delete data._address;
      return api(method, url, data);
    });
  } else {
    var matched = FORM_CUSTOMERS.find(function(x){return x.name === data._customerName;});
    data.customer_id = matched.id;
    delete data._customerName; delete data._isNewCustomer;
    delete data._contact; delete data._phone; delete data._email; delete data._address;
    promise = api(method, url, data);
  }
  return promise.then(onSuccess).catch(function(e) { alert('儲存失敗：' + e.message); });
}

function saveDraft() {
  var data = _gatherForm();
  if (!data) return;
  _submitQuote(data, 'POST', '/api/quotes', function(d) {
    closeQuoteModal();
    alert('草稿已儲存：'+d.quote_no);
    loadQuotes();
  });
}

function sendNow() {
  var data = _gatherForm();
  if (!data) return;
  _submitQuote(data, 'POST', '/api/quotes', function(d) {
    return api('POST', '/api/quotes/'+d.id+'/send');
  }).then(function() {
    closeQuoteModal();
    alert('報價單已發送！');
    loadQuotes();
  }).catch(function(e) { alert('發送失敗：'+e.message); });
}

function updateDraft() {
  var data = _gatherForm();
  if (!data) return;
  _submitQuote(data, 'PATCH', '/api/quotes/'+FORM_EDIT_ID, function() {
    closeQuoteModal();
    alert('報價單已更新！');
    loadQuotes();
  });
}
