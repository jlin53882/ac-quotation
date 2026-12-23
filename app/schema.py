# -*- coding: utf-8 -*-
"""
資料表結構（schema v2）
=======================
客戶 → 服務地址 → 設備系統/設備 → 案件 → 報價（版本/明細/決定）→ 工單 → 照片 → 收款。

設計重點：
- 只存「事實/里程碑」，案件階段、報價是否已接受、應收、收款狀態一律推導。
- 已發出（issued/withdrawn）的報價版本與其明細由 trigger 鎖死，服務層另有一道檢查。
- 金額一律整數（元）；未定價 = NULL，免費/包含於 = 明確的 price_state。
"""

SCHEMA_VERSION = 2

# 會員/設定等 v1 就存在的表；全新資料庫也從這裡建立。
BASE_DDL = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT 'staff',
    must_change_pw INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    last_login_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token TEXT UNIQUE NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    contact TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    email TEXT DEFAULT '',
    address TEXT DEFAULT '',
    is_deleted INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

# v2 新表
V2_DDL = """
CREATE TABLE IF NOT EXISTS counters (
    name TEXT PRIMARY KEY,
    value INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS addresses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    label TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL,
    access_note TEXT NOT NULL DEFAULT '',
    contact_name TEXT NOT NULL DEFAULT '',
    contact_phone TEXT NOT NULL DEFAULT '',
    archived INTEGER NOT NULL DEFAULT 0,
    legacy_customer_id INTEGER UNIQUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_addresses_customer ON addresses(customer_id);

CREATE TABLE IF NOT EXISTS systems (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    address_id INTEGER NOT NULL REFERENCES addresses(id),
    name TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'one_to_one' CHECK (kind IN ('one_to_one','one_to_two','multi')),
    notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','retired')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_systems_address ON systems(address_id);

CREATE TABLE IF NOT EXISTS units (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    address_id INTEGER NOT NULL REFERENCES addresses(id),
    system_id INTEGER REFERENCES systems(id),
    unit_type TEXT NOT NULL CHECK (unit_type IN ('indoor','outdoor','standalone')),
    location TEXT NOT NULL DEFAULT '',
    floor TEXT NOT NULL DEFAULT '',
    brand TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    serial TEXT NOT NULL DEFAULT '',
    refrigerant TEXT NOT NULL DEFAULT '',
    capacity TEXT NOT NULL DEFAULT '',
    installed_on TEXT NOT NULL DEFAULT '',
    warranty_until TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive','retired','unverified')),
    replaced_by_unit_id INTEGER REFERENCES units(id),
    retired_at TEXT,
    retire_reason TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CHECK ((unit_type = 'standalone' AND system_id IS NULL) OR (unit_type <> 'standalone' AND system_id IS NOT NULL)),
    CHECK (replaced_by_unit_id IS NULL OR replaced_by_unit_id <> id)
);
CREATE INDEX IF NOT EXISTS ix_units_address ON units(address_id);
CREATE INDEX IF NOT EXISTS ix_units_system ON units(system_id);

CREATE TABLE IF NOT EXISTS cases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_no TEXT NOT NULL UNIQUE,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    address_id INTEGER NOT NULL REFERENCES addresses(id),
    service_type TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    internal_note TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed','cancelled')),
    cancel_reason TEXT NOT NULL DEFAULT '',
    owner_id INTEGER REFERENCES users(id),
    created_by INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    closed_at TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_cases_customer ON cases(customer_id);
CREATE INDEX IF NOT EXISTS ix_cases_address ON cases(address_id);
CREATE INDEX IF NOT EXISTS ix_cases_status ON cases(status);

CREATE TABLE IF NOT EXISTS quotes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL REFERENCES cases(id),
    quote_no TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL DEFAULT 'base' CHECK (kind IN ('base','addendum')),
    parent_quote_id INTEGER REFERENCES quotes(id),
    reason TEXT NOT NULL DEFAULT '',
    created_by INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CHECK ((kind = 'base' AND parent_quote_id IS NULL) OR (kind = 'addendum' AND parent_quote_id IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_quotes_one_base ON quotes(case_id) WHERE kind = 'base';
CREATE INDEX IF NOT EXISTS ix_quotes_case ON quotes(case_id);

CREATE TABLE IF NOT EXISTS quote_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quote_id INTEGER NOT NULL REFERENCES quotes(id),
    version_no INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','issued','withdrawn')),
    valid_until TEXT NOT NULL DEFAULT '',
    tax_mode TEXT NOT NULL DEFAULT 'exclusive' CHECK (tax_mode IN ('exclusive','inclusive','exempt')),
    tax_rate REAL NOT NULL DEFAULT 0.05,
    payment_terms TEXT NOT NULL DEFAULT '',
    warranty_text TEXT NOT NULL DEFAULT '',
    customer_note TEXT NOT NULL DEFAULT '',
    internal_note TEXT NOT NULL DEFAULT '',
    issued_at TEXT,
    issued_by INTEGER REFERENCES users(id),
    withdrawn_at TEXT,
    snapshot_json TEXT,
    total_cached INTEGER,
    created_by INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (quote_id, version_no),
    CHECK (status = 'draft' OR snapshot_json IS NOT NULL)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_qv_one_draft ON quote_versions(quote_id) WHERE status = 'draft';

CREATE TABLE IF NOT EXISTS quote_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id INTEGER NOT NULL REFERENCES quote_versions(id),
    line_no INTEGER NOT NULL,
    kind TEXT NOT NULL DEFAULT 'item' CHECK (kind IN ('item','adjustment')),
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    qty REAL NOT NULL DEFAULT 1 CHECK (qty > 0),
    unit TEXT NOT NULL DEFAULT '式',
    unit_price INTEGER,
    price_state TEXT NOT NULL DEFAULT 'unpriced' CHECK (price_state IN ('priced','unpriced','free','included')),
    state_reason TEXT NOT NULL DEFAULT '',
    included_in_line_id INTEGER REFERENCES quote_lines(id),
    target_system_id INTEGER REFERENCES systems(id),
    UNIQUE (version_id, line_no),
    CHECK (price_state <> 'priced' OR unit_price IS NOT NULL),
    CHECK (price_state = 'priced' OR unit_price IS NULL),
    CHECK (included_in_line_id IS NULL OR price_state = 'included'),
    CHECK (kind = 'item' OR price_state = 'priced')
);
CREATE INDEX IF NOT EXISTS ix_qlines_version ON quote_lines(version_id);

CREATE TABLE IF NOT EXISTS quote_line_units (
    line_id INTEGER NOT NULL REFERENCES quote_lines(id) ON DELETE CASCADE,
    unit_id INTEGER NOT NULL REFERENCES units(id),
    PRIMARY KEY (line_id, unit_id)
);

CREATE TABLE IF NOT EXISTS quote_line_costs (
    line_id INTEGER PRIMARY KEY REFERENCES quote_lines(id) ON DELETE CASCADE,
    cost INTEGER NOT NULL CHECK (cost >= 0)
);

CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id INTEGER NOT NULL REFERENCES quote_versions(id),
    kind TEXT NOT NULL CHECK (kind IN ('accept','reject')),
    verbal INTEGER NOT NULL DEFAULT 0,
    occurred_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    evidence_attachment_id INTEGER,
    recorded_by INTEGER REFERENCES users(id),
    revoked_at TEXT,
    revoked_by INTEGER REFERENCES users(id),
    revoke_reason TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_decisions_version ON decisions(version_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_decisions_active ON decisions(version_id) WHERE revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id INTEGER NOT NULL REFERENCES quote_versions(id),
    method TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    at TEXT NOT NULL,
    by_user INTEGER REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS work_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    wo_no TEXT NOT NULL UNIQUE,
    case_id INTEGER NOT NULL REFERENCES cases(id),
    scheduled_date TEXT,
    scheduled_time TEXT NOT NULL DEFAULT '',
    tech_id INTEGER REFERENCES users(id),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','scheduled','in_progress','waiting_material','done','cancelled')),
    notes TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    started_at TEXT,
    completed_at TEXT,
    accepted_at TEXT,
    accepted_method TEXT NOT NULL DEFAULT '',
    materials_ready INTEGER NOT NULL DEFAULT 1,
    created_by INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_wo_case ON work_orders(case_id);
CREATE INDEX IF NOT EXISTS ix_wo_date ON work_orders(scheduled_date);

CREATE TABLE IF NOT EXISTS work_order_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    work_order_id INTEGER NOT NULL REFERENCES work_orders(id) ON DELETE CASCADE,
    quote_line_id INTEGER NOT NULL REFERENCES quote_lines(id),
    qty REAL NOT NULL CHECK (qty > 0),
    done INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '',
    UNIQUE (work_order_id, quote_line_id)
);

CREATE TABLE IF NOT EXISTS work_order_units (
    work_order_line_id INTEGER NOT NULL REFERENCES work_order_lines(id) ON DELETE CASCADE,
    unit_id INTEGER NOT NULL REFERENCES units(id),
    PRIMARY KEY (work_order_line_id, unit_id)
);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL REFERENCES cases(id),
    kind TEXT NOT NULL CHECK (kind IN ('deposit','final','refund')),
    amount INTEGER NOT NULL CHECK (amount > 0),
    method TEXT NOT NULL DEFAULT '',
    paid_at TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    evidence_attachment_id INTEGER,
    voids_payment_id INTEGER UNIQUE REFERENCES payments(id),
    recorded_by INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_payments_case ON payments(case_id);

CREATE TABLE IF NOT EXISTS attachments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sha256 TEXT NOT NULL,
    mime TEXT NOT NULL,
    size INTEGER NOT NULL,
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    original_name TEXT NOT NULL DEFAULT '',
    client_uuid TEXT UNIQUE,
    uploaded_by INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_attachments_sha ON attachments(sha256);

CREATE TABLE IF NOT EXISTS attachment_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attachment_id INTEGER NOT NULL REFERENCES attachments(id),
    category TEXT NOT NULL DEFAULT '其他',
    caption TEXT NOT NULL DEFAULT '',
    address_id INTEGER REFERENCES addresses(id),
    unit_id INTEGER REFERENCES units(id),
    case_id INTEGER REFERENCES cases(id),
    work_order_id INTEGER REFERENCES work_orders(id),
    quote_version_id INTEGER REFERENCES quote_versions(id),
    decision_id INTEGER REFERENCES decisions(id),
    payment_id INTEGER REFERENCES payments(id),
    created_by INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CHECK ((address_id IS NOT NULL) + (unit_id IS NOT NULL) + (case_id IS NOT NULL) + (work_order_id IS NOT NULL)
         + (quote_version_id IS NOT NULL) + (decision_id IS NOT NULL) + (payment_id IS NOT NULL) = 1)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_al_address ON attachment_links(attachment_id, address_id) WHERE address_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_al_unit ON attachment_links(attachment_id, unit_id) WHERE unit_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_al_case ON attachment_links(attachment_id, case_id) WHERE case_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_al_wo ON attachment_links(attachment_id, work_order_id) WHERE work_order_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_al_qv ON attachment_links(attachment_id, quote_version_id) WHERE quote_version_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_al_decision ON attachment_links(attachment_id, decision_id) WHERE decision_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_al_payment ON attachment_links(attachment_id, payment_id) WHERE payment_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS completion_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    work_order_id INTEGER NOT NULL UNIQUE REFERENCES work_orders(id),
    summary TEXT NOT NULL DEFAULT '',
    advice TEXT NOT NULL DEFAULT '',
    show_signature INTEGER NOT NULL DEFAULT 1,
    show_price INTEGER NOT NULL DEFAULT 0,
    created_by INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS completion_report_photos (
    report_id INTEGER NOT NULL REFERENCES completion_reports(id) ON DELETE CASCADE,
    attachment_id INTEGER NOT NULL REFERENCES attachments(id),
    caption TEXT NOT NULL DEFAULT '',
    sort INTEGER NOT NULL DEFAULT 0,
    row_no INTEGER CHECK (row_no IS NULL OR row_no >= 0),
    PRIMARY KEY (report_id, attachment_id)
);

CREATE TABLE IF NOT EXISTS catalog_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    service_type TEXT NOT NULL DEFAULT '',
    unit TEXT NOT NULL DEFAULT '式',
    default_price INTEGER,
    description TEXT NOT NULL DEFAULT '',
    cost INTEGER,
    active INTEGER NOT NULL DEFAULT 1,
    legacy_product_id INTEGER UNIQUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    user_id INTEGER,
    entity TEXT NOT NULL,
    entity_id INTEGER,
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_audit_entity ON audit_log(entity, entity_id);

CREATE TABLE IF NOT EXISTS idempotency_keys (
    user_id INTEGER NOT NULL,
    key TEXT NOT NULL,
    endpoint TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    response_json TEXT NOT NULL,
    status_code INTEGER NOT NULL DEFAULT 200,
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, key, endpoint)
);
"""

