-- 校时单：同版原片上的手形/口形分段、片号别号与追加式校时台账。
CREATE TABLE timing_sheets (
    code TEXT PRIMARY KEY NOT NULL
        CHECK (length(code) BETWEEN 1 AND 60),
    revision INTEGER NOT NULL DEFAULT 1
        CHECK (revision >= 1),
    withdrawn INTEGER NOT NULL DEFAULT 0
        CHECK (withdrawn IN (0, 1)),
    query TEXT NOT NULL REFERENCES gloss_queries(code)
        CHECK (length(query) BETWEEN 1 AND 60),
    asset TEXT NOT NULL CHECK (length(asset) BETWEEN 1 AND 500),
    edition INTEGER NOT NULL CHECK (edition BETWEEN 1 AND 1000),
    title TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 500)
);
CREATE INDEX timing_sheets_lookup
    ON timing_sheets (query, withdrawn, code);
CREATE TABLE timing_sheets_revisions (
    code TEXT NOT NULL REFERENCES timing_sheets(code),
    revision INTEGER NOT NULL CHECK (revision >= 1),
    actor_role TEXT NOT NULL
        CHECK (actor_role IN ('admin','operator','viewer')),
    action TEXT NOT NULL
        CHECK (action IN ('registered', 'revised', 'withdrawn')),
    snapshot TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (code, revision)
);
CREATE TRIGGER timing_sheets_revision_increments
BEFORE UPDATE ON timing_sheets
FOR EACH ROW
WHEN NEW.revision <> OLD.revision + 1 OR NEW.code <> OLD.code
BEGIN
    SELECT RAISE(ABORT, 'invalid revision step');
END;
CREATE TRIGGER timing_sheets_no_restore_on_update
BEFORE UPDATE ON timing_sheets
FOR EACH ROW
WHEN OLD.withdrawn = 1
BEGIN
    SELECT RAISE(ABORT, 'withdrawn references are read-only');
END;

-- 同一张单、同一种形段（手形/口形）在任一时刻只保留一条有效分段。
CREATE TABLE timing_segments (
    code TEXT PRIMARY KEY NOT NULL
        CHECK (length(code) BETWEEN 1 AND 60),
    revision INTEGER NOT NULL DEFAULT 1
        CHECK (revision >= 1),
    withdrawn INTEGER NOT NULL DEFAULT 0
        CHECK (withdrawn IN (0, 1)),
    sheet TEXT NOT NULL REFERENCES timing_sheets(code)
        CHECK (length(sheet) BETWEEN 1 AND 60),
    kind TEXT NOT NULL CHECK (kind IN ('hand', 'mouth')),
    start_ms INTEGER NOT NULL CHECK (start_ms BETWEEN 0 AND 10000000),
    stop_ms INTEGER NOT NULL CHECK (stop_ms BETWEEN 1 AND 10000000),
    teacher TEXT NOT NULL CHECK (length(teacher) BETWEEN 1 AND 500),
    CHECK (stop_ms > start_ms)
);
CREATE UNIQUE INDEX timing_segments_one_live_per_kind
    ON timing_segments (sheet, kind) WHERE withdrawn = 0;
CREATE INDEX timing_segments_lookup
    ON timing_segments (sheet, withdrawn, code);
CREATE TABLE timing_segments_revisions (
    code TEXT NOT NULL REFERENCES timing_segments(code),
    revision INTEGER NOT NULL CHECK (revision >= 1),
    actor_role TEXT NOT NULL
        CHECK (actor_role IN ('admin','operator','viewer')),
    action TEXT NOT NULL
        CHECK (action IN ('registered', 'revised', 'withdrawn')),
    snapshot TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (code, revision)
);
CREATE TRIGGER timing_segments_revision_increments
BEFORE UPDATE ON timing_segments
FOR EACH ROW
WHEN NEW.revision <> OLD.revision + 1 OR NEW.code <> OLD.code
BEGIN
    SELECT RAISE(ABORT, 'invalid revision step');
END;
CREATE TRIGGER timing_segments_no_restore_on_update
BEFORE UPDATE ON timing_segments
FOR EACH ROW
WHEN OLD.withdrawn = 1
BEGIN
    SELECT RAISE(ABORT, 'withdrawn references are read-only');
END;

-- 别号永远先解析到规范片号，再按规范片号取单；别号本身不承载分段，因此不会截断结果。
CREATE TABLE timing_aliases (
    alias TEXT PRIMARY KEY NOT NULL
        CHECK (length(alias) BETWEEN 1 AND 60),
    segment TEXT NOT NULL REFERENCES timing_segments(code)
        CHECK (length(segment) BETWEEN 1 AND 60),
    sheet TEXT NOT NULL REFERENCES timing_sheets(code)
        CHECK (length(sheet) BETWEEN 1 AND 60),
    attached_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX timing_aliases_segment ON timing_aliases (segment);
CREATE INDEX timing_aliases_sheet ON timing_aliases (sheet);

-- 追加式校时台账：同一老师同一段时间轴只记一次工时，重试不新增已校工时。
CREATE TABLE timing_results (
    code TEXT PRIMARY KEY NOT NULL
        CHECK (length(code) BETWEEN 1 AND 60),
    sheet TEXT NOT NULL REFERENCES timing_sheets(code)
        CHECK (length(sheet) BETWEEN 1 AND 60),
    segment TEXT NOT NULL REFERENCES timing_segments(code)
        CHECK (length(segment) BETWEEN 1 AND 60),
    teacher TEXT NOT NULL CHECK (length(teacher) BETWEEN 1 AND 500),
    start_ms INTEGER NOT NULL CHECK (start_ms BETWEEN 0 AND 10000000),
    stop_ms INTEGER NOT NULL CHECK (stop_ms BETWEEN 1 AND 10000000),
    work_ms INTEGER NOT NULL CHECK (work_ms BETWEEN 1 AND 100000000),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (stop_ms > start_ms)
);
CREATE UNIQUE INDEX timing_results_natural_key
    ON timing_results (sheet, teacher, start_ms, stop_ms);
CREATE INDEX timing_results_sheet ON timing_results (sheet, teacher);
