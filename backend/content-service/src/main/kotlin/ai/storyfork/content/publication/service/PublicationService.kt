package ai.storyfork.content.publication.service

import ai.storyfork.content._common.exception.*
import ai.storyfork.content._common.helper.*
import org.springframework.stereotype.Service
import org.springframework.transaction.annotation.Transactional
import org.springframework.beans.factory.annotation.Qualifier
import jakarta.persistence.EntityManager
import java.time.Instant
import org.slf4j.LoggerFactory
import org.springframework.context.annotation.Lazy
import org.springframework.transaction.support.TransactionSynchronization
import org.springframework.transaction.support.TransactionSynchronizationManager
import ai.storyfork.content.work.entity.*
import ai.storyfork.content.work.repository.*
import ai.storyfork.content.work.service.dto.*
import ai.storyfork.content.episode.entity.*
import ai.storyfork.content.episode.domain.restrictedInherited
import ai.storyfork.content.episode.repository.*
import ai.storyfork.content.episode.service.dto.*
import ai.storyfork.content.episode_version.entity.EpisodeVersionEntity
import ai.storyfork.content.episode_version.repository.*
import ai.storyfork.content.publication.entity.*
import ai.storyfork.content.publication.repository.*
import ai.storyfork.content.publication.service.dto.*

