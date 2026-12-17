-- Add canonical precedence so later imports cannot downgrade a selected translation.
ALTER TABLE canonical_translations
    ADD COLUMN selection_priority INT NOT NULL DEFAULT 0 AFTER selection_reason;