# 已發出報價的不可變 trigger（DB 層第二道防線；第一道在服務層）
TRIGGERS = """
DROP TRIGGER IF EXISTS trg_qv_immutable;
CREATE TRIGGER trg_qv_immutable BEFORE UPDATE ON quote_versions
WHEN OLD.status <> 'draft' AND NOT (
    NEW.quote_id IS OLD.quote_id AND NEW.version_no IS OLD.version_no AND NEW.valid_until IS OLD.valid_until
    AND NEW.tax_mode IS OLD.tax_mode AND NEW.tax_rate IS OLD.tax_rate
    AND NEW.payment_terms IS OLD.payment_terms AND NEW.warranty_text IS OLD.warranty_text
    AND NEW.customer_note IS OLD.customer_note AND NEW.issued_at IS OLD.issued_at
    AND NEW.issued_by IS OLD.issued_by AND NEW.snapshot_json IS OLD.snapshot_json
    AND NEW.total_cached IS OLD.total_cached
    AND (NEW.status = OLD.status OR (OLD.status = 'issued' AND NEW.status = 'withdrawn'))
)
BEGIN SELECT RAISE(ABORT, 'quote_version_immutable'); END;

DROP TRIGGER IF EXISTS trg_qv_nodelete;
CREATE TRIGGER trg_qv_nodelete BEFORE DELETE ON quote_versions
WHEN OLD.status <> 'draft'
BEGIN SELECT RAISE(ABORT, 'quote_version_immutable'); END;

DROP TRIGGER IF EXISTS trg_ql_ins;
CREATE TRIGGER trg_ql_ins BEFORE INSERT ON quote_lines
WHEN (SELECT status FROM quote_versions WHERE id = NEW.version_id) <> 'draft'
BEGIN SELECT RAISE(ABORT, 'quote_version_immutable'); END;

DROP TRIGGER IF EXISTS trg_ql_upd;
CREATE TRIGGER trg_ql_upd BEFORE UPDATE ON quote_lines
WHEN (SELECT status FROM quote_versions WHERE id = OLD.version_id) <> 'draft'
  OR (SELECT status FROM quote_versions WHERE id = NEW.version_id) <> 'draft'
BEGIN SELECT RAISE(ABORT, 'quote_version_immutable'); END;

DROP TRIGGER IF EXISTS trg_ql_del;
CREATE TRIGGER trg_ql_del BEFORE DELETE ON quote_lines
WHEN (SELECT status FROM quote_versions WHERE id = OLD.version_id) <> 'draft'
BEGIN SELECT RAISE(ABORT, 'quote_version_immutable'); END;

DROP TRIGGER IF EXISTS trg_qlu_ins;
CREATE TRIGGER trg_qlu_ins BEFORE INSERT ON quote_line_units
WHEN (SELECT v.status FROM quote_lines l JOIN quote_versions v ON v.id = l.version_id WHERE l.id = NEW.line_id) <> 'draft'
BEGIN SELECT RAISE(ABORT, 'quote_version_immutable'); END;

DROP TRIGGER IF EXISTS trg_qlu_del;
CREATE TRIGGER trg_qlu_del BEFORE DELETE ON quote_line_units
WHEN (SELECT v.status FROM quote_lines l JOIN quote_versions v ON v.id = l.version_id WHERE l.id = OLD.line_id) <> 'draft'
BEGIN SELECT RAISE(ABORT, 'quote_version_immutable'); END;

DROP TRIGGER IF EXISTS trg_qlu_upd;
CREATE TRIGGER trg_qlu_upd BEFORE UPDATE ON quote_line_units
WHEN (SELECT v.status FROM quote_lines l JOIN quote_versions v ON v.id = l.version_id WHERE l.id = OLD.line_id) <> 'draft'
  OR (SELECT v.status FROM quote_lines l JOIN quote_versions v ON v.id = l.version_id WHERE l.id = NEW.line_id) <> 'draft'
BEGIN SELECT RAISE(ABORT, 'quote_version_immutable'); END;

DROP TRIGGER IF EXISTS trg_decisions_nodelete;
CREATE TRIGGER trg_decisions_nodelete BEFORE DELETE ON decisions
BEGIN SELECT RAISE(ABORT, 'decision_immutable'); END;

DROP TRIGGER IF EXISTS trg_decisions_update;
CREATE TRIGGER trg_decisions_update BEFORE UPDATE ON decisions
WHEN NOT (
    OLD.revoked_at IS NULL AND NEW.revoked_at IS NOT NULL
    AND NEW.version_id IS OLD.version_id AND NEW.kind IS OLD.kind AND NEW.verbal IS OLD.verbal
    AND NEW.occurred_at IS OLD.occurred_at AND NEW.recorded_at IS OLD.recorded_at AND NEW.channel IS OLD.channel
    AND NEW.reason IS OLD.reason AND NEW.recorded_by IS OLD.recorded_by
)
BEGIN SELECT RAISE(ABORT, 'decision_immutable'); END;

DROP TRIGGER IF EXISTS trg_payments_noupdate;
CREATE TRIGGER trg_payments_noupdate BEFORE UPDATE ON payments
BEGIN SELECT RAISE(ABORT, 'payment_immutable'); END;

DROP TRIGGER IF EXISTS trg_payments_nodelete;
CREATE TRIGGER trg_payments_nodelete BEFORE DELETE ON payments
BEGIN SELECT RAISE(ABORT, 'payment_immutable'); END;
"""
