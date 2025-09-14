-- Initialize the L402 API database

-- Receipts table for storing Lightning payment receipts
CREATE TABLE receipts (
    id SERIAL PRIMARY KEY,
    invoice_hash VARCHAR(64) NOT NULL UNIQUE,
    preimage VARCHAR(64) NOT NULL,
    amount_msat BIGINT NOT NULL,
    settled_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    route VARCHAR(255) NOT NULL,
    request_hash VARCHAR(64),
    memo TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Idempotency table for request deduplication
CREATE TABLE idempotency_store (
    id SERIAL PRIMARY KEY,
    idempotency_key VARCHAR(255) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    response_blob JSONB NOT NULL,
    status_code INTEGER NOT NULL,
    headers JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(idempotency_key, request_hash)
);

-- Pricing configuration table
CREATE TABLE pricing_config (
    id SERIAL PRIMARY KEY,
    route_path VARCHAR(255) NOT NULL UNIQUE,
    price_msat BIGINT NOT NULL,
    ttl_seconds INTEGER NOT NULL DEFAULT 120,
    bind_request_hash BOOLEAN NOT NULL DEFAULT true,
    rpm_limit INTEGER DEFAULT 60,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Insert default pricing
INSERT INTO pricing_config (route_path, price_msat, ttl_seconds, bind_request_hash, rpm_limit) VALUES
('/v1/echo', 3000, 120, true, 60),
('/v1/summarize', 5000, 120, true, 30);

-- Indexes for performance
CREATE INDEX idx_receipts_invoice_hash ON receipts(invoice_hash);
CREATE INDEX idx_receipts_settled_at ON receipts(settled_at);
CREATE INDEX idx_idempotency_key_hash ON idempotency_store(idempotency_key, request_hash);
CREATE INDEX idx_pricing_route_path ON pricing_config(route_path);
