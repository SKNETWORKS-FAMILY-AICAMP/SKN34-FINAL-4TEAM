-- Each completed v2 lease owns one immutable snapshot. Old G2 rows keep a NULL pointer.
CREATE TABLE comment_feedback_multi_result (
    result_id uuid PRIMARY KEY,
    comment_id varchar(36) NOT NULL REFERENCES episode_comment(id) ON DELETE CASCADE,
    revision bigint NOT NULL,
    body_sha256 char(64) NOT NULL,
    prediction jsonb NOT NULL CHECK (jsonb_typeof(prediction->'aspects')='array')
);
ALTER TABLE episode_comment_feedback ADD COLUMN multi_result_id uuid;
CREATE INDEX comment_feedback_multi_revision ON comment_feedback_multi_result(comment_id, revision);

CREATE FUNCTION reset_comment_feedback_multi_pointer() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status <> 'COMPLETED' THEN NEW.multi_result_id := NULL; END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER reset_comment_feedback_multi BEFORE UPDATE ON episode_comment_feedback
    FOR EACH ROW EXECUTE FUNCTION reset_comment_feedback_multi_pointer();