@Service
@Transactional(transactionManager="contentTransactionManager")
class PublicationService(
    private val access: ai.storyfork.content.work.service.WorkAccessService,
    private val episodeService: ai.storyfork.content.episode.service.EpisodeService,
    private val episodes: EpisodeRepository,
    private val current: EpisodeCurrentRepository,
    private val versions: EpisodeVersionRepository,
    private val events: PublicationEventRepository,
    private val visibility: WorkPublicationHistoryRepository,
    private val rights: WorkRightsDeclarationRepository,
    private val drafts: EpisodeDraftRepository,
    private val works: WorkRepository,
    private val policies: ForkPolicyHistoryRepository,
    private val selectedPolicyEpisodes: ForkPolicyEpisodeRepository,
    private val interests: ai.storyfork.content.interest.service.WorkInterestService,
    /** 순환(PublicationService → PreprocessingService → ManuscriptBuildService → WorkWorldService → PublicationService)을 끊으려고 처음 쓸 때 가져온다. */
    @Lazy private val preprocessing: ai.storyfork.content.preprocessing.service.PreprocessingService,
    @Qualifier("contentEntityManager") private val em: EntityManager,
) {
    private val log = LoggerFactory.getLogger(javaClass)

    fun publishedEpisodes(id: String): PublishedEpisodeListResponse {
        em.flush()
        val rows=current.findAllByWorkIdOrderBySequence(id)
        rows.forEach(em::refresh)
        val byId=versions.findAllById(rows.mapNotNull {it.publishedVersionId}).associateBy {it.id}
        return PublishedEpisodeListResponse(rows.mapNotNull { row -> byId[row.publishedVersionId]?.let {v -> episode(row,v)}})
    }
    /** 독자가 열 수 있는 발행 버전 한 건만 읽는다. 상속 회차도 현재 발행 버전을 따른다. */
    fun readerEpisode(id: String, number: Int): PublishedEpisodeResponse {
        em.flush()
        val row = current.findByWorkIdAndSequence(id, number) ?: throw ContentFailure(404,"공개 회차를 찾을 수 없어요.")
        em.refresh(row)
        val version = row.readerVersionId?.let { versions.findById(it).orElse(null) } ?: throw ContentFailure(404,"공개 회차를 찾을 수 없어요.")
        return episode(row, version)
    }
    /**
     * [publishedEpisodes]를 작품 id 묶음으로 한 번에 읽는다(공개 목록용, NV-09). 작품마다 읽지 않아 작품 수가 늘어도 SQL 문 수가 같다.
     * 발행 회차가 없는 작품은 빈 목록이다. 읽기만 하는 요청 경로라 행을 하나씩 새로고침하지 않는다.
     */
    fun publishedEpisodes(ids: Collection<String>): Map<String, List<PublishedEpisodeResponse>> {
        em.flush()
        val rows=current.findAllByWorkIdInOrderBySequence(ids).groupBy {it.workId}
        val byId=versions.findAllById(rows.values.flatten().mapNotNull {it.publishedVersionId}).associateBy {it.id}
        return ids.associateWith {id -> rows[id].orEmpty().mapNotNull {row -> byId[row.publishedVersionId]?.let {v -> episode(row,v)}}}
    }
    private fun episode(row: EpisodeCurrentEntity, v: EpisodeVersionEntity) =
        PublishedEpisodeResponse(row.sequence,v.revisionNo,v.contentVersionId,v.title,if(restrictedInherited(row.inherited,row.restricted)) "" else v.content,row.inherited,v.authorNote,row.restricted)
    /** 작품별 마지막 발행 시각이다(방금 업데이트 랭킹). 발행 기록이 없는 작품은 맵에 담지 않는다. */
    fun lastPublished(): Map<String, Instant> = events.lastPublishedByWork().associate { row -> row[0] as String to row[1] as Instant }
    /** 공개를 중단해도 이미 사용한 회차 번호는 다시 쓰지 않는다. */
    fun nextEpisodeNumber(id: String): Int {
        em.flush()
        val rows=current.findAllByWorkIdOrderBySequence(id)
        rows.forEach(em::refresh)
        return (rows.filter {it.publishedVersionId!=null || it.publicationStatus=="suspended"}.maxOfOrNull {it.sequence} ?: 0)+1
    }
    fun history(id: String): PublicationListResponse {
        val numbers=episodes.findAllByWorkIdOrderBySequence(id).associateBy {it.id}
        val vs=versions.findAllByEpisodeIdInOrderByCreatedAtAscIdAsc(numbers.keys).associateBy {it.id}
        return PublicationListResponse(events.findAllByEpisodeVersionIdInOrderByOccurredAtAscIdAsc(vs.keys)
            .filter {it.action in setOf("publish","replace","unpublish","republish") && it.outcome=="applied"}.map {p ->
                val v=vs.getValue(p.episodeVersionId)
                PublicationResponse(numbers.getValue(v.episodeId).sequence,v.contentVersionId,p.occurredAt.toString(),p.action)
            })
    }
    fun publishEpisode(id: String, owner: String, number: Int, data: PublishRequest): EpisodeResponse {
        publishVersion(id,owner,number,data.versionId,data.rightsConfirmed,data.revision,"manual")
        return episodeService.read(id,owner,number)
    }

    fun publishScheduled(id: String, owner: String, number: Int, versionId: String) {
        publishVersion(id,owner,number,versionId,true,null,"scheduled")
    }

    private fun publishVersion(id: String, owner: String, number: Int, versionId: String?, rightsConfirmed: Boolean, revision: Int?, trigger: String) {
        val w=access.own(id,owner)
        // 예약 실행(scheduled)은 켜기 전에 소유자가 등록한 발행을 이행하는 경로(자율 연재의 자기 발행 포함)라 잠그지 않는다. 사람이 누르는 발행만 막는다.
        if(trigger=="manual") access.requireEpisodeWritable(id,number)
        val e=episodeService.read(id,owner,number)
        checkContent(!e.inherited,403,"원작 기준 회차는 수정할 수 없어요.")
        checkContent(revision==null || e.draft.revision==revision,409,"다른 편집이 저장됐어요. 최신 원고를 불러와 주세요.")
        val v=e.versions.find {it.id==versionId} ?: throw ContentFailure(409,"이 회차의 저장 버전을 먼저 선택해 주세요.")
        checkContent(rightsConfirmed && v.body.isNotBlank(),message="공개 권리와 저장된 원고를 확인해 주세요.")
        checkContent(number<=nextEpisodeNumber(id),409,"앞 회차부터 순서대로 공개해 주세요.")
        checkForkPublication(w)
        val action=if(e.publishedVersionId!=null) "replace" else if(e.publicationStatus=="suspended") "republish" else "publish"
        val updateWorld=action!="replace" || e.publishedVersionId!=v.id
        apply(id,owner,number,v.id,action,trigger,updateWorld)
    }
    fun publishCurrent(id: String, owner: String, data: PublishRequest) {
        val w=access.own(id,owner)
        val number=nextEpisodeNumber(id)
        // 작품 단위 발행은 대상 회차(마지막 발행+1)로 잠금을 묻는다: 발행된 회차가 없어 1화가 대상이면 AI 자율 집필 중에도 된다.
        access.requireEpisodeWritable(id,number)
        access.requireRevision(w,data.revision)
        val episode=episodes.findByWorkIdAndSequence(id,number) ?: throw ContentFailure(409,"현재 작성 회차가 없어요.")
        val v=data.versionId?.let { versions.findByEpisodeIdAndContentVersionId(episode.id,it) }
        checkContent(v!=null && v.isSaved,409,"현재 작성 회차의 저장 버전을 명시적으로 선택해 주세요.")
        checkContent(data.rightsConfirmed && v!!.content.isNotBlank(),message="원고를 작성하고 공개 권리를 확인해 주세요.")
        checkForkPublication(w)
        apply(id,owner,number,v!!.contentVersionId)
        if(w.source==null) {
            val last=policies.findFirstByWorkIdOrderByRevisionNoDesc(id)
            if(last==null || last.allowCreation!=data.allowFork || last.allowPublication!=data.allowForkPublication) {
                val revision=(last?.revisionNo ?: -1)+1
                val policyId=contentKey("policy",id,revision.toString())
                policies.saveAndFlush(ForkPolicyHistoryEntity(id=policyId,workId=id,allowCreation=data.allowFork,allowPublication=data.allowForkPublication,revisionNo=revision,episodeScope=last?.episodeScope ?: "all",startEpisodeId=last?.startEpisodeId))
                if(last?.episodeScope=="selected") selectedPolicyEpisodes.saveAll(selectedPolicyEpisodes.findAllByPolicyHistoryId(last.id).map {ForkPolicyEpisodeEntity(policyId,it.episodeId,id)})
            }
        }
        val next=number+1
        val row=episodes.findByWorkIdAndSequence(id,next) ?: episodes.saveAndFlush(EpisodeEntity(id=contentId(),workId=id,sequence=next))
        val d=drafts.findById(row.id).orElse(null) ?: EpisodeDraftEntity(episodeId=row.id,title="새 회차",content="")
        d.editRevision=works.findById(id).orElseThrow().revision
        drafts.save(d)
    }
    /** 기존 발행본만 중단·재공개한다. 새 저장 버전으로 바꾸려면 발행 API를 사용한다. */
    fun visibility(id: String, owner: String, number: Int, data: PublicationVisibilityRequest): EpisodeResponse {
        val w=access.own(id,owner)
        access.requireEpisodeWritable(id,number)
        val e=episodeService.read(id,owner,number)
        checkContent(!e.inherited,403,"원작 기준 회차는 변경할 수 없어요.")
        checkContent(e.draft.revision==data.revision,409,"회차가 변경됐어요. 다시 불러와 주세요.")
        checkContent(if(data.visible) e.publicationStatus=="suspended" else e.publishedVersionId!=null,409,"공개 상태가 변경됐어요. 다시 불러와 주세요.")
        if(data.visible) {
            checkContent(data.rightsConfirmed,message="공개 권리를 확인해 주세요.")
            checkForkPublication(w)
        }
        val version=if(data.visible) history(id).items.lastOrNull {it.episode==number}?.takeIf {it.action=="unpublish"}?.versionId else e.publishedVersionId
        checkContent(version!=null,409,"중단했던 발행본을 확인할 수 없어요.")
        apply(id,owner,number,version!!,if(data.visible) "republish" else "unpublish")
        return episodeService.read(id,owner,number)
    }
    private fun checkForkPublication(w: WorkAccessResult) {
        checkContent(!w.restricted,403,"권리 제한 중인 작품은 공개할 수 없어요.")
        // 비공개인 Fork는 최초 공개든 공개 중단 뒤 재공개든 원작의 현재 허용을 따른다. 원작이 삭제돼도 허용 설정은 그대로 따른다(문서에 삭제 예외 없음).
        if(w.source!=null && w.visibility!="public") checkContent(access.get(w.source.workId).allowForkPublication,403,"원작이 분기 작품의 공개를 허용하지 않아요.")
    }
    private fun apply(id: String, owner: String, number: Int, version: String, action: String = "publish",
                      trigger: String = "manual", updateWorld: Boolean = action == "publish") {
        val row=episodes.findByWorkIdAndSequence(id,number) ?: throw ContentFailure(404,"회차를 찾을 수 없어요.")
        val v=versions.findByEpisodeIdAndContentVersionId(row.id,version) ?: throw ContentFailure(409,"저장 버전을 확인해 주세요.")
        if(action!="unpublish") episodeService.requireImageReferences(id,number,v.content)
        if(action=="publish") interests.episodePublished(id,owner,number)
        events.saveAndFlush(PublicationEventEntity(id=contentId(),episodeVersionId=v.id,actorId=owner,action=action,outcome="applied",triggerKind=trigger))
        if(action!="unpublish") {
            val currentVisibility=visibility.findFirstByWorkIdOrderByRevisionNoDesc(id)
            if(currentVisibility?.visibility!="public") visibility.save(WorkPublicationHistoryEntity(id=contentId(),workId=id,revisionNo=(currentVisibility?.revisionNo ?: -1)+1,visibility="public"))
            rights.save(WorkRightsDeclarationEntity(id=contentId(),workId=id,memberId=owner,noticeVersion="publication-rights-v1",response="confirmed"))
        }
        val draft=drafts.findById(row.id).orElse(null)
        if(draft!=null) draft.editRevision++ else row.draftRevisionFloor=maxOf(0,row.draftRevisionFloor)+1
        works.findById(id).orElseThrow().revision++
        em.flush()
        if(updateWorld) updateWorldAfterCommit(id,owner,v.id,allowInitial=action=="publish")
    }

    /**
     * 첫 발행, 발행본의 버전 교체, 공개 중단 뒤 발행 API로 다시 발행이 커밋되면 세계관 초안 업데이트 접수를 시도한다.
     * 세계관이 없거나 최초 구축을 다시 접수할 수 있는 경우에는 첫 발행만 최초 구축까지 시도한다.
     * 조건 검사와 접수는 [ai.storyfork.content.preprocessing.service.PreprocessingService.startUpdate]가 하고 접수하지 않거나 실패해도 발행은 그대로 성공이라
     * 커밋 뒤 콜백에서 예외가 번지지 않게 막고 결과 코드만 로그에 남긴다(원고 금지). 트랜잭션이 없으면(단위 시험) 바로 시도한다.
     * ponytail: AI 접수 호출(읽기 제한 10초)을 발행 요청 스레드에서 한다. 발행 응답이 느려지면 별도 실행기로 넘긴다.
     */
    private fun updateWorldAfterCommit(id: String, owner: String, versionId: String, allowInitial: Boolean) {
        val attempt = {
            try { log.info("세계관 자동 접수: work={} result={}", id, preprocessing.startUpdate(id, owner, versionId, allowInitial)) }
            catch (e: RuntimeException) { log.warn("세계관 자동 접수 실패: work={} reason={}", id, e.javaClass.simpleName) }
        }
        if (TransactionSynchronizationManager.isSynchronizationActive())
            TransactionSynchronizationManager.registerSynchronization(object : TransactionSynchronization { override fun afterCommit() = attempt() })
        else attempt()
    }

}
