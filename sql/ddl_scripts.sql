CREATE SCHEMA IF NOT EXISTS clean;
CREATE SCHEMA IF NOT EXISTS analytics;

-- table for validated transactions
CREATE TABLE IF NOT EXISTS clean.transactions (
transaction_id BIGSERIAL PRIMARY KEY,
invoice_no VARCHAR(20) NOT NULL,
stock_code VARCHAR(30) NOT NULL,
description TEXT,
quantity INTEGER NOT NULL,
invoice_date TIMESTAMP NOT NULL,
unit_price NUMERIC(12, 4) NOT NULL,
line_total NUMERIC(14, 4) NOT NULL,
customer_id VARCHAR(20) NOT NULL,
country VARCHAR(60) NOT NULL,
is_cancelled BOOLEAN NOT NULL,
is_missing_customer_id BOOLEAN NOT NULL,
is_non_product_fee BOOLEAN NOT NULL,
source_file VARCHAR(120) NOT NULL,
source_sheet VARCHAR(80)
);

CREATE INDEX IF NOT EXISTS idx_clean_tx_invoice_date ON clean.transactions
(invoice_date);
CREATE INDEX IF NOT EXISTS idx_clean_tx_customer_id ON clean.transactions (customer_id);
CREATE INDEX IF NOT EXISTS idx_clean_tx_stock_code ON clean.transactions (stock_code);

-- data quality quarantine table
CREATE TABLE IF NOT EXISTS clean.dq_quarantine (
quarantine_id BIGSERIAL PRIMARY KEY,
invoice_no VARCHAR(30),
stock_code VARCHAR(40),
description TEXT,
quantity NUMERIC(14, 4),
invoice_date TEXT,
unit_price NUMERIC(14, 4),
customer_id VARCHAR(30),
country VARCHAR(60),
dq_reason VARCHAR(80) NOT NULL,
source_file VARCHAR(120),
quarantined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- etl logs
CREATE TABLE IF NOT EXISTS clean.etl_run_log (
run_id SERIAL PRIMARY KEY,
run_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
files_processed INTEGER NOT NULL,
raw_row_count INTEGER NOT NULL,
valid_row_count INTEGER NOT NULL,
quarantined_row_count INTEGER NOT NULL,
duplicate_row_count INTEGER NOT NULL,
missing_customer_count INTEGER NOT NULL,
cancelled_row_count INTEGER NOT NULL,
execution_seconds NUMERIC(10, 2) NOT NULL,
status VARCHAR(20) NOT NULL
);