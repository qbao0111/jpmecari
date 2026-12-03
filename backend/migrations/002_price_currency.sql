-- Watch price bounds may be expressed in VND (as Mercari displays to Vietnamese visitors) or JPY.
ALTER TABLE watches ADD COLUMN price_currency TEXT NOT NULL DEFAULT 'JPY';
ALTER TABLE deal_events ADD COLUMN target_currency TEXT;
