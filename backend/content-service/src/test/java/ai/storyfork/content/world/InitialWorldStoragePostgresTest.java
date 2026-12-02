package ai.storyfork.content.world;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import java.util.List;
import static ai.storyfork.content.world.WorldStudioPostgresFixture.*;
import static org.junit.jupiter.api.Assertions.*;

@EnabledIfEnvironmentVariable(named="TEST_WORLDSTUDIO_DATABASE_URL", matches=".+")
class InitialWorldStoragePostgresTest {
    @Test void sequentialV1ThroughV12ThenV14ToV20PreservesExistingWorldCardAndAnalysis() throws Exception {
        try(var db=new WorldStudioPostgresFixture("independent")) {
            String world=id(), card=id(), analysis=id(), candidate=id(), decision=id();
            // V13은 결번이다. V19는 샘플 연결 표식, V20은 제한 알림 대기 표를 더한다.
            for(int version : new int[]{1,2,3,4,5,6,7,8,9,10,11,12,14,15,16,17,18,19,20}) {
                var flyway=org.flywaydb.core.Flyway.configure().configuration(db.studio().getConfiguration())
                    .target(Integer.toString(version)).load();
                assertEquals(1,flyway.migrate().migrationsExecuted);
                flyway.validate();
                assertEquals(0,flyway.migrate().migrationsExecuted);
                try(var c=db.connect()) {
                    if(version==1) {
                        sql(c,"INSERT INTO worldstudio.world(id,owner_subject) VALUES ('"+world+"','"+id()+"')");
                        sql(c,"INSERT INTO worldstudio.world_draft(world_id,name,description) VALUES ('"+world+"','홍길동전','원문😀 보존')");
                        sql(c,"INSERT INTO worldstudio.setting_card(id,world_id) VALUES ('"+card+"','"+world+"')");
                        sql(c,"INSERT INTO worldstudio.setting_card_draft(card_id,world_id,title,body,card_type,semantic_metadata) VALUES ('"+card+"','"+world+"','홍길동','인물 원문','character','{\"source\":\"원래 메타데이터\"}')");
                    }
                    if(version==3) sql(c,"INSERT INTO worldstudio.initial_analysis(id,world_id,request_key,request_hash,draft_revision,relationship_version,input_snapshot,execution_token,deadline) VALUES ('"+analysis+"','"+world+"','preserved-key',repeat('a',64),0,0,'{\"text\":\"분석 원문😀\"}','"+id()+"',now()+interval '1 hour')");
                    assertEquals(List.of("원문😀 보존"),rows(c,"SELECT description FROM worldstudio.world_draft WHERE world_id='"+world+"'"));
                    assertEquals(List.of("인물 원문|원래 메타데이터"),rows(c,"SELECT body||'|'||(semantic_metadata->>'source') FROM worldstudio.setting_card_draft WHERE card_id='"+card+"'"));
                    if(version>=2) assertEquals(List.of("0"),rows(c,"SELECT count(*) FROM worldstudio.relationship_state")); // No automatic graph backfill.
                    if(version>=3) assertEquals(List.of("preserved-key|분석 원문😀"),rows(c,"SELECT request_key||'|'||(input_snapshot->>'text') FROM worldstudio.initial_analysis WHERE id='"+analysis+"'"));
                    if(version>=6) {
                        // 기존 세계관은 비공개·장르 없음·공개 시각 없음으로 남고, 코드·공개 시각 불변식은 DB가 지킨다.
                        assertEquals(List.of("private||"),rows(c,"SELECT visibility||'|'||coalesce(genre,'')||'|'||coalesce(published_at::text,'') FROM worldstudio.world WHERE id='"+world+"'"));
                        c.setAutoCommit(false);
                        rejects(c,"23514","UPDATE worldstudio.world SET visibility='friends' WHERE id='"+world+"'");
                        // V14가 장르 CHECK를 지운다(DEC-56). 그 뒤 장르 코드는 서비스가 genre 표로 확인하므로 DB는 값을 막지 않는다.
                        if(version<14) rejects(c,"23514","UPDATE worldstudio.world SET genre='romcom' WHERE id='"+world+"'");
                        else sql(c,"UPDATE worldstudio.world SET genre='genre-99' WHERE id='"+world+"'");
                        rejects(c,"23514","UPDATE worldstudio.world SET visibility='public' WHERE id='"+world+"'");
                        rejects(c,"23514","UPDATE worldstudio.world SET published_at=now() WHERE id='"+world+"'");
                        sql(c,"UPDATE worldstudio.world SET visibility='public',genre='sf',published_at=now() WHERE id='"+world+"'");
                        c.rollback();
                    }
                    if(version>=7) {
                        // 기존 세계관은 표지 없음으로 남고, 표지 키·형식은 함께 있거나 함께 없어야 하며 형식은 PNG·JPEG·WebP뿐이다.
                        assertEquals(List.of("|"),rows(c,"SELECT coalesce(cover_object_key,'')||'|'||coalesce(cover_content_type,'') FROM worldstudio.world WHERE id='"+world+"'"));
                        c.setAutoCommit(false);
                        rejects(c,"23514","UPDATE worldstudio.world SET cover_object_key='world-covers/a' WHERE id='"+world+"'");
                        rejects(c,"23514","UPDATE worldstudio.world SET cover_content_type='image/png' WHERE id='"+world+"'");
                        rejects(c,"23514","UPDATE worldstudio.world SET cover_object_key='world-covers/a',cover_content_type='image/gif' WHERE id='"+world+"'");
                        sql(c,"UPDATE worldstudio.world SET cover_object_key='world-covers/a',cover_content_type='image/webp' WHERE id='"+world+"'");
                        c.rollback();
                    }
                    if(version>=8) {
                        // 카드 이미지 표는 비어 있고, 이 세계관에 매인 행만 받으며 형식은 PNG·JPEG·WebP뿐이고 객체 키는 하나에 한 행이다.
                        assertEquals(List.of("0"),rows(c,"SELECT count(*) FROM worldstudio.setting_card_image"));
                        String image=id();
                        String insert="INSERT INTO worldstudio.setting_card_image(id,world_id,object_key,content_type) VALUES ('";
                        c.setAutoCommit(false);
                        rejects(c,"23503",insert+image+"','"+id()+"','world-card-images/"+image+"','image/png')");
                        rejects(c,"23514",insert+image+"','"+world+"','world-card-images/"+image+"','image/gif')");
                        sql(c,insert+image+"','"+world+"','world-card-images/"+image+"','image/webp')");
                        rejects(c,"23505",insert+id()+"','"+world+"','world-card-images/"+image+"','image/png')");
                        c.rollback();
                    }
                    if(version>=9) {
                        // 기존 세계관은 지운 표시 없이 남고, 표시만 하면 되며 다른 데이터는 그대로다(소프트 삭제).
                        assertEquals(List.of("1"),rows(c,"SELECT count(*) FROM worldstudio.world WHERE id='"+world+"' AND deleted_at IS NULL"));
                        c.setAutoCommit(false);
                        sql(c,"UPDATE worldstudio.world SET deleted_at=now() WHERE id='"+world+"'");
                        assertEquals(List.of("1"),rows(c,"SELECT count(*) FROM worldstudio.setting_card_draft WHERE world_id='"+world+"'"));
                        c.rollback();
                    }
                    if(version>=17) {
                        // 운영 제한(V17): 기존 세계관은 제한 없이 남는다.
                        assertEquals(List.of("false"),rows(c,"SELECT restricted::text FROM worldstudio.world WHERE id='"+world+"'"));
                    }
                    if(version==19) {
                        assertEquals(List.of("0"),rows(c,"SELECT count(*) FROM worldstudio.sample_seed_completion"));
                        c.setAutoCommit(false);
                        rejects(c,"23503","INSERT INTO worldstudio.sample_seed_completion(world_id) VALUES ('"+id()+"')");
                        sql(c,"INSERT INTO worldstudio.sample_seed_completion(world_id) VALUES ('"+world+"')");
                        rejects(c,"23505","INSERT INTO worldstudio.sample_seed_completion(world_id) VALUES ('"+world+"')");
                        c.rollback();c.setAutoCommit(true);
                        sql(c,"INSERT INTO worldstudio.sample_seed_completion(world_id) VALUES ('"+world+"')");
                    }
                    if(version==20) {
                        assertEquals(List.of(world),rows(c,"SELECT world_id::text FROM worldstudio.sample_seed_completion"));
                        assertEquals(List.of("0"),rows(c,"SELECT count(*) FROM worldstudio.world_restriction_notice"));
                    }
                    c.setAutoCommit(false);
                    if(version>=18) {
                        // 카드 카테고리(V18): 기본 8종이 시드로 들어가고, 카드 유형 CHECK가 없어져 서비스가 코드를 확인한다. 기존 카드는 그대로다.
                        assertEquals(List.of("character,location,organization,ability,object,rule,event,other"),rows(c,"SELECT string_agg(code,',' ORDER BY position) FROM worldstudio.card_category"));
                        sql(c,"UPDATE worldstudio.setting_card_draft SET card_type='category-01' WHERE card_id='"+card+"'");
                    } else {
                        rejects(c,"23514","UPDATE worldstudio.setting_card_draft SET card_type='category-01' WHERE card_id='"+card+"'");
                    }
                    c.rollback();
                    if(version==12) {
                        // 검토 결과 표는 비어 있고, 이 세계관에 매인 행 하나만 받는다(세계관마다 하나).
                        assertEquals(List.of("0"),rows(c,"SELECT count(*) FROM worldstudio.world_review_result"));
                        String insert="INSERT INTO worldstudio.world_review_result(world_id,result,reviewed_at) VALUES ('";
                        c.setAutoCommit(false);
                        rejects(c,"23503",insert+id()+"','{}',now())");
                        sql(c,insert+world+"','{\"findings\":[]}',now())");
                        rejects(c,"23505",insert+world+"','{}',now())");
                        c.rollback();
                        c.setAutoCommit(true);
                        sql(c,"INSERT INTO worldstudio.world_review_result(world_id,result,reviewed_at) VALUES ('"+world+"','{\"findings\":[]}',now())");
                        String ai="{\"type\":\"fact\",\"provenance\":\"ai_extraction\",\"evidence\":[{\"sourceId\":\"test\"}]}";
                        sql(c,"INSERT INTO worldstudio.initial_candidate(id,world_id,analysis_id,local_ref,content) VALUES ('"+candidate+"','"+world+"','"+analysis+"','v12-review','"+ai+"')");
                        sql(c,"INSERT INTO worldstudio.initial_decision(id,world_id,analysis_id,candidate_id,sequence,action,state,actor_id,content) VALUES ('"+decision+"','"+world+"','"+analysis+"','"+candidate+"',1,'approve','approved','"+id()+"','"+ai+"')");
                    }
                    if(version>=15) {
                        assertEquals(List.of("[]"),rows(c,"SELECT result->>'findings' FROM worldstudio.world_review_result WHERE world_id='"+world+"'"));
                        assertEquals(List.of("approve|approved|1"),rows(c,"SELECT action||'|'||state||'|'||sequence FROM worldstudio.initial_decision WHERE id='"+decision+"' AND candidate_id='"+candidate+"' AND analysis_id='"+analysis+"' AND world_id='"+world+"'"));
                    }
                }
            }
            assertEquals(0,db.studio().migrate().migrationsExecuted);
            db.studio().validate();
        }
    }

