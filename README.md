# 空調客戶維護暨報價系統（v2）

以「案件」為中心的空調工程客戶維護系統：客戶 → 服務地址 → 設備系統 → 案件 → 報價（版本 / 快照 / 客戶決定）→ 工單（分派數量）→ 施工照片 → 完工報告 → 收款。FastAPI + SQLite + 無需建置的原生 JS，可本機 + 外網使用。

## 快速開始

```bash
# 首次安裝
setup.bat

# 啟動（port 8001）
start.bat

# 測試
env -u PYTHONPATH .venv/Scripts/python.exe -m pytest tests/ -v
```

- 本機：`http://127.0.0.1:8001`
- 預設帳號：admin / admin123

## 外網

```bash
外網啟動.bat  # Tailscale Funnel → https://node.tail13203e.ts.net:8443
```

### Discord 通知設定（選用）

複製 `webhook.local.ps1.example` 為 `webhook.local.ps1`，填入你的 Discord webhook URL：

```powershell
# webhook.local.ps1
$env:DISCORD_WEBHOOK_URL = "https://discord.com/api/webhooks/你的ID/你的TOKEN"
```

設定後，外網啟動時會自動推播通知到 Discord 頻道。

## 功能模組

| 頁面 | 說明 |
| --- | --- |
| 總覽 | 今日/本週施工、待客戶回覆的報價、待排程、未收款、回訪提醒 |
| 案件與報價 | 案件列表（階段由資料推導）、報價草稿儲存與返回案件、案件頁直接開工／完工、工單機組關聯、收款、照片、歷程 |
| 施工排程 | 週視圖 + 待排程清單 |
| 客戶 / 設備與履歷 | 客戶、多個服務地址、系統（一對一/一對二/多聯式）與機組、共用欄位及工單關聯同步、補關聯已完工工單、汰換與退役、機組履歷與照片 |
| 收款 | 流水帳（訂金/尾款/退款/作廢沖銷），應收來自「目前有效的客戶接受」 |
| 報表與提醒 | 月報、成交率、服務類型貢獻、回訪提醒 |
| 常用項目 | 報價快速帶入的預設值（價格是複製，不連動） |
| 設定與匯入 | 公司/預設值、使用者與角色、客戶 CSV 匯入（先預覽）與匯出 |
| 技師 | 手機優先：只看被指派給自己的工單、不含任何價格；拍照上傳、開工/完工 |
| 列印 | 原分頁預覽報價單（取發出時快照）與完工報告；照片可自訂拖曳排列，支援緊湊列印或保留原排數 |

## 核心規則（修改前請先讀）

