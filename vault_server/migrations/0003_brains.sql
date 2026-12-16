-- Milestone 5.5: every character can have its own "brain" (provider + model).
-- NULL means "use the Vault default" (overseer default for the Overseer, worker default for everyone else).
ALTER TABLE characters ADD COLUMN provider TEXT;
ALTER TABLE characters ADD COLUMN model TEXT;