    @Test void upgradePreservesSnapshotsAndEnforcesReviewAndReservationOwnership() throws Exception {
        try(var db=new WorldStudioPostgresFixture("independent")) {
            org.flywaydb.core.Flyway.configure().configuration(db.studio().getConfiguration()).target("2").load().migrate();
            String w=id(), other=id(), a=id(), candidate=id(), decision=id(), app=id(), generated=id();
            try(var c=db.connect()) {
                sql(c,"INSERT INTO worldstudio.world(id,owner_subject) VALUES ('"+w+"','"+id()+"'),('"+other+"','"+id()+"')");
                sql(c,"INSERT INTO worldstudio.world_draft(world_id,name,description) VALUES ('"+w+"','홍길동전','원문 보존')");
            }
            assertEquals(17,db.studio().migrate().migrationsExecuted);
            db.studio().validate();
            assertEquals(0,db.studio().migrate().migrationsExecuted);
            try(var c=db.connect()) {
                c.setAutoCommit(false);
                String snapshot="{\"sources\":[{\"text\":\"홍😀길동\"}]}";
                sql(c,"INSERT INTO worldstudio.initial_analysis(id,world_id,request_key,request_hash,draft_revision,relationship_version,input_snapshot,execution_token,deadline) VALUES ('"+a+"','"+w+"','analysis-1',repeat('a',64),2,3,'"+snapshot+"','"+id()+"',now()+interval '90 seconds')");
                rejects(c,"23505","INSERT INTO worldstudio.initial_analysis SELECT '"+id()+"',world_id,request_key,request_hash,draft_revision,relationship_version,current_revision_id,input_snapshot,execution_token,deadline,execution_status,output,created_at,lock_version FROM worldstudio.initial_analysis");
                rejects(c,"23514","UPDATE worldstudio.initial_analysis SET input_snapshot='{}' WHERE id='"+a+"'");
                rejects(c,"23514","INSERT INTO worldstudio.initial_analysis(id,world_id,request_key,request_hash,draft_revision,relationship_version,input_snapshot,execution_token,deadline) VALUES ('"+id()+"','"+w+"','not/a/key',repeat('a',64),2,3,'{}','"+id()+"',now()+interval '90 seconds')");
                sql(c,"UPDATE worldstudio.initial_analysis SET execution_status='completed',output='{}' WHERE id='"+a+"'");
                String ai="{\"type\":\"fact\",\"provenance\":\"ai_extraction\",\"evidence\":[{\"sourceId\":\"test\"}]}";
                sql(c,"INSERT INTO worldstudio.initial_candidate(id,world_id,analysis_id,local_ref,content) VALUES ('"+candidate+"','"+w+"','"+a+"','fact-1','"+ai+"')");
                rejects(c,"23503","INSERT INTO worldstudio.initial_candidate(id,world_id,analysis_id,local_ref,content) VALUES ('"+id()+"','"+other+"','"+a+"','wrong-world','"+ai+"')");
                rejects(c,"23514","UPDATE worldstudio.initial_candidate SET content='{}' WHERE id='"+candidate+"'");
                sql(c,"INSERT INTO worldstudio.initial_decision(id,world_id,analysis_id,candidate_id,sequence,action,state,actor_id,content) VALUES ('"+decision+"','"+w+"','"+a+"','"+candidate+"',1,'approve','approved','"+id()+"','"+ai+"')");
                rejects(c,"23514","INSERT INTO worldstudio.initial_decision(id,world_id,analysis_id,candidate_id,sequence,action,state,actor_id,content) VALUES ('"+id()+"','"+w+"','"+a+"','"+candidate+"',2,'edit','pending','"+id()+"','"+ai+"')");
                rejects(c,"23514","DELETE FROM worldstudio.initial_decision WHERE id='"+decision+"'");
                sql(c,"INSERT INTO worldstudio.initial_application(id,world_id,analysis_id,request_key,request_hash,base_draft_revision,relationship_version,addition_payload) VALUES ('"+app+"','"+w+"','"+a+"','apply-1',repeat('b',64),2,3,'{\"replace\":false}')");
                String item="INSERT INTO worldstudio.initial_application_item(id,world_id,analysis_id,application_id,candidate_id,decision_sequence,generated_id,generated_kind) VALUES ('";
                sql(c,item+id()+"','"+w+"','"+a+"','"+app+"','"+candidate+"',1,'"+generated+"','card')");
                rejects(c,"23505",item+id()+"','"+w+"','"+a+"','"+app+"','"+candidate+"',1,'"+id()+"','card')");
                rejects(c,"23514","UPDATE worldstudio.initial_application_item SET generated_id='"+id()+"'");
                rejects(c,"23514","UPDATE worldstudio.initial_application_item SET active=false");
                rejects(c,"23514","UPDATE worldstudio.initial_application SET addition_payload='{}'");
                rejects(c,"23514","UPDATE worldstudio.initial_application SET status='applied',result_draft_revision=8");
                sql(c,"UPDATE worldstudio.initial_application SET status='unknown'");
                c.commit();
            }
            try(var c=db.connect()) {
                assertEquals(List.of(generated),rows(c,"SELECT generated_id FROM worldstudio.initial_application_item"));
                assertEquals(List.of("unknown"),rows(c,"SELECT status FROM worldstudio.initial_application"));
                assertEquals(List.of("홍😀길동"),rows(c,"SELECT input_snapshot#>>'{sources,0,text}' FROM worldstudio.initial_analysis"));
                assertEquals(List.of("원문 보존"),rows(c,"SELECT description FROM worldstudio.world_draft WHERE world_id='"+w+"'"));
                c.setAutoCommit(false);
                String app2=id();
                String second="INSERT INTO worldstudio.initial_application(id,world_id,analysis_id,request_key,request_hash,base_draft_revision,relationship_version,addition_payload) VALUES ('"+app2+"','"+w+"','"+a+"','apply-2',repeat('c',64),3,4,'{\"replace\":false}')";
                rejects(c,"23505",second);
                var completed=c.setSavepoint();
                sql(c,"UPDATE worldstudio.initial_application SET status='applied',result_draft_revision=3");
                rejects(c,"23514","UPDATE worldstudio.initial_application SET status='unknown',result_draft_revision=NULL");
                sql(c,second);
                rejects(c,"23505","INSERT INTO worldstudio.initial_application_item(id,world_id,analysis_id,application_id,candidate_id,decision_sequence,generated_id,generated_kind) VALUES ('"+id()+"','"+w+"','"+a+"','"+app2+"','"+candidate+"',1,'"+id()+"','card')");
                c.rollback(completed);
                sql(c,"UPDATE worldstudio.initial_application SET status='failed'");
                sql(c,"UPDATE worldstudio.initial_application_item SET active=false");
                c.commit();
                assertEquals(List.of(generated),rows(c,"SELECT generated_id FROM worldstudio.initial_application_item"));
            }
        }
    }
    @Test void upgradeV4PreservesOldDecisionWithoutInventingRequestMetadata() throws Exception {
        try(var db=new WorldStudioPostgresFixture("independent")) {
            org.flywaydb.core.Flyway.configure().configuration(db.studio().getConfiguration()).target("4").load().migrate();
            String w=id(), a=id(), candidate=id(), decision=id();
            try(var c=db.connect()) {
                sql(c,"INSERT INTO worldstudio.world(id,owner_subject) VALUES ('"+w+"','"+id()+"')");
                sql(c,"INSERT INTO worldstudio.initial_analysis(id,world_id,request_key,request_hash,draft_revision,relationship_version,input_snapshot,execution_token,deadline) VALUES ('"+a+"','"+w+"','old',repeat('a',64),0,0,'{}','"+id()+"',now()+interval '90 seconds')");
                String content="{\"type\":\"fact\",\"provenance\":\"ai_extraction\",\"evidence\":[{\"sourceId\":\"old\"}]}";
                sql(c,"INSERT INTO worldstudio.initial_candidate(id,world_id,analysis_id,local_ref,content) VALUES ('"+candidate+"','"+w+"','"+a+"','old','"+content+"')");
                sql(c,"INSERT INTO worldstudio.initial_decision(id,world_id,analysis_id,candidate_id,sequence,action,state,actor_id,content) VALUES ('"+decision+"','"+w+"','"+a+"','"+candidate+"',1,'approve','approved','"+id()+"','"+content+"')");
            }
            assertEquals(15,db.studio().migrate().migrationsExecuted);
            db.studio().validate();
            try(var c=db.connect()) {
                assertEquals(List.of(decision),rows(c,"SELECT id FROM worldstudio.initial_decision WHERE request_key IS NULL AND request_hash IS NULL AND comment IS NULL AND sequence=1 AND state='approved'"));
                c.setAutoCommit(false);
                rejects(c,"23514","UPDATE worldstudio.initial_decision SET comment='invented'");
                rejects(c,"23514","DELETE FROM worldstudio.initial_decision");
            }
        }
    }

