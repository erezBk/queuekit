-- Durable receipt and normal jobs are committed in the same transaction.
-- depends: 001-initial
CREATE TABLE workloads (
    request_id UUID PRIMARY KEY,
    manifest JSONB NOT NULL,
    job_ids UUID[] NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
