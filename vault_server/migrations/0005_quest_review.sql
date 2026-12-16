-- Agreed ideas go to the Overseer first. Only ideas the Overseer forwards reach the owner's quest board.
-- status now: reviewing -> pending (forwarded to the owner) | turned_down (by the Overseer)
--             pending -> approved | declined (by the owner); approved -> done | failed
ALTER TABLE quests ADD COLUMN overseer_verdict TEXT;
ALTER TABLE quests ADD COLUMN overseer_score INTEGER;
ALTER TABLE quests ADD COLUMN overseer_notes TEXT;
ALTER TABLE quests ADD COLUMN team_feedback TEXT;
ALTER TABLE quests ADD COLUMN reviewed_by TEXT;
ALTER TABLE quests ADD COLUMN original_title TEXT;
