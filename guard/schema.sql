PRAGMA foreign_keys = ON;

-- One won opportunity per case. Salesforce owns the business version.
CREATE TABLE deals (
    id      TEXT PRIMARY KEY NOT NULL,
    name    TEXT NOT NULL,
    owner   TEXT NOT NULL,
    region  TEXT NOT NULL,
    amount  INTEGER NOT NULL CHECK (amount >= 0),
    version INTEGER NOT NULL CHECK (version > 0),
    updated TEXT NOT NULL
);

-- Raw snapshots deliberately allow repeated and out-of-order deliveries.
CREATE TABLE deliveries (
    seq     INTEGER PRIMARY KEY,
    deal_id TEXT NOT NULL REFERENCES deals(id),
    target  TEXT NOT NULL,
    at      TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version > 0),
    stage   TEXT NOT NULL,
    detail  TEXT NOT NULL,
    CHECK ((target = 'HubSpot' AND stage IN ('prospect', 'customer'))
        OR (target = 'ChurnZero' AND stage IN ('pending', 'active')))
);

CREATE INDEX delivery_order
    ON deliveries (deal_id, target, version DESC, at DESC, seq DESC);

-- One human decision per business version, even if the request is retried.
CREATE TABLE approvals (
    deal_id TEXT NOT NULL REFERENCES deals(id),
    version INTEGER NOT NULL,
    at      TEXT NOT NULL,
    detail  TEXT NOT NULL,
    PRIMARY KEY (deal_id, version)
);
