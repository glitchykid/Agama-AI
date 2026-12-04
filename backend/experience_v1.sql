CREATE TABLE IF NOT EXISTS agama_strategy (
    owner text NOT NULL,
    strategy_key text NOT NULL,
    strategy jsonb NOT NULL,
    PRIMARY KEY (owner, strategy_key)
);
CREATE TABLE IF NOT EXISTS agama_episode (
    owner text NOT NULL,
    task text NOT NULL CHECK (task ~ '^[a-f0-9]{32}$'),
    created timestamptz NOT NULL DEFAULT now(),
    updated timestamptz NOT NULL DEFAULT now(),
    category text NOT NULL,
    compatibility text NOT NULL,
    strategy_key text NOT NULL,
    evidence jsonb NOT NULL,
    eligible boolean NOT NULL,
    rating smallint CHECK (rating BETWEEN 1 AND 5),
    revision integer NOT NULL DEFAULT 1,
    rating_history jsonb NOT NULL DEFAULT '[]'::jsonb,
    FOREIGN KEY (owner, strategy_key) REFERENCES agama_strategy (owner, strategy_key),
    PRIMARY KEY (owner, task)
);
CREATE INDEX IF NOT EXISTS agama_episode_lookup ON agama_episode(owner, category, compatibility, strategy_key);
ALTER TABLE agama_episode ENABLE ROW LEVEL SECURITY;
ALTER TABLE agama_episode FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS agama_private ON agama_episode;
CREATE POLICY agama_private ON agama_episode
    USING (owner = current_setting('agama.owner', true))
    WITH CHECK (owner = current_setting('agama.owner', true));
ALTER TABLE agama_strategy ENABLE ROW LEVEL SECURITY;
ALTER TABLE agama_strategy FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS agama_private ON agama_strategy;
CREATE POLICY agama_private ON agama_strategy
    USING (owner = current_setting('agama.owner', true))
    WITH CHECK (owner = current_setting('agama.owner', true));