1. **只存事實，階段一律推導**：案件階段、報價「已接受/已逾期/被取代」、收款狀態都是讀取時計算，不回寫。
2. **發出後凍結**：`quote_versions.status != 'draft'` 的版本與其明細由 DB trigger 禁止修改（服務層另有檢查）。要改只能建立新版本；客戶接受後要加項目只能開「追加報價單」。
3. **客戶決定是事件**：`decisions` 記錄 `occurred_at`（客戶何時決定）與 `recorded_at`（何時登錄）、管道、是否口頭；可撤銷但不可刪。已有工單/收款時不能直接撤銷。
4. **應收** = 各報價中「目前有效且為接受」的版本之發出快照總額（不重算）。已接受的報價不會逾期。
5. **派工是數量分配**：`work_order_lines.qty` 合計不得超過該報價行的已接受數量，檢查與寫入在同一個 `BEGIN IMMEDIATE` 交易內（取消工單即釋放）。
6. **收款是流水**：不可修改/刪除（trigger），作廢＝寫一筆沖銷；結案前不可有未完成工單，未收齊款、超收、未派完或完工項目未確認須填原因。
7. **金額為整數（元）**；稅別 exclusive/inclusive/exempt；稅率發出時凍結在快照。
8. **權限**：admin / staff（行政報價）/ tech（技師）/ viewer（唯讀）。技師的回應經欄位過濾，不含價格、成本；照片與工單做物件層授權。
9. **照片**：上傳時用 Pillow 解碼 → 去 EXIF/GPS → 重新編碼 JPEG，內容雜湊存放於 `uploads/`（不公開靜態路徑，只能走需登入的 `/api/files/{id}`）；`client_uuid` 讓重送不重複。
10. **預設密碼**：以 `admin123` 登入的帳號會被標記，必須先改密碼才能使用其他 API（`AC_ENFORCE_PW_CHANGE=0` 可關閉，僅限本機測試）；資料庫已有任何帳號時不會再自動建立預設管理員。
11. **冪等**：建立類 API 接受 `Idempotency-Key`；編號（案號/報價號/工單號）在寫入交易內由計數器產生。
12. **機組與工單**：建立工單可沿用報價行的設備關聯，也可指定實際施工機組。關聯以 `work_order_units` 記錄；行政人員可補登已完工／已結案工單的機組，交易內驗證工單項目、地址及既有關聯，維持原狀態與完成紀錄。
13. **空調系統同步**：一對一、一對二、多聯式同系統未退役機組同步修改過的品牌、冷媒、安裝日期、保固日期與備註；位置、樓層、型號、序號及容量各自保存。同系統工單關聯同步，汰換前的工單不自動帶入新機。
14. **完工報告**：案件照片可重複使用其附件並關聯至工單，保留各自分類與說明。報告只選取工單照片，順序和自訂每排 1–4 張儲存於 `completion_report_photos.sort` / `row_no`；費用顯示選用時只呈現已收金額。

## 工單、照片與報告操作

- 案件「工單 / 施工」區塊可直接開工、完工、上傳或選取既有案件照片，以及編輯機組關聯。完工確認仍須勾選實際完成的施工項目。
- 建立工單可勾選施工項目和機組；設備與履歷的「機組資料」內可從同地址已完工工單補關聯，也能從已結案案件的工單進入「機組關聯」。已關聯的施工紀錄會自動顯示在機組履歷。
- 工單的完工報告可選取照片、拖曳調整順序及逐排張數；自訂排列保存後開啟預覽即可看到該排列。列印可選緊湊模式（保留照片對照組、節省紙張）或依編輯排數列印。
- 草稿可先儲存再以「返回案件」離開，也可直接按返回，由編輯器先完成儲存。

更新 `app/` 後需重新啟動 `start.bat` 的後端服務，並重新整理電腦或手機頁面；可透過 `/health` 及 `/openapi.json` 檢查服務與新增路由。若畫面已更新但新操作收到 `Not Found`，請先檢查後端是否已重啟。

## 資料庫與遷移

- 單一 `quote.db`，`schema_meta.version` 記版本；啟動時自動遷移（`app/migrate.py`，冪等、單一交易、`foreign_key_check`）。
- 從 v1 升級時：自動備份為 `quote.db.bak-pre-v2`；客戶（含已封存）完整保留並新增電話正規化欄位；舊報價/訂單/產品改名為 `legacy_*`（原始資料保留），並轉成案件 + 報價 v1 + 常用項目。
- Schema 定義在 `app/schema.py`。
- 既有 v2 資料庫在啟動時會補上 `completion_report_photos.row_no`，既有照片維持原始順序和自動分組模式，無須手動轉檔。

## 目錄

```
app/            api.py(授權/冪等) database.py schema.py migrate.py security.py
  routes/       auth customers cases work files misc
  services/     quotes.py(核心規則) pricing.py(試算) auth.py equipment.py(共用機組與履歷)
static/         index.html login.html css/app.css js/(app api ui photos workorder-units report-photo-layout) js/pages/*
tests/          test_flow(主流程與規則) test_domain(客戶/設備/權限/照片/遷移) test_frontend_assets
```

## 測試

```bash
env -u PYTHONPATH .venv/Scripts/python.exe -m pytest tests/ -v
```

目前測試涵蓋 v2 主流程、設備機組同步、歷史工單補關聯、案件照片關聯、完工報告排版及遷移，以及前端資產與拖曳排列。
