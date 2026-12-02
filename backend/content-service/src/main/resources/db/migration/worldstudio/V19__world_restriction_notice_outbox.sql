CREATE TABLE worldstudio.world_restriction_notice (
    id uuid PRIMARY KEY,
    type text NOT NULL,
    recipient_id varchar(200) NOT NULL,
    target_id varchar(100) NOT NULL,
    occurred_at timestamptz NOT NULL,
    detail_title text
);

CREATE INDEX world_restriction_notice_pending ON worldstudio.world_restriction_notice (occurred_at, id);
