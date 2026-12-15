-- Schema nguồn (CRM/ERP) + serving cho db capstone. Chạy một lần (volume rỗng) với tư cách superuser.
-- Đổi schema sau này = migration thủ công hoặc xóa volume (xem TROUBLESHOOTING.md).
CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA crm;
CREATE SCHEMA erp;
CREATE SCHEMA serving;

-- Tự cập nhật updated_at khi UPDATE (kể cả khi người sửa dữ liệu quên set cột này).
CREATE FUNCTION public.touch_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.updated_at IS NOT DISTINCT FROM OLD.updated_at THEN
    NEW.updated_at := now();
  END IF;
  RETURN NEW;
END $$;

CREATE TABLE crm.accounts (
  id           text PRIMARY KEY CHECK (id ~ '^C-[0-9]+$'),
  display_name text        NOT NULL CHECK (btrim(display_name) <> ''),
  region       text        NOT NULL CHECK (btrim(region) <> ''),
  segment      text        NOT NULL CHECK (segment IN ('sme','mid','enterprise')),
  status       text        NOT NULL CHECK (status IN ('active','paused','pending')),
  credit_vnd   bigint      NOT NULL CHECK (credit_vnd >= 0),
  updated_at   timestamptz NOT NULL DEFAULT now()
  -- Cố ý KHÔNG có CHECK trần theo phân khúc ở đây: trần là luật của hợp đồng dữ liệu (Silver),
  -- để bài kiểm tra "đặt credit_vnd vượt trần" làm DAG đỏ ở contract_check thay vì bị Postgres chặn.
);

CREATE TABLE erp.orders (
  id          text PRIMARY KEY CHECK (id ~ '^O-[0-9]+$'),
  account_id  text        NOT NULL REFERENCES crm.accounts(id) ON DELETE CASCADE,
  amount_vnd  bigint      NOT NULL CHECK (amount_vnd >= 0),
  status      text        NOT NULL CHECK (status IN ('draft','confirmed','paid')),
  updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX orders_account_idx ON erp.orders(account_id);

CREATE TABLE erp.credit_requests (
  id              text PRIMARY KEY CHECK (id ~ '^R-[0-9]+$'),
  account_id      text        NOT NULL REFERENCES crm.accounts(id) ON DELETE CASCADE,
  requested_vnd   bigint      NOT NULL CHECK (requested_vnd > 0),
  reason          text        NOT NULL DEFAULT '',
  status          text        NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted','approved','rejected')),
  idempotency_key text        NOT NULL UNIQUE,
  updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX credit_requests_account_idx ON erp.credit_requests(account_id);

CREATE TRIGGER accounts_touch BEFORE UPDATE ON crm.accounts
  FOR EACH ROW EXECUTE FUNCTION public.touch_updated_at();
CREATE TRIGGER orders_touch BEFORE UPDATE ON erp.orders
  FOR EACH ROW EXECUTE FUNCTION public.touch_updated_at();
CREATE TRIGGER credit_requests_touch BEFORE UPDATE ON erp.credit_requests
  FOR EACH ROW EXECUTE FUNCTION public.touch_updated_at();

-- Bảng serving do pipeline (vai trò ingest) công bố từ Gold, agent chỉ đọc.
CREATE TABLE serving.account_features (
  account_id          text PRIMARY KEY,
  display_name        text        NOT NULL,
  region              text        NOT NULL,
  segment             text        NOT NULL,
  status              text        NOT NULL,
  credit_vnd          bigint      NOT NULL,
  confirmed_orders    integer     NOT NULL,
  confirmed_total_vnd bigint      NOT NULL,
  open_requests       integer     NOT NULL,
  gold_version        bigint      NOT NULL,
  published_at        timestamptz NOT NULL
);
COMMENT ON COLUMN serving.account_features.confirmed_total_vnd IS
  'Tổng amount_vnd của đơn có status IN (confirmed, paid). Cùng định nghĩa với Gold (docs/DATA-PIPELINE.md).';

-- Publication cho Debezium: đủ 3 bảng nguồn.
CREATE PUBLICATION day28_publication FOR TABLE crm.accounts, erp.orders, erp.credit_requests;

-- ----- Phân quyền tối thiểu -----
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA crm, erp TO cdc, agent_app, ingest;
GRANT USAGE ON SCHEMA serving   TO ingest, agent_app;

-- cdc: chỉ SELECT nguồn (snapshot) + REPLICATION (đã cấp ở 01)
GRANT SELECT ON crm.accounts, erp.orders, erp.credit_requests TO cdc;

-- ingest: chỉ ghi serving.* (không đọc nguồn)
GRANT SELECT, INSERT, UPDATE, DELETE ON serving.account_features TO ingest;

-- agent_app: đọc CRM/ERP/serving; ERP chỉ được INSERT yêu cầu hạn mức (không UPDATE/DELETE)
GRANT SELECT ON crm.accounts, erp.orders, erp.credit_requests TO agent_app;
GRANT SELECT ON serving.account_features TO agent_app;
GRANT INSERT ON erp.credit_requests TO agent_app;
