-- TiDB corpus storage schema
-- MySQL-compatible DDL. This migration creates empty tables only.
-- It does not import, update, or delete corpus data.

CREATE TABLE IF NOT EXISTS corpus_entries (
    source_row_id VARCHAR(128) NOT NULL,
    word VARCHAR(255) NOT NULL,
    topic VARCHAR(255) NULL,
    category VARCHAR(255) NULL,
    part_of_speech VARCHAR(128) NULL,
    cefr_level VARCHAR(32) NULL,
    source_payload JSON NOT NULL,
    source_sha256 CHAR(64) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (source_row_id),
    KEY idx_corpus_word (word),
    KEY idx_corpus_topic_category (topic, category)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS translation_runs (
    source_run_id VARCHAR(32) NOT NULL,
    artifact_name VARCHAR(255) NOT NULL,
    artifact_sha256 CHAR(64) NOT NULL,
    source_row_count INT UNSIGNED NOT NULL DEFAULT 0,
    translated_row_count INT UNSIGNED NOT NULL DEFAULT 0,
    imported_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    metadata JSON NULL,
    PRIMARY KEY (source_run_id),
    UNIQUE KEY uq_translation_runs_artifact (artifact_sha256)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS translation_versions (
    translation_id BIGINT NOT NULL AUTO_INCREMENT,
    source_row_id VARCHAR(128) NOT NULL,
    source_run_id VARCHAR(32) NOT NULL,
    meaning_vi TEXT NOT NULL,
    translation_status VARCHAR(32) NOT NULL,
    translation_model VARCHAR(128) NULL,
    translation_reviewed TINYINT(1) NOT NULL DEFAULT 0,
    translation_review_reason TEXT NULL,
    translation_usage JSON NULL,
    translation_source_hash CHAR(64) NOT NULL,
    translation_sha256 CHAR(64) NOT NULL,
    is_conflict TINYINT(1) NOT NULL DEFAULT 0,
    raw_translation_payload JSON NOT NULL,
    imported_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (translation_id),
    UNIQUE KEY uq_translation_source_run (source_row_id, source_run_id),
    KEY idx_translation_source_row (source_row_id),
    KEY idx_translation_run (source_run_id),
    KEY idx_translation_conflict (is_conflict),
    KEY idx_translation_status (translation_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS canonical_translations (
    source_row_id VARCHAR(128) NOT NULL,
    translation_id BIGINT NOT NULL,
    selection_reason VARCHAR(255) NOT NULL,
    selected_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (source_row_id),
    UNIQUE KEY uq_canonical_translation_id (translation_id),
    KEY idx_canonical_selected_at (selected_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS corpus_import_batches (
    batch_id BIGINT NOT NULL AUTO_INCREMENT,
    batch_key CHAR(64) NOT NULL,
    source_run_id VARCHAR(32) NOT NULL,
    artifact_name VARCHAR(255) NOT NULL,
    artifact_sha256 CHAR(64) NOT NULL,
    source_rows_seen INT UNSIGNED NOT NULL DEFAULT 0,
    translations_seen INT UNSIGNED NOT NULL DEFAULT 0,
    conflicts_seen INT UNSIGNED NOT NULL DEFAULT 0,
    status VARCHAR(24) NOT NULL,
    started_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP NULL,
    error_message TEXT NULL,
    PRIMARY KEY (batch_id),
    UNIQUE KEY uq_corpus_import_batch_key (batch_key),
    KEY idx_corpus_import_run (source_run_id),
    KEY idx_corpus_import_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
