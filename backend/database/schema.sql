CREATE TABLE IF NOT EXISTS assets (
    id TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','selected','rejected')),
    favorite INTEGER NOT NULL DEFAULT 0,
    rating INTEGER NOT NULL DEFAULT 0 CHECK (rating BETWEEN 0 AND 5),
    breed TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '',
    pose TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    rarity TEXT,
    card_title TEXT NOT NULL DEFAULT '',
    card_desc TEXT NOT NULL DEFAULT '',
    card_stats TEXT NOT NULL DEFAULT '{}',
    tags TEXT NOT NULL DEFAULT '[]',
    measurements TEXT NOT NULL,
    duplicate_group TEXT,
    recommended INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS asset_status ON assets(status);
CREATE INDEX IF NOT EXISTS asset_group ON assets(duplicate_group);
CREATE TABLE IF NOT EXISTS asset_sources (
    id INTEGER PRIMARY KEY,
    asset_id TEXT NOT NULL REFERENCES assets(id),
    website TEXT NOT NULL,
    page_url TEXT NOT NULL,
    image_url TEXT NOT NULL,
    author TEXT NOT NULL,
    license TEXT NOT NULL,
    license_url TEXT NOT NULL,
    UNIQUE(asset_id, website, page_url, image_url, author, license, license_url)
);
CREATE INDEX IF NOT EXISTS asset_source_lookup ON asset_sources(website,image_url);
CREATE TABLE IF NOT EXISTS counters (key TEXT PRIMARY KEY, value INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS source_settings (id TEXT PRIMARY KEY, enabled INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    sources TEXT NOT NULL,
    keywords TEXT NOT NULL,
    requested INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS task_sources (
    task_id TEXT NOT NULL REFERENCES tasks(id),
    source_id TEXT NOT NULL,
    status TEXT NOT NULL,
    PRIMARY KEY (task_id, source_id)
);
CREATE TABLE IF NOT EXISTS task_candidates (
    id INTEGER PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id),
    website TEXT NOT NULL,
    image_url TEXT NOT NULL,
    metadata TEXT NOT NULL,
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'queued',
    downloaded INTEGER NOT NULL DEFAULT 0,
    retryable INTEGER NOT NULL DEFAULT 0,
    UNIQUE(task_id, website, image_url)
);
CREATE INDEX IF NOT EXISTS candidate_status ON task_candidates(task_id,status);
CREATE INDEX IF NOT EXISTS candidate_url ON task_candidates(website,image_url,status);
CREATE TABLE IF NOT EXISTS task_logs (
    id INTEGER PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id),
    time TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS task_log_lookup ON task_logs(task_id,id);
