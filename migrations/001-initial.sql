CREATE TABLE jobs (
    id UUID PRIMARY KEY,
    type TEXT NOT NULL CHECK (type IN ('email', 'webhook', 'report', 'batch')),
    payload JSONB NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    status TEXT NOT NULL CHECK (status IN ('scheduled','pending','processing','completed','failed','cancelled')),
    priority INTEGER NOT NULL DEFAULT 1 CHECK (priority BETWEEN 1 AND 3),
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL CHECK (max_attempts > 0),
    retry_cycle INTEGER NOT NULL DEFAULT 1 CHECK (retry_cycle >= 1),
    ownership_token UUID,
    lease_expires_at TIMESTAMPTZ,
    result JSONB,
    error JSONB,
    requested_scheduled_at TIMESTAMPTZ,
    available_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    completed_item_count INTEGER,
    idempotency_key TEXT UNIQUE,
    CHECK (attempts BETWEEN 0 AND max_attempts),
    CHECK ((status = 'processing' AND ownership_token IS NOT NULL AND lease_expires_at IS NOT NULL)
        OR (status <> 'processing' AND ownership_token IS NULL AND lease_expires_at IS NULL)),
    CHECK ((status IN ('completed','failed','cancelled')) = (finished_at IS NOT NULL)),
    CHECK ((status = 'completed') = (result IS NOT NULL)),
    CHECK (result IS NULL OR jsonb_typeof(result) = 'object'),
    CHECK (error IS NULL OR jsonb_typeof(error) = 'object'),
    CHECK ((type = 'batch' AND completed_item_count IS NOT NULL
        AND payload ? 'items' AND jsonb_typeof(payload->'items') = 'array'
        AND jsonb_array_length(payload->'items') BETWEEN 1 AND 10
        AND completed_item_count BETWEEN 0 AND jsonb_array_length(payload->'items'))
        OR (type <> 'batch' AND completed_item_count IS NULL))
);
CREATE TABLE workers (
    id UUID PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('idle','busy','draining')),
    current_job_id UUID REFERENCES jobs(id)
);
CREATE TABLE job_attempts (
    ownership_token UUID PRIMARY KEY,
    job_id UUID NOT NULL REFERENCES jobs(id),
    retry_cycle INTEGER NOT NULL CHECK (retry_cycle >= 1),
    attempt_number INTEGER NOT NULL CHECK (attempt_number >= 1),
    worker_id UUID NOT NULL REFERENCES workers(id),
    claimed_at TIMESTAMPTZ NOT NULL,
    outcome TEXT CHECK (outcome IN ('completed','failed','lease_expired')),
    outcome_recorded_at TIMESTAMPTZ,
    error JSONB,
    UNIQUE (job_id, retry_cycle, attempt_number),
    CHECK ((outcome IS NULL) = (outcome_recorded_at IS NULL)),
    CHECK (error IS NULL OR jsonb_typeof(error) = 'object')
);
CREATE TABLE outbox (
    id UUID PRIMARY KEY,
    job_id UUID NOT NULL REFERENCES jobs(id),
    created_at TIMESTAMPTZ NOT NULL,
    published_at TIMESTAMPTZ
);
CREATE INDEX jobs_status ON jobs(status);
CREATE INDEX jobs_type ON jobs(type);
CREATE INDEX jobs_due ON jobs(available_at,id) WHERE status = 'scheduled';
CREATE INDEX jobs_expired ON jobs(lease_expires_at,id) WHERE status = 'processing';
CREATE INDEX outbox_outstanding ON outbox(created_at,id) WHERE published_at IS NULL;
CREATE INDEX outbox_job_outstanding ON outbox(job_id) WHERE published_at IS NULL;
