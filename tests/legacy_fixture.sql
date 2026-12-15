-- 舊版（v1）資料庫結構與少量範例資料，用於遷移測試
CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, display_name TEXT DEFAULT '', role TEXT DEFAULT 'admin', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE sessions (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, token TEXT UNIQUE NOT NULL, expires_at TIMESTAMP NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE customers (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, contact TEXT, phone TEXT, email TEXT, address TEXT, is_deleted INTEGER NOT NULL DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE products_services (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, spec TEXT, unit TEXT, unit_price REAL, category TEXT, is_service INTEGER, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE product_categories (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL, sort_order INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE quotes (id INTEGER PRIMARY KEY AUTOINCREMENT, quote_no TEXT, customer_id INTEGER REFERENCES customers(id), quote_date TEXT, expiry_date TEXT, project_name TEXT, status TEXT, subtotal REAL, discount_amount REAL, discount_pct REAL, pre_tax REAL, tax_rate REAL, tax REAL, total REAL, remark TEXT, created_by INTEGER, sent_at TIMESTAMP, created_at TIMESTAMP, updated_at TIMESTAMP, address TEXT DEFAULT '');
CREATE TABLE quote_items (id INTEGER PRIMARY KEY AUTOINCREMENT, quote_id INTEGER REFERENCES quotes(id), line_no INTEGER, name TEXT, spec TEXT, qty REAL, unit TEXT, unit_price REAL, discount_pct REAL, subtotal REAL);
CREATE TABLE orders (id INTEGER PRIMARY KEY AUTOINCREMENT, order_no TEXT, quote_id INTEGER REFERENCES quotes(id), customer_id INTEGER, order_date TEXT, status TEXT, total REAL, remark TEXT, created_by INTEGER, created_at TIMESTAMP);
CREATE TABLE order_items (id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER REFERENCES orders(id), line_no INTEGER, name TEXT, spec TEXT, qty REAL, unit TEXT, unit_price REAL, subtotal REAL);

INSERT INTO users(username,password_hash,display_name,role) VALUES ('admin','x','管理員','admin');
INSERT INTO customers(id,name,contact,phone,email,address,is_deleted) VALUES
 (1,'王小明','王先生','0912-345-678','','台北市大安區1號',0),
 (2,'測試公司','','test','','',0),
 (3,'已封存客戶','','02-2222-3333','','新北市板橋區2號',1);
INSERT INTO products_services(name,spec,unit,unit_price,category,is_service) VALUES ('分離式冷氣清洗','壁掛','台',1800,'維修保養',1);
INSERT INTO quotes(id,quote_no,customer_id,quote_date,expiry_date,project_name,status,tax_rate,discount_amount,discount_pct,sent_at,created_at,updated_at,address)
 VALUES (1,'QT-1',1,'2026-08-25','2026-09-25','清洗','accepted',0.05,0,0,'2026-08-25T10:00:00','2026-08-25T09:00:00','2026-08-26T09:00:00',''),
        (2,'QT-2',2,'2026-09-01','2026-10-01','草稿案','draft',0,0,0,NULL,'2026-09-01T09:00:00','2026-09-01T09:00:00','');
INSERT INTO quote_items(quote_id,line_no,name,spec,qty,unit,unit_price,discount_pct,subtotal) VALUES (1,1,'清洗','',2,'台',900,0,1800),(2,1,'配管','',1,'式',500,90,450);
INSERT INTO orders(order_no,quote_id,customer_id,order_date,status,total,created_at) VALUES ('O-1',1,1,'2026-08-26','open',1890,'2026-08-26T10:00:00');
