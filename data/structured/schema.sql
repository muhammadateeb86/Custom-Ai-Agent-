CREATE TABLE assets(tenant_id TEXT NOT NULL,asset_id TEXT NOT NULL,serial TEXT,model TEXT,lot TEXT,region TEXT,contract_id TEXT,installed_on TEXT,source_id TEXT,PRIMARY KEY(tenant_id,asset_id));
CREATE TABLE contracts(tenant_id TEXT NOT NULL,contract_id TEXT NOT NULL,starts_on TEXT,ends_on TEXT,onsite INTEGER,currency TEXT,source_id TEXT,PRIMARY KEY(tenant_id,contract_id));
CREATE TABLE invoices(tenant_id TEXT NOT NULL,invoice_id TEXT NOT NULL,asset_id TEXT,issued_on TEXT,amount_cents INTEGER,kind TEXT,status TEXT,currency TEXT,source_id TEXT,PRIMARY KEY(tenant_id,invoice_id));
CREATE TABLE aliases(tenant_id TEXT NOT NULL,alias TEXT,asset_id TEXT,source_id TEXT);
