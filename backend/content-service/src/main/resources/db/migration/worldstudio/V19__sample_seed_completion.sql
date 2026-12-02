-- 자동 샘플 연결 완료는 사용자가 나중에 연결을 풀어도 재실행하지 않는다.
CREATE TABLE worldstudio.sample_seed_completion (
    world_id uuid PRIMARY KEY REFERENCES worldstudio.world(id)
);
