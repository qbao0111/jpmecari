-- Source freshness: a scan only counts as a marketplace scan when it acquired a NEW snapshot.
ALTER TABLE scans ADD COLUMN acquisition TEXT;          -- autonomous | manual | synthetic
ALTER TABLE scans ADD COLUMN source_fresh INTEGER;       -- 1 = new data acquired from the source
ALTER TABLE scans ADD COLUMN snapshot_hash TEXT;         -- ordered ids+prices of the result page
ALTER TABLE scans ADD COLUMN newest_created_at TEXT;     -- newest listing creation time, if provided
