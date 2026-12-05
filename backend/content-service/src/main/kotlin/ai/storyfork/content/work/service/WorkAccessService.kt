package ai.storyfork.content.work.service

import ai.storyfork.content._common.exception.*
import ai.storyfork.content._common.helper.*
import org.springframework.stereotype.Service
import org.springframework.transaction.annotation.Transactional
import org.springframework.beans.factory.annotation.Qualifier
import jakarta.persistence.EntityManager
import ai.storyfork.content.work.repository.*
import ai.storyfork.content.work.service.dto.*
import ai.storyfork.content.episode.repository.*
import ai.storyfork.content.episode_version.repository.*
import ai.storyfork.content.publication.repository.*
import ai.storyfork.content.fork.repository.*
import ai.storyfork.content.fork.service.dto.*
import ai.storyfork.content.serial.domain.SERIAL_LOCKED
import ai.storyfork.content.serial.domain.SERIAL_LOCKED_MESSAGE
import ai.storyfork.content.serial.repository.AiSerialRepository

@Service
@Transactional(transactionManager="contentTransactionManager")
class WorkAccessService(
    private val works: WorkRepository,
    private val worlds: WorkWorldHistoryRepository,
    private val visibility: WorkPublicationHistoryRepository,
    private val policies: ForkPolicyHistoryRepository,
    private val selectedPolicyEpisodes: ForkPolicyEpisodeRepository,
    private val forks: ForkRepository,
    private val checkpoints: CheckpointRepository,
    private val episodes: EpisodeRepository,
    private val versions: EpisodeVersionRepository,
    private val serials: AiSerialRepository,
    @Qualifier("contentEntityManager") private val em: EntityManager,
) {

    fun get(id: String): WorkAccessResult {
        val w=works.findById(id).orElse(null) ?: throw ContentFailure(404,"작품을 찾을 수 없어요.")
        val policy=policies.findFirstByWorkIdOrderByRevisionNoDesc(id)
        val f=forks.findById(id).orElse(null)
        val source=f?.let {
            val cp=checkpoints.findById(it.sourceCheckpointId).orElseThrow()
            val episode=episodes.findById(cp.episodeId).orElseThrow()
            val version=versions.findById(cp.basisEpisodeVersionId).orElseThrow()
            // 원작이 삭제돼도 원작 행·체크포인트는 그대로 남아 있어 같은 값을 읽고, 삭제 여부만 deleted로 알린다(DEC-42).
            SourceResponse(it.sourceWorkId,it.sourceTitle,episode.sequence,version.revisionNo,it.direction,
                it.confirmedPolicyHistoryId?.let { pid -> policies.findById(pid).orElseThrow().revisionNo },it.conditionsConfirmedAt?.toString(),
                works.findById(it.sourceWorkId).orElseThrow().deletedAt!=null)
        }
        return WorkAccessResult(w.id,w.ownerId,w.title,w.description,w.revision,
            worlds.findFirstByWorkIdOrderByRevisionNoDesc(id)?.worldId ?: throw ContentFailure(409,"작품의 세계관 연결이 없어요."),
            visibility.findFirstByWorkIdOrderByRevisionNoDesc(id)?.visibility ?: "private",
            policy?.allowCreation ?: false,policy?.allowPublication ?: false,source,w.restricted,w.deletedAt!=null,w.worldStudioId!=null)
    }
    /**
     * [get]을 작품 id 묶음으로 한 번에 읽는다(공개 목록용, NV-09). 작품마다 읽지 않아 작품 수가 늘어도 SQL 문 수가 같다.
     * 결과는 [ids] 순서이고 없는 작품은 뺀다. 판정·응답은 [get]과 같다(세계관 연결이 없으면 409).
     */
    fun getAll(ids: Collection<String>): List<WorkAccessResult> {
        val rows=works.findAllById(ids).associateBy {it.id}
        // 이력은 revisionNo 순으로 정렬해 키로 모으면 작품마다 마지막(가장 큰 revisionNo)이 남는다.
        val policy=policies.findAllByWorkIdIn(ids).sortedBy {it.revisionNo}.associateBy {it.workId}
        val world=worlds.findAllByWorkIdIn(ids).sortedBy {it.revisionNo}.associateBy {it.workId}
        val shown=visibility.findAllByWorkIdIn(ids).sortedBy {it.revisionNo}.associateBy {it.workId}
        val fork=forks.findAllById(ids)
        val checkpoint=checkpoints.findAllById(fork.map {it.sourceCheckpointId}).associateBy {it.id}
        val episode=episodes.findAllById(checkpoint.values.map {it.episodeId}).associateBy {it.id}
        val version=versions.findAllById(checkpoint.values.map {it.basisEpisodeVersionId}).associateBy {it.id}
        val confirmed=policies.findAllById(fork.mapNotNull {it.confirmedPolicyHistoryId}).associateBy {it.id}
        val sources=works.findAllById(fork.map {it.sourceWorkId}).associateBy {it.id}
        val sourceOf=fork.associate {f ->
            val cp=checkpoint.getValue(f.sourceCheckpointId)
            f.workId to SourceResponse(f.sourceWorkId,f.sourceTitle,episode.getValue(cp.episodeId).sequence,version.getValue(cp.basisEpisodeVersionId).revisionNo,f.direction,
                f.confirmedPolicyHistoryId?.let {pid -> confirmed.getValue(pid).revisionNo},f.conditionsConfirmedAt?.toString(),sources.getValue(f.sourceWorkId).deletedAt!=null)
        }
        return ids.mapNotNull {id ->
            val w=rows[id] ?: return@mapNotNull null
            val p=policy[id]
            WorkAccessResult(w.id,w.ownerId,w.title,w.description,w.revision,
                world[id]?.worldId ?: throw ContentFailure(409,"작품의 세계관 연결이 없어요."),
                shown[id]?.visibility ?: "private",
                p?.allowCreation ?: false,p?.allowPublication ?: false,sourceOf[id],w.restricted,w.deletedAt!=null,w.worldStudioId!=null)
        }
    }
    fun forkable(id: String, published: List<Int>): List<Int> {
        val policy=policies.findFirstByWorkIdOrderByRevisionNoDesc(id) ?: return emptyList()
        val selected=if(policy.episodeScope=="selected") selectedPolicyEpisodes.findAllByPolicyHistoryId(policy.id).map {it.episodeId} else emptyList()
        val rows=episodes.findAllById(selected+listOfNotNull(policy.startEpisodeId)).filter {it.workId==id}
        return ai.storyfork.content.work.domain.forkableEpisodes(policy.allowCreation,policy.episodeScope,
            rows.find {it.id==policy.startEpisodeId}?.sequence,rows.filter {it.id in selected}.map {it.sequence},published)
    }
    /**
     * [forkable]을 작품 id 묶음으로 한 번에 계산한다(공개 목록용, NV-09). [published]는 작품 id → 독자에게 보이는 발행 회차 번호이고, 결과도 같은 키다.
     */
    fun forkableAll(published: Map<String, List<Int>>): Map<String, List<Int>> {
        val policy=policies.findAllByWorkIdIn(published.keys).sortedBy {it.revisionNo}.associateBy {it.workId}
        val chosen=selectedPolicyEpisodes.findAllByPolicyHistoryIdIn(policy.values.filter {it.episodeScope=="selected"}.map {it.id}).groupBy {it.policyHistoryId}
        val rows=episodes.findAllById(chosen.values.flatten().map {it.episodeId}+policy.values.mapNotNull {it.startEpisodeId}).associateBy {it.id}
        return published.mapValues {(id,numbers) ->
            val p=policy[id] ?: return@mapValues emptyList()
            val selected=chosen[p.id].orEmpty().map {it.episodeId}
            val mine=(selected+listOfNotNull(p.startEpisodeId)).mapNotNull {rows[it]}.filter {it.workId==id}
            ai.storyfork.content.work.domain.forkableEpisodes(p.allowCreation,p.episodeScope,
                mine.find {it.id==p.startEpisodeId}?.sequence,mine.filter {it.id in selected}.map {it.sequence},numbers)
        }
    }
    fun own(id: String, owner: String): WorkAccessResult {
        checkContent(owner.isNotBlank() && owner.length<=200,401,"서버 인증이 필요합니다.")
        lockScope(id)
        return get(id).also { checkContent((it.ownerId==owner || ai.storyfork.content.auth.config.operatorReading()) && !it.deleted,404,"작품을 찾을 수 없어요.") }
    }
    fun published(id: String): WorkAccessResult {
        return get(id).also { checkContent(it.publiclyVisible() || (ai.storyfork.content.auth.config.operatorReading() && !it.deleted),404,"공개 작품을 찾을 수 없어요.") }
    }
    fun lockScope(id: String) = lockScopes(listOf(id))
    fun lockScopes(ids: Collection<String>) {
        // Flush changes already protected by this transaction before refreshing cached rows.
        em.flush()
        val sources=forks.findAllById(ids)
        val scope=(ids+sources.map {it.sourceWorkId}).distinct().sorted()
        works.lockAll(scope).forEach(em::refresh)
        sources.forEach(em::refresh)
    }
    /**
     * AI 자율 집필이 켜져 있는 동안(집필 방식 autonomous = ai_serial.enabled)은 소유자가 1화만 직접 쓸 수 있다(409 SERIAL_LOCKED, 계약 'AI 자율 집필 = 집필 방식').
     * 이 함수는 회차를 가리지 않는 쓰기(원고 가져오기, 이미 회차가 있을 때의 새 회차)가 소유 확인([own]) 뒤에 부르고, 켜져 있으면 막는다. 회차 단위 쓰기는 [requireEpisodeWritable]을 쓴다.
     * 자율 연재 실행 자신의 저장은 이 함수를 부르지 않는 전용 진입점(...ForSerial)을 쓴다. 작품 정보·표지·분기 정책·세계관·댓글은 원고가 아니라서 막지 않는다.
     */
    fun requireManuscriptWritable(id: String) {
        if (serials.findById(id).orElse(null)?.enabled == true) throw ContentFailure(409, SERIAL_LOCKED_MESSAGE, SERIAL_LOCKED)
    }
    /** 회차 단위 쓰기가 자기 대상 회차 번호로 부른다: AI 자율 집필 중에도 1화는 직접 쓸 수 있고 2화부터는 [requireManuscriptWritable]이다. */
    fun requireEpisodeWritable(id: String, number: Int) {
        if (number != 1) requireManuscriptWritable(id)
    }
    fun requireRevision(work: WorkAccessResult, expected: Int) = checkContent(work.revision==expected,409,"원고가 변경됐어요. 최신 데이터를 불러와 주세요.")

}