    /** DEC-56: V14가 장르 CHECK를 지우고 옛 영문 코드 일곱 개를 Content 장르 코드로 바꾼다. 그 밖의 값(장르 없음)은 건드리지 않는다. */
    @Test void upgradeV14ConvertsLegacyGenreCodesAndDropsTheCheck() throws Exception {
        try(var db=new WorldStudioPostgresFixture("independent")) {
            org.flywaydb.core.Flyway.configure().configuration(db.studio().getConfiguration()).target("12").load().migrate();
            String none=id();
            try(var c=db.connect()) {
                for(String legacy : new String[]{"fantasy","wuxia","romance","modern","sf","mystery","classic"})
                    sql(c,"INSERT INTO worldstudio.world(id,owner_subject,genre) VALUES ('"+id()+"','"+id()+"','"+legacy+"')");
                sql(c,"INSERT INTO worldstudio.world(id,owner_subject) VALUES ('"+none+"','"+id()+"')");
            }
            assertEquals(7,db.studio().migrate().migrationsExecuted); // V14~V20
            db.studio().validate();
            assertEquals(0,db.studio().migrate().migrationsExecuted);
            try(var c=db.connect()) {
                assertEquals(List.of("genre-01","genre-03","genre-06","genre-10","genre-14","genre-18","genre-28"),
                    rows(c,"SELECT genre FROM worldstudio.world WHERE genre IS NOT NULL ORDER BY genre"));
                assertEquals(List.of(""),rows(c,"SELECT coalesce(genre,'') FROM worldstudio.world WHERE id='"+none+"'"));
                sql(c,"UPDATE worldstudio.world SET genre='genre-31' WHERE id='"+none+"'");
            }
        }
    }
}
