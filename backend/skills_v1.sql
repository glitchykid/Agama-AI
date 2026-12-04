ALTER TABLE agama_episode ADD COLUMN IF NOT EXISTS skill_consent boolean NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS agama_skill (
    owner text NOT NULL,
    id bigint GENERATED ALWAYS AS IDENTITY,
    family text NOT NULL,
    version integer NOT NULL,
    category text NOT NULL,
    compatibility text NOT NULL,
    recipe jsonb NOT NULL,
    sources text[] NOT NULL CHECK (cardinality(sources) = 2),
    runtime text NOT NULL,
    evaluation jsonb,
    approved_by text,
    active boolean NOT NULL DEFAULT false,
    history jsonb NOT NULL DEFAULT '[]'::jsonb,
    PRIMARY KEY (owner,id),
    UNIQUE (owner,family,version)
);
CREATE UNIQUE INDEX IF NOT EXISTS agama_skill_active ON agama_skill(owner,family) WHERE active;
ALTER TABLE agama_skill ENABLE ROW LEVEL SECURITY;
ALTER TABLE agama_skill FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS agama_private ON agama_skill;
CREATE POLICY agama_private ON agama_skill
    USING (owner = current_setting('agama.owner', true))
    WITH CHECK (owner = current_setting('agama.owner', true));

CREATE OR REPLACE FUNCTION agama_forget_skills() RETURNS trigger LANGUAGE plpgsql AS $body$
BEGIN
    DELETE FROM agama_skill WHERE owner=OLD.owner AND OLD.task=ANY(sources);
    RETURN NULL;
END;
$body$;
DROP TRIGGER IF EXISTS agama_delete_skills ON agama_episode;
CREATE TRIGGER agama_delete_skills AFTER DELETE ON agama_episode
    FOR EACH ROW EXECUTE FUNCTION agama_forget_skills();
DROP TRIGGER IF EXISTS agama_revoke_skills ON agama_episode;
CREATE TRIGGER agama_revoke_skills AFTER UPDATE ON agama_episode
    FOR EACH ROW WHEN (OLD.skill_consent AND
      (NOT NEW.skill_consent OR NOT NEW.eligible OR COALESCE(NEW.rating,0)<4))
    EXECUTE FUNCTION agama_forget_skills();
