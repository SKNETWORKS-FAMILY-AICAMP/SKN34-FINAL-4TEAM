-- 숨김·소프트 삭제는 부모 댓글을 유지한다. 물리 삭제의 CASCADE에서는 이력을 추가하지 않는다.
CREATE FUNCTION archive_hidden_comment_feedback() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO comment_feedback_version_history
        (comment_id, revision, body_sha256, model_version, threshold, aspect_version,
         feedback, probability, primary_aspect)
    SELECT OLD.comment_id, OLD.revision, OLD.body_sha256, OLD.model_version, OLD.threshold,
           coalesce(OLD.aspect_version, 'binary-only'), OLD.feedback, OLD.probability, OLD.primary_aspect
      FROM episode_comment c
     WHERE c.id = OLD.comment_id AND (c.hidden OR c.deleted_at IS NOT NULL)
    ON CONFLICT DO NOTHING;
    RETURN OLD;
END;
$$;

CREATE TRIGGER archive_hidden_comment_feedback BEFORE DELETE ON episode_comment_feedback
    FOR EACH ROW WHEN (OLD.status = 'COMPLETED') EXECUTE FUNCTION archive_hidden_comment_feedback();
