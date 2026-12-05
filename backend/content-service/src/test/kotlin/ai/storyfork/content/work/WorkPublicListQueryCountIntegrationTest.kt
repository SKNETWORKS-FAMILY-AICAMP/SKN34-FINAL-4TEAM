package ai.storyfork.content.work

import ai.storyfork.content.auth.client.CoreAuthClient
import ai.storyfork.content.auth.service.CoreNicknameService
import ai.storyfork.content.fixture.ContentTestConfig
import ai.storyfork.content.fixture.ContentTestDriver
import ai.storyfork.content.fixture.DraftRequest
import ai.storyfork.content.fixture.ForkRequest
import ai.storyfork.content.fixture.PublishRequest
import ai.storyfork.content.work.service.WorkService
import ai.storyfork.content.work.service.dto.CreateWorkRequest
import jakarta.persistence.EntityManagerFactory
import java.util.UUID
import org.hibernate.SessionFactory
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.BeforeEach
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable
import org.mockito.ArgumentMatchers
import org.mockito.Mockito.`when`
import org.springframework.beans.factory.annotation.Autowired
import org.springframework.beans.factory.annotation.Qualifier
import org.springframework.boot.test.context.SpringBootTest
import org.springframework.context.annotation.Import
import org.springframework.test.context.bean.override.mockito.MockitoBean

/**
 * 익명 공개 작품 목록·랭킹이 작품 수에 비례해 SQL을 실행하지 않는지 실제 PostgreSQL에서 센다(보안 점검 NV-09). TEST_CONTENT_DATABASE_URL이 있을 때만 실행한다.
 * DB는 다른 테스트의 작품과 공유하므로 절대 개수는 보지 않고, 같은 호출을 작품(공개·비공개)을 더하기 전과 뒤에 보내 실행된 SQL 문 수가 같은지 비교한다.
 */
@SpringBootTest(webEnvironment=SpringBootTest.WebEnvironment.RANDOM_PORT,properties=[
    "DATABASE_URL=\${TEST_CONTENT_DATABASE_URL}",
    "DATABASE_USER=content_test","DATABASE_PASSWORD=",
    "CONTENT_CORE_AUTH_TOKEN=content-test-service-credential-at-least-32",
])
@Import(ContentTestConfig::class)
@EnabledIfEnvironmentVariable(named="TEST_CONTENT_DATABASE_URL",matches=".+")
class WorkPublicListQueryCountIntegrationTest {
    @MockitoBean lateinit var core: CoreAuthClient
    @MockitoBean lateinit var nicknames: CoreNicknameService
    @Autowired lateinit var works: WorkService
    @Autowired lateinit var driver: ContentTestDriver
    @Autowired @Qualifier("contentEntityManagerFactory") lateinit var factory: EntityManagerFactory
    private val owner="query-count-owner-"+UUID.randomUUID()

    @BeforeEach fun coreNicknames() {
        `when`(nicknames.nicknames(ArgumentMatchers.anyCollection<String>())).thenAnswer {call -> (call.arguments[0] as Collection<*>).associate {it as String to "작가"}}
    }

    private fun work(title: String,publish: Boolean,owner: String=this.owner): String {
        val id=works.create(owner,CreateWorkRequest(title,"소개","ORIGINAL",listOf("판타지"),listOf("태그"),true)).id
        if(publish) {
            val draft=driver.edit(id,owner,DraftRequest("1화","본문",0))
            driver.publish(id,owner,PublishRequest(draft.revision,true,true,true,driver.history(id,owner).versions.last().id))
        }
        return id
    }

    /** [call]이 실행한 SQL 문 수다. 스케줄러가 같은 DB를 건드릴 수 있어 세 번 재서 가장 작은 값을 쓴다(잡음은 더하기만 한다). */
    private fun statements(call: () -> Any): Long {
        val statistics=factory.unwrap(SessionFactory::class.java).statistics
        statistics.isStatisticsEnabled=true
        return (1..3).minOf {statistics.clear();call();statistics.prepareStatementCount}
    }

    @Test fun `the public list runs the same number of statements however many public and private works exist`() {
        repeat(3) {work("질의 공개 ${it}",true);work("질의 비공개 ${it}",false)}
        // Fork도 한 건 섞어 Fork 경로(체크포인트·원작 조회)가 함께 세어지게 한다.
        driver.fork(work("질의 원작",true),"query-count-fork-owner",ForkRequest(1,"질의 포크"))
        val before=statements {works.publicList(null,null,null)}

        repeat(10) {work("질의 공개 추가 ${it}",true);work("질의 비공개 추가 ${it}",false)}
        val after=statements {works.publicList(null,null,null)}

        assertEquals(before,after,"공개·비공개 작품을 열 개씩 더했더니 목록 한 번의 SQL 문 수가 $before → $after 로 달라졌다")
    }

    @Test fun `each work in the batched public list equals its single public detail`() {
        val original=work("일치 원작",true)
        val forkOwner="query-count-fork-owner-"+UUID.randomUUID()
        val fork=driver.fork(original,forkOwner,ForkRequest(1,"일치 포크")).id
        val draft=driver.edit(fork,forkOwner,DraftRequest("2화","포크 본문",driver.read(fork,forkOwner).draft!!.revision))
        driver.publish(fork,forkOwner,PublishRequest(draft.revision,true,true,true,driver.history(fork,forkOwner).versions.last().id))
        val plain=work("일치 단독",true)
        work("일치 비공개",false)
        val mine=listOf(plain,fork,original)

        val listed=works.publicList(null,null,null).items.filter {it.id in mine}

        assertEquals(mine,listed.map {it.id},"최신순으로 세 작품이 모두 나와야 한다")
        assertNotNull(listed.single {it.id==fork}.source,"Fork 응답의 원작 정보가 있어야 한다")
        assertEquals(listOf(1),listed.single {it.id==original}.forkableEpisodes,"원작의 분기 가능 회차가 채워져야 한다")
        assertEquals(listOf("판타지"),listed.first().genres)
        assertEquals(listOf("태그"),listed.first().hashtags)
        // 단건 공개 상세는 작품마다 읽는 기존 경로다. 묶음으로 읽은 목록 항목이 그것과 한 필드도 다르지 않아야 한다(상세만 채우는 episodeViews는 뺀다).
        listed.forEach {assertEquals(works.publicRead(it.id).copy(episodeViews=null),it)}
    }

    @Test fun `the newest ranking runs the same number of statements however many private works are newer`() {
        repeat(3) {work("랭킹 공개 ${it}",true)}
        repeat(3) {work("랭킹 비공개 ${it}",false)}
        val before=statements {works.rankings("latest",null,null,"3")}

        repeat(10) {work("랭킹 비공개 추가 ${it}",false)}
        val after=statements {works.rankings("latest",null,null,"3")}

        assertEquals(before,after,"더 최신인 비공개 작품을 열 개 더했더니 랭킹 한 번의 SQL 문 수가 $before → $after 로 달라졌다")
    }
}
