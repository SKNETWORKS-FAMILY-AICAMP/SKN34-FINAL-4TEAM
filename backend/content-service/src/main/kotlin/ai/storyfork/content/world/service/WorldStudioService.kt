package ai.storyfork.content.world.service

import ai.storyfork.content.world.domain.WorldLimits
import ai.storyfork.content.world.domain.WorldConflict
import ai.storyfork.content.world.domain.WorldNotFound
import ai.storyfork.content.world.domain.WorldRestoreBlocked
import ai.storyfork.content.world.domain.WorldStudioFailure
import ai.storyfork.content.world.domain.cardImageId
import ai.storyfork.content.world.domain.isListed
import ai.storyfork.content.world.domain.memoryReviews
import ai.storyfork.content.world.domain.requireCardMetadata
import ai.storyfork.content.world.domain.requireRelationshipMetadata
import ai.storyfork.content.world.domain.liteCard
import ai.storyfork.content.world.domain.validEpisode
import ai.storyfork.content.world.domain.withMemoryReviews
import ai.storyfork.content.world.domain.worldVisibility
import ai.storyfork.content.world.helper.RelationshipInputHelper
import ai.storyfork.content.world.relationship.Neo4jRelationshipRepository
import ai.storyfork.content.world.studio.entity.*
import ai.storyfork.content.world.studio.repository.*
import ai.storyfork.content.world.service.dto.*
import ai.storyfork.content.work.repository.GenreRepository
import java.security.MessageDigest
import java.time.Instant
import java.util.UUID
import org.springframework.beans.factory.annotation.Qualifier
import org.springframework.context.ApplicationEventPublisher
import org.springframework.stereotype.Service
import org.springframework.transaction.PlatformTransactionManager
import org.springframework.transaction.support.TransactionTemplate
import tools.jackson.databind.json.JsonMapper

/** PostgreSQL은 권한·카드·버전을, Neo4j는 관계(회차별 연결, DEC-51)만 소유한다. 네트워크 호출은 PG transaction 밖이다. */
@Service
class WorldStudioService(
    private val worlds:StudioWorldRepository,private val drafts:WorldDraftRepository,
    private val cards:SettingCardRepository,private val cardDrafts:SettingCardDraftRepository,
    private val cardVersions:SettingCardVersionRepository,private val revisions:WorldRevisionRepository,
    private val revisionCards:WorldRevisionCardRepository,private val requests:WorldSaveRequestRepository,
    private val states:WorldRelationshipStateRepository,private val templatePublications:TemplatePublicationOnceRepository,private val expandedSeeds:ExpandedSeedProgressRepository,private val applications:InitialWorldApplicationRepository,private val images:SettingCardImageRepository,private val graph:Neo4jRelationshipRepository,
    @Qualifier("worldStudioTransactionManager") manager:PlatformTransactionManager,private val mapper:JsonMapper,
    private val genres:GenreRepository,
    private val buildJobs:ManuscriptBuildJobRepository,private val buildSteps:ManuscriptBuildLoadStepRepository,
    private val cardCategories:CardCategoryRepository,
    private val events:ApplicationEventPublisher,
) {
    private val log=org.slf4j.LoggerFactory.getLogger(javaClass)
    private val transaction=TransactionTemplate(manager)
    private fun <T:Any> tx(action:()->T):T=transaction.execute { action() }
    private fun owned(id:UUID,subject:UUID)=worlds.lockAccessible(id,subject) ?: throw WorldNotFound()
    private fun draft(id:UUID)=drafts.findById(id).orElseThrow { WorldNotFound() }
    private fun state(id:UUID)=states.findById(id).orElseThrow { WorldStudioFailure.migration() }
    private fun expected(draft:WorldDraft,revision:Long,unprepared:Boolean=false) { if(draft.draftRevision!=revision) throw if(unprepared) WorldStudioFailure.rejected() else WorldConflict() }
    private fun ready(state:WorldRelationshipState) { if(!state.completed) throw WorldStudioFailure.incomplete() }

    fun list(subject:UUID):List<WorldStudioSummaryResponse> = tx {
        worlds.findAllByOwnerSubjectAndDeletedAtIsNullOrderByCreatedAtDesc(subject).map { world ->
            val draft=draft(world.id);val state=states.findById(world.id).orElse(null)
            WorldStudioSummaryResponse(world.id,draft.name,draft.description,draft.draftRevision,
                if(state==null) "migration_required" else if(!state.completed) "incomplete" else "current",world.visibility,world.genre,world.coverObjectKey!=null,
                // ponytail: 세계관마다 count 1회(N+1). 내 세계관 수가 수백 개가 되면 world_id별 group by 한 번으로 바꾼다.
                cardCount=cardDrafts.countByWorldIdAndFieldsLifecycle(world.id,"active"))
        }
    }

    /**
     * 소유자가 세계관의 공개 범위·장르를 바꾼다(DEC-45). 공개로 바뀐 순간에만 publishedAt을 새로 찍고 장르만 바꾸면 유지하며 비공개로 바꾸면 지운다.
     * 저장 버전이 없으면 설정은 되지만 목록에 나오지 않는다(listed=false). 카드·관계·revision은 건드리지 않는다.
     */
    fun publication(worldId:UUID,subject:UUID,request:PublicationRequest):PublicationResponse {
        val visibility=worldVisibility(request.visibility);val genre=request.genre
        // 새로 고를 수 있는 장르는 활성 Content 장르뿐이다(DEC-56). genre는 다른 영속 단위라 WorldStudio 트랜잭션을 열기 전에 읽는다.
        val selectable=genre!=null && genres.existsByCodeAndActiveTrue(genre)
        return tx {
            val world=owned(worldId,subject)
            guardNoExpanded(worldId)
            if(visibility=="public" && states.findById(worldId).orElse(null)?.creationHash?.startsWith("sample-seed-v1:")==true &&
                !states.sampleSeedCompleted(worldId)) throw WorldConflict()
            if(request.onlyIfUnset && (world.genre!=null || world.visibility!=visibility || world.ownerMetadataVersion!=0L)) throw WorldConflict()
            // 이미 붙은 장르는 숨겼어도 그대로 두면 통과한다. 숨긴 장르를 새로 붙이는 것만 막는다.
            require(genre==null || selectable || genre==world.genre) { "세계관 장르를 확인하세요." }
            world.ownerMetadataVersion=Math.incrementExact(world.ownerMetadataVersion)
            world.publishedAt=if(visibility=="public") world.publishedAt ?: Instant.now() else null
            world.visibility=visibility;world.genre=genre
            PublicationResponse(world.id,visibility,genre,world.publishedAt?.toString(),isListed(visibility,world.currentRevisionId))
        }
    }

    fun create(subject:UUID,request:CreateWorldRequest):WorldDraftResponse = create(subject,request,false)

    internal fun createTemplate(request:CreateWorldRequest,genre:String?=null):WorldDraftResponse =
        create(GenreTemplateSeeder.TEMPLATE_OWNER,request,true,genre)

    /** V16이 예약한 세계관만 동일 입력·영수증으로 재개한다. */
    internal fun resumeSample(sample:SampleWorld,inputHash:String):SampleSeedPosition? {
        val owner=UUID.fromString(sample.ownerId);val id=sample.worldId
        val plan=transaction.execute {
            val world=worlds.lockOwned(id,owner) ?: return@execute null
            val state=states.findById(id).orElse(null) ?: return@execute null
            val claimed=states.sampleSeedCompleted(id)
            if(claimed && state.completed) return@execute null
            val draft=drafts.findById(id).orElse(null) ?: return@execute null
            val position=samplePosition(sample,inputHash,world,draft,state,sampleReceipt(sample),mapper) ?: return@execute null
            position.copy(pending=!state.completed,claimed=claimed) to (state.graphVersion == -1L && !state.completed)
        } ?: return null
        if(plan.second) {
            val key=sampleCreateKey(id);val hash=sampleCreationHash(inputHash)
            val stored=graph.replace(id,-1,key,hash,emptyList())
            tx<Unit> {
                val world=owned(id,owner);val state=state(id)
                if(samplePosition(sample,inputHash,world,draft(id),state,sampleReceipt(sample),mapper)!=plan.first.copy(pending=false,claimed=false) ||
                    state.graphVersion != -1L || state.completed || stored.worldId!=id || stored.version!=0L || stored.key!=key || stored.hash!=hash) throw WorldConflict()
                state.graphVersion=0;state.completed=true;states.flush()
            }
            return if(plan.first.claimed) null else plan.first.copy(pending=false)
        }
        return plan.first
    }

    private data class SampleWrite(val sample:SampleWorld,val inputHash:String,val index:Int)
    private fun sampleReceipt(sample:SampleWorld)=requests.findById(WorldSaveKey(sample.worldId,sampleSaveRequest(sample).key)).orElse(null)
    private fun guardSample(world:StudioWorld,write:SampleWrite) {
        val current=state(world.id)
        if(current.completed && states.sampleSeedCompleted(world.id)) throw WorldConflict()
        val position=samplePosition(write.sample,write.inputHash,world,draft(world.id),current,sampleReceipt(write.sample),mapper)
        if(position?.nextStep!=write.index || position.savedRevision!=null) throw WorldConflict()
    }
    internal fun editSample(sample:SampleWorld,inputHash:String,index:Int):WorldDraftResponse =
        edit(sample.worldId,UUID.fromString(sample.ownerId),sampleEditRequest(sample,index),null,sample=SampleWrite(sample,inputHash,index))
    internal fun saveSample(sample:SampleWorld,inputHash:String):WorldRevisionResponse =
        save(sample.worldId,UUID.fromString(sample.ownerId),sampleSaveRequest(sample),null,SampleWrite(sample,inputHash,sample.steps.size))

    /** 템플릿 시더만 소유자 선택 전의 null 공개 장르를 채운다. 공개·표지 선택과 적재 marker·이력은 바꾸지 않는다. */
    internal fun fillTemplateGenre(worldId:UUID,genre:String?) {
        val mapped=genre ?: return
        tx<Unit> {
            val world=worlds.lockOwned(worldId,GenreTemplateSeeder.TEMPLATE_OWNER)
            if(world!=null && world.genre==null && world.ownerMetadataVersion==0L) world.genre=mapped
        }
    }

    internal fun incompleteExpandedWorldIds():Set<UUID> = tx { expandedSeeds.findAllByCompletedFalse().map { it.worldId }.toSet() }

    internal fun startHistoricalExpanded(request:CreateWorldRequest,inputHash:String,original:HistoricalFingerprint):Int? {
        require(original.worldId==request.id)
        val mode=tx {
            val world=worlds.findById(request.id).orElse(null) ?: return@tx 0
            owned(request.id,GenreTemplateSeeder.TEMPLATE_OWNER)
            val progress=expandedSeeds.findById(request.id).orElse(null)
            if(progress==null) 2 else if(progress.baseRevisionId==null && world.currentRevisionId==null) 0 else 1
        }
        if(mode==0) return startExpanded(request,inputHash,GenreTemplateSeeder.mappedWorldGenre(original.genre))
        if(mode==1) return startPristineExpanded(inputHash,null,null,GenreTemplate(original.genre,original.worldId,"","",emptyList()),true)
        val snapshot=draft(original.worldId,GenreTemplateSeeder.TEMPLATE_OWNER)
        val byId=snapshot.cards.associateBy { it.id }
        if(byId.size!=snapshot.cards.size || byId.size!=original.cards.size || original.cards.map { it.id }.distinct().size!=original.cards.size) return null
        val cards=original.cards.mapIndexed { index,expected ->
            val card=byId[expected.id] ?: return null
            if(historicalPayloadHash(card,mapper)!=expected.payloadHash ||
                (card.semanticMetadata["studio"] as? Map<*,*>)?.get("templateOrder")!=index) return null
            val soul=(card.semanticMetadata["characterDocs"] as? Map<*,*>)?.get("soul") as? String
            GenreTemplateCard(card.id,card.title,card.body,card.cardType,soul)
        }
        val template=GenreTemplate(original.genre,original.worldId,snapshot.name,snapshot.description,cards)
        val key="genre-template-${original.genre}"
        if(hash("create",original.worldId,CreateWorldRequest(template.name,template.description,original.worldId))!=original.createHash ||
            hash("edit",original.worldId,EditWorldDraftRequest(0,template.name,template.description,GenreTemplateRepair.soulPayloads(template),key=key))!=original.editHash ||
            hash("save",original.worldId,SaveWorldRequest(1,key))!=original.saveHash) return null
        return startPristineExpanded(inputHash,null,null,template,true)
    }

    internal fun startExpanded(request:CreateWorldRequest,inputHash:String,genre:String?=null):Int? {
        validateName(request.name,request.description)
        val mappedGenre=genre
        val owner=GenreTemplateSeeder.TEMPLATE_OWNER
        val creationHash=hash("create",request.id,request)
        val next=tx {
            val existing=worlds.findById(request.id).orElse(null)
            if(existing==null) {
                worlds.saveAndFlush(StudioWorld(id=request.id,ownerSubject=owner,genre=mappedGenre))
                templatePublications.saveAndFlush(TemplatePublicationOnce(request.id))
                expandedSeeds.saveAndFlush(ExpandedSeedProgress(request.id,inputHash))
                drafts.saveAndFlush(WorldDraft(worldId=request.id,name=request.name,description=request.description))
                states.saveAndFlush(WorldRelationshipState(request.id,creationHash=creationHash,requestKey=request.id.toString(),requestHash=creationHash))
                0
            } else {
                val progress=expandedSeeds.findById(request.id).orElse(null) ?: return@tx -2
                val world=owned(request.id,owner)
                if(progress.inputHash!=inputHash || state(request.id).creationHash!=creationHash) throw WorldConflict()
                if(world.genre==null && mappedGenre!=null) world.genre=mappedGenre
                if(progress.completed) return@tx -1
                if(world.ownerMetadataVersion!=0L || world.visibility!="private" || world.currentRevisionId!=null || draft(request.id).draftRevision!=progress.nextChunk.toLong()) throw WorldConflict()
                progress.nextChunk
            }
        }
        if(next == -2) return null
        if(next<0) return next
        val creationPending=tx {
            owned(request.id,owner)
            val state=state(request.id)
            state.graphVersion==-1L && !state.completed && state.requestKey==request.id.toString() && state.requestHash==creationHash
        }
        if(creationPending) {
            val stored=graph.replace(request.id,-1,request.id.toString(),creationHash,emptyList())
            tx {
                owned(request.id,owner);val state=state(request.id)
                if(stored.worldId!=request.id || stored.version!=0L || stored.key!=request.id.toString() || stored.hash!=creationHash ||
                    state.requestKey!=stored.key || state.requestHash!=stored.hash) throw WorldConflict()
                state.graphVersion=0;state.completed=true;states.flush()
            }
        }
        return next
    }

    internal fun startPristineExpanded(inputHash:String,legacy:GenreTemplate?,baseline:GenreTemplate?,current:GenreTemplate?,allowUnmarked:Boolean=false):Int? {
        val first=legacy ?: baseline ?: current ?: return null
        val id=first.worldId;val owner=GenreTemplateSeeder.TEMPLATE_OWNER
        require(listOfNotNull(legacy,baseline,current).all { it.worldId==id && it.genre==first.genre })
        val prior=tx {
            if(worlds.findById(id).isEmpty) return@tx -2
            val world=owned(id,owner)
            val progress=expandedSeeds.findById(id).orElse(null) ?: return@tx -2
            if(progress.inputHash!=inputHash) throw WorldConflict()
            if(progress.completed) return@tx -1
            guardExpanded(world,ExpandedWrite(inputHash,progress.nextChunk))
            progress.nextChunk
        }
        if(prior!=-2) return prior
        if(!allowUnmarked && !templatePublications.existsById(id)) return null
        val snapshot=draft(id,owner)
        val (stored,hasHistory)=graph.readWithHistory(id)
        if(stored.worldId!=id || stored.version!=snapshot.relationshipVersion) throw WorldStudioFailure.mismatch()
        return tx {
            val world=owned(id,owner);val state=state(id)
            val existing=expandedSeeds.findById(id).orElse(null)
            if(existing!=null) {
                if(existing.inputHash!=inputHash) throw WorldConflict()
                if(existing.completed) return@tx -1
                guardExpanded(world,ExpandedWrite(inputHash,existing.nextChunk))
                return@tx existing.nextChunk
            }
            if((!allowUnmarked && !templatePublications.existsById(id)) || !state.completed ||
                applications.findFirstByWorldIdAndStatusIn(id,listOf("applying","unknown"))!=null ||
                stored.version!=state.graphVersion || stored.key!=state.requestKey || stored.hash!=state.requestHash ||
                snapshot.relationships.isNotEmpty() || stored.relationships.isNotEmpty() || hasHistory ||
                readDraft(world,state)!=snapshot.copy(relationships=emptyList()) ||
                !pristineTemplate(world,state,snapshot,legacy,baseline,current,true)) return@tx -2
            if(current!=null && snapshot.cards.filter { it.lifecycle=="active" }.toSet()!=GenreTemplateRepair.soulPayloads(current).toSet()) return@tx -2
            expandedSeeds.saveAndFlush(ExpandedSeedProgress(id,inputHash,baseDraftRevision=snapshot.draftRevision,
                baseGraphVersion=state.graphVersion,baseRevisionId=world.currentRevisionId,baseVisibility=world.visibility))
            0
        }.let { if(it == -2) null else it }
    }

    private data class ExpandedWrite(val inputHash:String,val index:Int)

    private fun guardExpanded(world:StudioWorld,write:ExpandedWrite):ExpandedSeedProgress {
        val progress=expandedSeeds.findById(world.id).orElse(null) ?: throw WorldConflict()
        if(progress.inputHash!=write.inputHash || progress.completed || progress.nextChunk!=write.index ||
            world.ownerMetadataVersion!=0L || world.visibility!=progress.baseVisibility || world.currentRevisionId!=progress.baseRevisionId ||
            draft(world.id).draftRevision!=Math.addExact(progress.baseDraftRevision,write.index.toLong()) ||
            state(world.id).graphVersion!=Math.addExact(progress.baseGraphVersion,write.index.toLong())) throw WorldConflict()
        return progress
    }

    internal fun expandedBase(worldId:UUID,inputHash:String,index:Int):Long = tx {
        guardExpanded(owned(worldId,GenreTemplateSeeder.TEMPLATE_OWNER),ExpandedWrite(inputHash,index)).baseDraftRevision
    }

    internal fun editExpanded(worldId:UUID,inputHash:String,index:Int,request:EditWorldDraftRequest):WorldDraftResponse {
        require(index>=0 && !request.replace)
        return edit(worldId,GenreTemplateSeeder.TEMPLATE_OWNER,request,null,ExpandedWrite(inputHash,index))
    }

    private fun create(subject:UUID,request:CreateWorldRequest,template:Boolean,genre:String?=null):WorldDraftResponse {
        validateName(request.name,request.description)
        val mappedGenre=if(template) genre else null
        val hash=hash("create",request.id,request);val key=request.id.toString()
        val complete=tx {
            val existing=worlds.findById(request.id).orElse(null)
            if(existing!=null) {
                owned(request.id,subject)
                val state=state(request.id)
                if(state.creationHash!=hash) throw WorldConflict()
                if(!state.completed && (state.requestKey!=key || state.requestHash!=hash)) throw WorldStudioFailure.incomplete()
                if(template && existing.genre==null && mappedGenre!=null) existing.genre=mappedGenre
                state.completed
            } else {
                worlds.saveAndFlush(if(template) StudioWorld(id=request.id,ownerSubject=subject,visibility="public",genre=mappedGenre,publishedAt=Instant.now())
                    else StudioWorld(id=request.id,ownerSubject=subject))
                if(template) templatePublications.saveAndFlush(TemplatePublicationOnce(request.id))
                drafts.saveAndFlush(WorldDraft(worldId=request.id,name=request.name,description=request.description))
                states.saveAndFlush(WorldRelationshipState(request.id,creationHash=hash,requestKey=key,requestHash=hash))
                false
            }
        }
        if(!complete) {
            val stored=graph.replace(request.id,-1,key,hash,emptyList())
            tx {
                owned(request.id,subject);val state=state(request.id)
                if(state.requestKey!=key || state.requestHash!=hash || stored.worldId!=request.id || stored.version!=0L || stored.key!=key || stored.hash!=hash) throw WorldConflict()
                state.graphVersion=0;state.completed=true;states.flush()
            }
        }
        return draft(request.id,subject)
    }

    /** 동결된 시더 요청과 전체 저장 이력이 일치하는 기존 샘플만 최초 한 번 공개한다. */
    internal fun publishPristineTemplate(legacy:GenreTemplate?, baseline:GenreTemplate?, current:GenreTemplate?) {
        val first=legacy ?: baseline ?: current ?: return
        val id=first.worldId; val owner=GenreTemplateSeeder.TEMPLATE_OWNER
        require(listOfNotNull(legacy,baseline,current).all { it.worldId==id && it.genre==first.genre })
        // 미생성 세계관은 신규 create가 marker를 같은 트랜잭션에서 만든다.
        val metadataVersion=tx {
            if(worlds.findById(id).isEmpty) return@tx -1L
            val world=owned(id,owner)
            if(templatePublications.existsById(id)) return@tx -1L
            if(world.visibility=="public" || world.ownerMetadataVersion!=0L) {
                templatePublications.saveAndFlush(TemplatePublicationOnce(id)); return@tx -1L
            }
            if(!state(id).completed) {
                log.warn("템플릿 공개 보류 world={}: 관계 요청 미완료",id);return@tx -1L
            }
            world.ownerMetadataVersion
        }
        if(metadataVersion<0) return
        val snapshot=draft(id,owner)
        val (stored,hasHistory)=graph.readWithHistory(id)
        if(stored.worldId!=id || stored.version!=snapshot.relationshipVersion) throw WorldStudioFailure.mismatch()
        val tokenMismatch=tx {
            val world=owned(id,owner)
            if(templatePublications.existsById(id)) return@tx false
            val state=state(id)
            if(world.ownerMetadataVersion!=metadataVersion || world.visibility!="private") {
                templatePublications.saveAndFlush(TemplatePublicationOnce(id));return@tx false
            }
            if(!state.completed || applications.findFirstByWorldIdAndStatusIn(id,listOf("applying","unknown"))!=null) {
                log.warn("템플릿 공개 보류 world={}: 요청 미완료",id);return@tx false
            }
            if(state.graphVersion==stored.version && (state.requestKey!=stored.key || state.requestHash!=stored.hash)) {
                templatePublications.saveAndFlush(TemplatePublicationOnce(id)); return@tx true
            }
            val now=readDraft(world,state)
            val same=now==snapshot.copy(relationships=emptyList()) &&
                state.graphVersion==stored.version && state.requestKey==stored.key && state.requestHash==stored.hash &&
                snapshot.relationships.isEmpty() && stored.relationships.isEmpty() && !hasHistory
            if(same && pristineTemplate(world,state,snapshot,legacy,baseline,current)) {
                world.visibility="public";world.publishedAt=Instant.now()
            } else log.warn("템플릿 공개 건너뜀 world={}: 초기 샘플과 다르거나 판정 중 변경됨",id)
            // 불확실하거나 사용자가 바꾼 세계관도 영구 처리하여 이후 비공개 선택을 건드리지 않는다.
            templatePublications.saveAndFlush(TemplatePublicationOnce(id))
            false
        }
        if(tokenMismatch) throw WorldStudioFailure.mismatch()
    }

    private fun pristineTemplate(world:StudioWorld,state:WorldRelationshipState,snapshot:WorldDraftResponse,
        legacy:GenreTemplate?,baseline:GenreTemplate?,current:GenreTemplate?,allowPublic:Boolean=false):Boolean {
        val first=legacy ?: baseline ?: current ?: return false
        if((world.visibility!="private" || world.publishedAt!=null) && !(allowPublic && world.visibility=="public" && world.publishedAt!=null)) return false
        if((world.genre!=null && world.genre!=GenreTemplateSeeder.mappedWorldGenre(first.genre)) || world.coverObjectKey!=null || world.coverContentType!=null || world.ownerMetadataVersion!=0L) return false
        if(state.creationHash!=hash("create",world.id,CreateWorldRequest(first.name,first.description,world.id))) return false
        val initial=if(legacy!=null) legacy.cards.map { CardPayload(it.id,it.title,it.body,it.cardType,"basic",visibility="public") }
            else if(baseline!=null) GenreTemplateRepair.payloads(baseline) else GenreTemplateRepair.soulPayloads(first)
        val steps=mutableListOf(EditWorldDraftRequest(0,first.name,first.description,initial,key="genre-template-${first.genre}"))
        if(legacy!=null && baseline!=null) steps+=EditWorldDraftRequest(2,baseline.name,baseline.description,
            GenreTemplateRepair.payloads(baseline),key="genre-template-${first.genre}-repair-v2",replace=true)
        if(baseline!=null && current!=null && current.copy(cards=current.cards.map { it.copy(soul=null) })==baseline) {
            val number=steps.size*2L
            steps+=EditWorldDraftRequest(number,current.name,current.description,GenreTemplateRepair.soulPayloads(current),
                key="genre-template-${first.genre}-soul-v1",replace=true)
        }
        if(snapshot.draftRevision<2 || snapshot.draftRevision%2!=0L) return false
        val count=(snapshot.draftRevision/2).toInt()
        if(count !in 1..steps.size || state.graphVersion!=count.toLong()) return false
        val last=steps[count-1]
        if(state.requestKey!=last.key || state.requestHash!=hash("edit",world.id,last) || state.expectedDraftRevision!=last.expectedDraftRevision) return false
        if(snapshot.currentRevisionId==null || snapshot.baseWorldRevisionId!=snapshot.currentRevisionId) return false
        val histories=revisions.findAllByWorldId(world.id)
        val saves=requests.findAllByIdWorldId(world.id)
        if(histories.size!=count || saves.size!=count) return false
        val byNumber=histories.associateBy { it.revisionNo }
        val versions=mutableMapOf<UUID,Long>(); val versionIds=mutableSetOf<UUID>()
        var prior:UUID?=null; var expectedCards=emptyList<CardPayload>()
        for(index in 0 until count) {
            val step=steps[index]
            expectedCards=mergeCards(expectedCards,step).sortedBy { it.id.toString() }
            val revision=byNumber[index+1L] ?: return false
            if(!revision.sealed || revision.parentRevisionId!=prior || revision.restoredFromRevisionId!=null ||
                revision.name!=step.name || revision.description!=step.description) return false
            val saved=readRevision(world.id,revision.id)
            if(saved.cards.size!=expectedCards.size || saved.cards.map { it.card }.toSet()!=expectedCards.toSet()) return false
            for(card in saved.cards) {
                val version=(versions[card.card.id] ?: 0L)+1
                if(card.versionNo!=version || card.restoredFromVersionId!=null || !versionIds.add(card.versionId)) return false
                versions[card.card.id]=version
            }
            val request=SaveWorldRequest(step.expectedDraftRevision+1,step.key)
            if(saves.none { it.id.requestKey==step.key && it.requestHash==hash("save",world.id,request) && it.revisionId==revision.id }) return false
            prior=revision.id
        }
        if(prior!=world.currentRevisionId || snapshot.name!=last.name || snapshot.description!=last.description ||
            snapshot.cards.size!=expectedCards.size || snapshot.cards.toSet()!=expectedCards.toSet()) return false
        if(cards.findAllByWorldId(world.id).map { it.id }.toSet()!=expectedCards.map { it.id }.toSet()) return false
        val allVersions=cardVersions.findAllByWorldId(world.id)
        return allVersions.size==versionIds.size && allVersions.map { it.id }.toSet()==versionIds
    }

    /** 소유한 저장 초안이다. 관계는 [episode]화 시점의 것이며 생략하면 최신 회차다. [allowIncomplete]는 소유자 REST GET만 true다. 미완료면 카드만 주고 관계는 비우며 Neo4j를 읽지 않는다. [summary]면 관계는 개수·카드별 끝점 수이고 카드는 [liteCard]다(#1038). */
    fun draft(worldId:UUID,subject:UUID,episode:Int?=null,allowIncomplete:Boolean=false,summary:Boolean=false):WorldDraftResponse =
        draft(worldId,subject,episode,review=false,allowIncomplete=allowIncomplete,summary=summary)

    private fun draft(worldId:UUID,subject:UUID,episode:Int?,review:Boolean,allowIncomplete:Boolean=false,summary:Boolean=false):WorldDraftResponse {
        val loaded=tx {
            val world=owned(worldId,subject);if(review) guardNoExpanded(worldId);val state=state(worldId)
            val incomplete=allowIncomplete && !state.completed
            if(!incomplete) ready(state)
            val saved=readDraft(world,state)
            val visible=if(review || world.ownerSubject!=subject) saved.copy(cards=saved.cards.map { it.withMemoryReviews() }) else saved
            if(incomplete) visible.copy(relationships=emptyList(),relationshipEpisodes=emptyMap(),relationshipStatus="incomplete").let { if(summary) it.liteCards() else it } else visible
        }
        if(loaded.relationshipStatus=="incomplete") return loaded
        val stored=checked(worldId,subject,loaded,if(summary) graph.countAsOf(worldId,episode) else graph.read(worldId,episode),review)
        return if(summary) loaded.copy(relationships=emptyList(),relationshipEpisodes=emptyMap(),relationshipCount=stored.activeCount,relationshipDegrees=stored.degrees).liteCards()
            else loaded.copy(relationships=stored.relationships,relationshipEpisodes=stored.episodes)
    }

    private fun WorldDraftResponse.liteCards()=copy(cards=cards.map(::liteCard),cardsLite=true)

    /** 기본 GET의 그 카드. 인가·404·미완료는 [cardRelationships]와 같다. 카드 본문은 회차별로 다르지 않다(#1038). */
    fun readCard(worldId:UUID,subject:UUID,cardId:String,episode:Int?):CardReadResponse {
        val id=try { UUID.fromString(cardId) } catch(_:IllegalArgumentException) { throw WorldNotFound() }
        return tx {
            owned(worldId,subject);ready(state(worldId))
            val card=cardDrafts.findById(id).orElse(null)
            if(card==null || card.worldId!=worldId || card.fields.lifecycle!="active") throw WorldNotFound()
            CardReadResponse(payload(card.cardId,card.fields))
        }
    }

    /** 그 시점 활성 관계 중 이 카드가 끝점인 것. 없거나 지운 카드·UUID가 아니면 404. 미완료면 503(#1038). */
    fun cardRelationships(worldId:UUID,subject:UUID,cardId:String,episode:Int?):CardRelationsResponse {
        val id=try { UUID.fromString(cardId) } catch(_:IllegalArgumentException) { throw WorldNotFound() }
        val basis=tx {
            owned(worldId,subject);val state=state(worldId);ready(state)
            val card=cardDrafts.findById(id).orElse(null)
            if(card==null || card.worldId!=worldId || card.fields.lifecycle!="active") throw WorldNotFound()
            state.graphVersion to draft(worldId).draftRevision
        }
        val stored=graph.touching(worldId,id,episode)
        sliceChecked(worldId,subject,basis.first,basis.second,stored)
        return CardRelationsResponse(stored.relationships,stored.episodes)
    }

    /** 양 끝이 모두 [cardIds]인 그 시점 활성 관계. 중복을 뺀 1~2000개. 미완료면 503(#1038). */
    fun queryRelationships(worldId:UUID,subject:UUID,episode:Int?,cardIds:List<String>):RelationQueryResponse {
        validEpisode(episode)
        val ids=cardIds.map { id -> try { UUID.fromString(id) } catch(_:IllegalArgumentException) { throw IllegalArgumentException("카드 ID를 확인하세요.") } }.distinct()
        require(ids.isNotEmpty() && ids.size<=2000) { "카드 수를 확인하세요." }
        val basis=tx { owned(worldId,subject);val state=state(worldId);ready(state);state.graphVersion to draft(worldId).draftRevision }
        val stored=graph.among(worldId,ids,episode)
        sliceChecked(worldId,subject,basis.first,basis.second,stored)
        return RelationQueryResponse(stored.relationships,stored.episodes,stored.truncated)
    }

    /** 끝점 확인은 반환된 관계의 카드 id만 읽는다. 그 id가 이 세계관 초안에 없으면 불일치다(#1038). */
    private fun sliceChecked(worldId:UUID,subject:UUID,version:Long,revision:Long,stored:RelationshipStateResult) {
        if(stored.worldId!=worldId || stored.version!=version) throw WorldStudioFailure.mismatch()
        val ends=stored.relationships.flatMap { listOfNotNull(it.sourceCardId,it.targetCardId) }.toSet()
        val known=if(ends.isEmpty()) emptySet() else cardDrafts.findCardIds(worldId,ends).toSet()
        try { RelationshipInputHelper.validateSnapshot(stored.relationships,known) }
        catch(_:IllegalArgumentException) { throw WorldStudioFailure.mismatch() }
        tx {
            owned(worldId,subject);val state=state(worldId);ready(state)
            if(state.graphVersion!=stored.version || draft(worldId).draftRevision!=revision) throw WorldStudioFailure.mismatch()
        }
    }

    private fun checked(worldId:UUID,subject:UUID,loaded:WorldDraftResponse,stored:RelationshipStateResult,review:Boolean):RelationshipStateResult {
        if(stored.worldId!=worldId || stored.version!=loaded.relationshipVersion) throw WorldStudioFailure.mismatch()
        // 지난 회차의 관계는 그 뒤에 삭제된 카드를 끝점으로 가질 수 있어, 삭제된 카드도 이 세계관의 카드로 본다. 다른 세계관의 카드를 가리키면 어긋남이다.
        try { RelationshipInputHelper.validateSnapshot(stored.relationships,loaded.cards.map { it.id }.toSet()) }
        catch(_:IllegalArgumentException) { throw WorldStudioFailure.mismatch() }
        // Detect a prepare/finalize that raced the network read; never pair another card draft with this graph.
        tx {
            owned(worldId,subject);if(review) guardNoExpanded(worldId);val state=state(worldId);ready(state)
            if(state.graphVersion!=stored.version || draft(worldId).draftRevision!=loaded.draftRevision) throw WorldStudioFailure.mismatch()
        }
        return stored
    }

    /** 소유한 세계관 [worldId]의 초안에 삭제되지 않은 카드 [cardId]가 있는가. 남의 세계관은 404다. 관계 저장소를 읽지 않는 가벼운 확인이다(집필 AI 채팅의 화면 정보 검증). */
    fun hasCard(worldId:UUID,subject:UUID,cardId:UUID):Boolean = tx { owned(worldId,subject);cardDrafts.findById(cardId).filter { it.worldId==worldId && it.fields.lifecycle!="removed" }.isPresent }

    internal fun draftForReview(worldId:UUID,subject:UUID):WorldDraftResponse = draft(worldId,subject,null,review=true)

    /** 소유한 저장 초안을 읽어 입력 원문과 현재 관계 기준을 고정한다. */
    internal fun prepareInitialWorldInput(worldId:UUID,subject:UUID,analysisId:UUID):InitialWorldInput =
        InitialWorldInput.fromDraft(draft(worldId,subject),analysisId)

    /** 외부 호출 없이 잠금 안에서 검증하며, 콜백은 인자로 받은 새 스냅샷만 사용해야 한다. */
    internal fun <T:Any> withInitialWorldInput(subject:UUID,input:InitialWorldInput,action:(InitialWorldInput)->T):T=tx {
        val world=owned(input.worldId,subject)
        guardApplication(input.worldId,null)
        guardNoExpanded(input.worldId)
        val current=state(input.worldId);ready(current)
        val latest=readDraft(world,current)
        try { input.validateAgainst(latest) }
        catch(_:IllegalArgumentException) { throw WorldConflict() }
        action(InitialWorldInput.fromDraft(latest,input.analysisId))
    }

    /** 기본은 upsert. replace=true는 그 회차 시점의 전체 상태를 교체하며 생략 관계는 제거(종료)한다. 같은 요청은 같은 key/입력으로 재시도한다. [summary]는 응답만 관계 없이 하고 요청 hash에는 넣지 않는다(#1038). */
    fun edit(worldId:UUID,subject:UUID,request:EditWorldDraftRequest,summary:Boolean=false):WorldDraftResponse=edit(worldId,subject,request,null,summary=summary)

    internal fun editWithMemoryDecisions(worldId:UUID,subject:UUID,request:EditWorldDraftRequest,
        verifyPublished:(Set<ManuscriptBuildVersion>)->Unit,summary:Boolean=false):WorldDraftResponse =
        edit(worldId,subject,request,null,verifyMemoryVersions=verifyPublished,summary=summary)

    internal fun editAddition(worldId:UUID,subject:UUID,request:EditWorldDraftRequest,applicationId:UUID):WorldDraftResponse {
        require(!request.replace)
        return edit(worldId,subject,request,applicationId)
    }

    private fun manuscriptRequest(request:EditWorldDraftRequest):EditWorldDraftRequest {
        fun ordered(value:Any?):Any?=when(value) {
            is Map<*,*> -> value.entries.associate { (key,item)->key.toString() to ordered(item) }.toSortedMap()
            is List<*> -> value.map(::ordered)
            else -> value
        }
        val json=mapper.readValue(mapper.writeValueAsBytes(request),Map::class.java)
        return mapper.convertValue(ordered(json),EditWorldDraftRequest::class.java)
    }
    internal fun manuscriptRequestHash(worldId:UUID,request:EditWorldDraftRequest)=hash("edit",worldId,manuscriptRequest(request))

    /** 분석 기준이 그대로일 때만 전체 적재 단계를 예약한다. 콜백에는 DB 기록만 허용한다. */
    internal fun <T:Any> prepareManuscript(worldId:UUID,subject:UUID,basis:WorldDraftResponse,action:()->T):T=tx {
        val world=owned(worldId,subject);guardNoExpanded(worldId);guardApplication(worldId,null)
        val current=state(worldId);ready(current)
        if(draft(worldId).draftRevision!=basis.draftRevision || current.graphVersion!=basis.relationshipVersion ||
            world.currentRevisionId!=basis.currentRevisionId) throw WorldConflict()
        action()
    }

    /** 고정한 단계만 재시도한다. 성공 receipt는 이후 초안/관계가 바뀌어도 그대로 돌려준다. */
    internal fun editManuscriptAddition(worldId:UUID,subject:UUID,stepId:UUID):Map<String,Any?> {
        check(!org.springframework.transaction.support.TransactionSynchronizationManager.isActualTransactionActive())
        val prepared=tx {
            owned(worldId,subject)
            val step=buildSteps.findById(stepId).orElseThrow { WorldNotFound() }
            val job=buildJobs.findById(step.jobId).orElseThrow { WorldNotFound() }
            if(job.worldId!=worldId || job.ownerSubject!=subject) throw WorldNotFound()
            val request=manuscriptRequest(mapper.convertValue(step.requestPayload,EditWorldDraftRequest::class.java))
            require(!request.replace)
            if(step.requestHash!=manuscriptRequestHash(worldId,request)) throw WorldConflict()
            if(step.receipt==null && job.status !in listOf("loading","unknown")) throw WorldConflict()
            request to step.receipt
        }
        prepared.second?.let { return it }
        try { edit(worldId,subject,prepared.first,null,stepId=stepId) }
        catch(failure:RuntimeException) {
            val receipt=transaction.execute {
                owned(worldId,subject)
                val step=buildSteps.findById(stepId).orElseThrow { WorldNotFound() }
                if(step.receipt!=null) step.receipt else {
                    val job=buildJobs.findById(step.jobId).orElseThrow { WorldNotFound() }
                    step.status="unknown";job.status="unknown"
                    buildSteps.flush();buildJobs.flush();null
                }
            }
            if(receipt!=null) return receipt
            throw failure
        }
        return tx { owned(worldId,subject);checkNotNull(buildSteps.findById(stepId).orElseThrow { WorldNotFound() }.receipt) }
    }

    /**
     * 요청의 이름·키·회차·한도·카드 검사와 카드·관계 semanticMetadata의 허용 키·형식 검사(#541)다. [storedCards]·[storedRelations]는 이 요청이 고치는 세계관에 같은 id로 이미 저장된 것이고,
     * 거기 있던 키가 같은 값으로 오면 옛 데이터를 그대로 다시 보낸 것이라 metadata 검사를 건너뛴다(이번 요청이 새로 넣거나 바꾼 값만 검사한다). 저장된 것을 넘기지 않는 호출은 모두 새 값으로 본다.
     */
    internal fun validateEditRequest(request:EditWorldDraftRequest,storedCards:List<CardPayload> = emptyList(),storedRelations:List<RelationshipPayload> = emptyList()) {
        validateEditShape(request)
        requireEditMetadata(request,storedCards,storedRelations)
    }

    /** DB를 읽기 전에 하는 요청 검사다. [edit]가 맨 앞에서 부른다. */
    private fun validateEditShape(request:EditWorldDraftRequest) {
        validateName(request.name,request.description);validateKey(request.key);validEpisode(request.episode)
        // 관계별 회차(DEC-54 2단계)는 이 요청에서 삭제하지 않는 관계에만, 1 이상의 정수로 정한다.
        val active=request.relationships.filter { it.lifecycle=="active" }.map { it.id }.toSet()
        require(request.relationshipEpisodes.keys.all { it in active }) { "관계별 회차는 이 요청에서 삭제하지 않는 관계에만 정할 수 있습니다." }
        request.relationshipEpisodes.values.forEach { validEpisode(it) }
        require(request.expectedDraftRevision>=0 && request.cards.size<=1000)
        require(request.cards.map { it.id }.distinct().size==request.cards.size) { "중복된 카드입니다." }
        request.cards.forEach { validate(it,false) }
        require(mapper.writeValueAsBytes(request).size<=2_000_000) { "세계관 입력 크기를 확인하세요." }
    }

    // semanticMetadata의 허용 키·형식(#541)은 초안 편집 요청에서만 본다: 확정 저장·되돌리기·이미 저장된 카드는 받지 않고, 요청을 고치지 않아 재시도 hash와 템플릿 원본 대조가 그대로다.
    private fun requireEditMetadata(request:EditWorldDraftRequest,storedCards:List<CardPayload>,storedRelations:List<RelationshipPayload>) {
        val cards=storedCards.associate { it.id to it.semanticMetadata };val relations=storedRelations.associate { it.id to it.semanticMetadata }
        request.cards.forEach { requireCardMetadata(it,cards[it.id].orEmpty()) }
        request.relationships.forEach { requireRelationshipMetadata(it,relations[it.id].orEmpty()) }
    }

    private fun guardApplication(worldId:UUID,applicationId:UUID?,stepId:UUID?=null) {
        val pending=applications.findFirstByWorldIdAndStatusIn(worldId,listOf("applying","unknown"))
        if(pending!=null && pending.id!=applicationId) throw WorldStudioFailure.incomplete()
        val build=buildJobs.findFirstByWorldIdAndStatusIn(worldId,listOf("loading","unknown"))
        if(build!=null && (stepId==null || buildSteps.findById(stepId).orElse(null)?.jobId!=build.id)) throw WorldStudioFailure.incomplete()
    }

    private fun guardNoExpanded(worldId:UUID) {
        if(expandedSeeds.findById(worldId).orElse(null)?.completed==false) throw WorldConflict()
    }

    private fun edit(worldId:UUID,subject:UUID,request:EditWorldDraftRequest,applicationId:UUID?,expanded:ExpandedWrite?=null,
        stepId:UUID?=null,sample:SampleWrite?=null,verifyMemoryVersions:((Set<ManuscriptBuildVersion>)->Unit)?=null,summary:Boolean=false):WorldDraftResponse {
        validateEditShape(request)
        val hash=hash("edit",worldId,request)
        val loaded=tx {
            val world=owned(worldId,subject);if(expanded!=null) guardExpanded(world,expanded) else guardNoExpanded(worldId)
            sample?.let { guardSample(world,it) }
            guardApplication(worldId,applicationId,stepId);requireCardImages(worldId,request.cards)
            val state=state(worldId);val draft=draft(worldId)
            val same=state.requestKey==request.key && state.expectedDraftRevision==request.expectedDraftRevision
            if(same && state.requestHash!=hash) throw WorldConflict()
            if(state.completed && same) {
                if(draft.draftRevision!=Math.incrementExact(request.expectedDraftRevision)) throw WorldConflict()
            } else {
                if(!state.completed && !same) throw WorldStudioFailure.incomplete()
                expected(draft,request.expectedDraftRevision,unprepared=state.completed)
            }
            // 업데이트 작업의 적재 단계(2026-11-22)는 맞춘 기존 카드의 인물 기억을 더하려고 이미 있는 카드 초안을 다시 쓴다. 최초 구축 단계와 직접 입력 적용은 그대로 기존 카드를 거절한다.
            val updating=stepId!=null && buildSteps.findById(stepId).flatMap { buildJobs.findById(it.jobId) }.map { it.kind=="update" }.orElse(false)
            request.cards.forEach { card ->
                val existing=cards.findById(card.id).orElse(null)
                if(existing!=null && existing.worldId!=worldId) throw WorldNotFound()
                if((applicationId!=null || stepId!=null) && !(state.completed && same) && cardDrafts.existsById(card.id) && !updating) throw WorldConflict()
            }
            EditPlan(readDraft(world,state),state.completed && same,state.graphVersion)
        }
        if(loaded.duplicate) return draft(worldId,subject,request.episode,summary=summary)
        // 분석 반영·원고 구축·시더는 AI·시스템이 정한 기본 8종을 그대로 저장하므로 존재만 보고, 작가·MCP의 직접 저장은 새로 정하는 값이 활성이어야 한다.
        requireCardCategories(request.cards,loaded.draft.cards,activeOnly=applicationId==null && stepId==null && expanded==null && sample==null)
        val current=graph.read(worldId,request.episode)
        val alreadyApplied=current.version==Math.incrementExact(loaded.graphVersion) && current.key==request.key && current.hash==hash
        if(current.worldId!=worldId || (!alreadyApplied && current.version!=loaded.graphVersion)) throw WorldStudioFailure.mismatch()
        val writings=if(stepId!=null) request.cards else {
            val saved=loaded.draft.cards.associateBy { it.id }
            val decided=mutableSetOf<ManuscriptBuildVersion>()
            val writes=request.cards.map { card ->
                val reviews=saved[card.id]?.memoryReviews().orEmpty().toMutableMap()
                if(verifyMemoryVersions!=null && card.cardType=="character") {
                    for((episode,decision) in card.memoryReviews()) {
                        if(!decision.settled) continue
                        val review=reviews[episode]?.takeIf { it.versionId==decision.versionId } ?: throw WorldConflict()
                        if(!review.settled) decided.add(ManuscriptBuildVersion(episode,review.versionId))
                        reviews[episode]=review.copy(text="",settled=true)
                    }
                }
                card.withMemoryReviews(if(card.cardType=="character") reviews else emptyMap())
            }
            // 같은 요청이 그래프에 반영됐다면 발행본이 바뀌어도 PostgreSQL 저장을 마친다.
            if(!alreadyApplied && decided.isNotEmpty()) verifyMemoryVersions?.invoke(decided)
            writes
        }
        val mergedCards=mergeCards(loaded.draft.cards,request.copy(cards=writings))
        val known=mergedCards.filter { it.lifecycle=="active" }.map { it.id }.toSet()
        WorldLimits.requireCards(known.size)
        // 이미 읽은 초안 카드와 이 회차의 관계가 '저장돼 있던 값'이라 조회가 늘지 않는다. 첫 쓰기(아래 tx) 전이라 거절해도 남는 것이 없다.
        requireEditMetadata(request,loaded.draft.cards,current.relationships)
        // 끝점은 이 세계관의 카드(삭제한 카드 포함)면 되고, 그 회차 시점 관계와 다른(새로 만들거나 바뀐) 관계만 양 끝이 활성 카드여야 한다.
        val worldCards=mergedCards.map { it.id }.toSet()
        val relations=if(alreadyApplied) current.relationships else RelationshipInputHelper.merge(current.relationships,request.relationships,request.replace,worldCards)
        // Even an acknowledged retry must still match the PostgreSQL card membership.
        RelationshipInputHelper.validateSnapshot(relations,worldCards)
        // 새로 만들거나 바뀐 관계다. 관계별 회차를 준 관계는 그 시점 값과 같아 보여도 새로 쓰는 관계로 본다. 이미 반영된 재시도는 relations가 current와 같아 새로 쓸 관계가 없다.
        val timed=request.relationshipEpisodes
        val asOf=current.relationships.toSet()
        val changed=if(alreadyApplied) emptyList() else relations.filter { it !in asOf || it.id in timed }
        RelationshipInputHelper.validateSnapshot(changed,known)
        // 「동일 인물」(#485): 새로 쓰거나 바꾸거나 끝내는 저장은 회차(요청의 회차, 새로 쓰거나 바꾸는 관계는 자기 회차도 된다)가 있어야 하고 인물 카드끼리 방향 있게 이어야 한다. 사슬·순환은 저장 결과의 최신 회차 시점으로 본다.
        val written=changed+(current.relationships-relations.toSet())
        val cardTypes=mergedCards.associate { it.id to it.cardType }
        RelationshipInputHelper.validateIdentity(relations,written,cardTypes,request.episode,timed.keys)
        // 인물이던 카드를 다른 유형으로 바꾸는 저장도 최신 시점을 본다: 저장 회차에 보이지 않는 뒤 회차 identity의 끝점일 수 있다.
        val before=loaded.draft.cards.associate { it.id to it.cardType }
        val retyped=request.cards.any { it.lifecycle=="active" && it.cardType!="character" && before[it.id]=="character" }
        if(!alreadyApplied && (retyped || written.any { it.category=="identity" })) {
            val after=if(timed.isEmpty()) graph.readAfter(worldId,relations,request.episode) else graph.readAfterWithEpisodes(worldId,relations,request.episode,timed)
            if(after.worldId!=worldId || after.version!=current.version) throw WorldStudioFailure.mismatch()
            RelationshipInputHelper.validateIdentityLinks(after.relationships,cardTypes)
        }
        // 이번 요청이 삭제하는 카드(원래 초안에서 활성이던 카드)는 회차를 생략한(최신) 편집에서만 지우고, 거기 이어진 관계는 함께 빼야 한다. 지난 회차에 이미 삭제된 카드의 관계는 그대로 둘 수 있고, 재시도는 새로 쓸 것이 없어 건너뛴다.
        val deleting=loaded.draft.cards.filter { it.lifecycle=="active" }.map { it.id }.toSet()-known
        if(!alreadyApplied && deleting.isNotEmpty()) {
            // 지난 회차 시점의 관계만으로는 최신 관계에 삭제 카드가 남는지 알 수 없다(끝낸 관계를 뒤 회차에서 다시 이었을 수 있다).
            require(request.episode==null) { "설정 삭제는 최신 회차에서 하세요." }
            require(relations.none { it.sourceCardId in deleting || it.targetCardId in deleting }) { "삭제하는 설정에 이어진 관계도 함께 빼세요." }
        }
        tx {
            val world=owned(worldId,subject);if(expanded!=null) guardExpanded(world,expanded) else guardNoExpanded(worldId)
            sample?.let { guardSample(world,it) }
            guardApplication(worldId,applicationId,stepId);val state=state(worldId)
            val same=state.requestKey==request.key && state.expectedDraftRevision==request.expectedDraftRevision
            expected(draft(worldId),request.expectedDraftRevision,unprepared=state.completed && !same && !alreadyApplied)
            if(state.graphVersion!=loaded.graphVersion) throw WorldConflict()
            if(!state.completed && (state.requestKey!=request.key || state.requestHash!=hash)) throw WorldStudioFailure.incomplete()
            // Reserve logical IDs, not card text, before leaving PostgreSQL. A pending request must not lose an ID to another world.
            request.cards.forEach { card ->
                val identity=cards.findById(card.id).orElse(null)
                if(identity!=null && identity.worldId!=worldId) throw WorldNotFound()
                if(identity==null) cards.saveAndFlush(SettingCard(id=card.id,worldId=worldId))
            }
            state.requestKey=request.key;state.requestHash=hash;state.expectedDraftRevision=request.expectedDraftRevision
            state.completed=false;states.flush()
        }
        val stored=try {
            if(timed.isEmpty()) graph.replace(worldId,loaded.graphVersion,request.key,hash,relations,request.episode)
            else graph.replaceWithEpisodes(worldId,loaded.graphVersion,request.key,hash,relations,request.episode,timed)
        }
        catch(_:WorldNotFound) {
            // Only this callback rejection proves the graph transaction did not apply; transport/CAS failures stay pending.
            if(alreadyApplied) throw WorldStudioFailure.mismatch()
            // Application reservations keep their identity even on proven rejection; only same request resumes.
            if(applicationId!=null || stepId!=null) throw WorldStudioFailure.incomplete()
            tx {
                val world=owned(worldId,subject);val state=state(worldId)
                if(state.completed || state.graphVersion!=loaded.graphVersion || state.requestKey!=request.key || state.requestHash!=hash ||
                    state.expectedDraftRevision!=request.expectedDraftRevision || draft(worldId).draftRevision!=request.expectedDraftRevision) throw WorldStudioFailure.incomplete()
                if(sample==null) {
                    state.requestKey="";state.requestHash="";state.expectedDraftRevision=-1
                } else {
                    guardSample(world,sample)
                    val previous=if(sample.index==0) null else sampleEditRequest(sample.sample,sample.index-1)
                    state.requestKey=previous?.key ?: sampleCreateKey(worldId)
                    state.requestHash=previous?.let { sampleRequestHash("edit",worldId,it,mapper) } ?: sampleCreationHash(sample.inputHash)
                    state.expectedDraftRevision=previous?.expectedDraftRevision ?: -1
                }
                state.completed=true;states.flush()
            }
            throw WorldStudioFailure.rejected()
        }
        if(stored.worldId!=worldId || stored.version!=Math.incrementExact(loaded.graphVersion) || stored.key!=request.key || stored.hash!=hash) throw WorldStudioFailure.mismatch()
        tx {
            val world=owned(worldId,subject);val progress=expanded?.let { guardExpanded(world,it) }
            sample?.let { guardSample(world,it) }
            if(expanded==null) guardNoExpanded(worldId)
            guardApplication(worldId,applicationId,stepId);val state=state(worldId);val draft=draft(worldId)
            if(state.requestKey!=request.key || state.requestHash!=hash) throw WorldConflict()
            if(!state.completed) {
                expected(draft,request.expectedDraftRevision)
                (if(applicationId==null && request.replace) mergedCards else writings).forEach { card ->
                    val existing=cardDrafts.findById(card.id).orElse(null)
                    if(existing==null) cardDrafts.save(SettingCardDraft(cardId=card.id,worldId=worldId,fields=fields(card)))
                    else { existing.fields=fields(card);existing.updatedAt=Instant.now() }
                }
                cardDrafts.flush();draft.name=request.name;draft.description=request.description
                draft.draftRevision=Math.incrementExact(draft.draftRevision);draft.updatedAt=Instant.now()
                state.graphVersion=stored.version;state.completed=true
                if(progress!=null) { progress.nextChunk=Math.incrementExact(progress.nextChunk);expandedSeeds.flush() }
                if(applicationId!=null) {
                    val application=applications.findById(applicationId).orElseThrow { WorldConflict() }
                    if(application.worldId!=worldId || application.baseDraftRevision!=request.expectedDraftRevision ||
                        application.relationshipVersion!=loaded.graphVersion || application.status !in listOf("applying","unknown") ||
                        mapper.convertValue(application.additionPayload,EditWorldDraftRequest::class.java)!=request) throw WorldConflict()
                    application.status="applied";application.resultDraftRevision=draft.draftRevision
                    applications.flush()
                }
                if(stepId!=null) {
                    val step=buildSteps.findById(stepId).orElseThrow { WorldConflict() }
                    val job=buildJobs.findById(step.jobId).orElseThrow { WorldConflict() }
                    if(job.worldId!=worldId || job.ownerSubject!=subject || job.status !in listOf("loading","unknown") ||
                        mapper.convertValue(step.requestPayload,EditWorldDraftRequest::class.java)!=request) throw WorldConflict()
                    step.status="applied"
                    @Suppress("UNCHECKED_CAST")
                    val receipt=mapper.readValue(mapper.writeValueAsBytes(mapOf("jobId" to job.id,"stepId" to step.id,
                        "worldId" to worldId,"draftRevision" to draft.draftRevision,"relationshipVersion" to stored.version,
                        "cardIds" to request.cards.map { it.id },"relationshipIds" to request.relationships.map { it.id })),Map::class.java) as Map<String,Any?>
                    step.receipt=receipt;buildSteps.flush()
                    val steps=buildSteps.findAllByJobIdOrderBySequence(job.id)
                    if(steps.isNotEmpty() && steps.all { it.status=="applied" }) {
                        job.status="completed";job.failureCode=null
                    } else job.status="loading"
                    buildJobs.flush()
                    if (job.status=="completed") events.updateFinished(job)
                }
                states.flush()
            }
        }
        return draft(worldId,subject,request.episode,summary=summary)
    }

    /** 인물/설정만 불변 버전으로 남긴다. 관계 과거 상태를 수집하거나 저장했다고 응답하지 않는다. */
    fun save(worldId:UUID,subject:UUID,request:SaveWorldRequest):WorldRevisionResponse=save(worldId,subject,request,null)

    internal fun saveExpanded(worldId:UUID,inputHash:String,index:Int,request:SaveWorldRequest):WorldRevisionResponse {
        require(index>=0)
        return save(worldId,GenreTemplateSeeder.TEMPLATE_OWNER,request,ExpandedWrite(inputHash,index))
    }

    private fun save(worldId:UUID,subject:UUID,request:SaveWorldRequest,expanded:ExpandedWrite?,sample:SampleWrite?=null):WorldRevisionResponse=tx {
        val world=owned(worldId,subject);if(expanded==null) guardNoExpanded(worldId)
        sample?.let { guardSample(world,it) }
        ready(state(worldId));validateKey(request.key)
        val hash=hash("save",worldId,request)
        val previous=requests.findById(WorldSaveKey(worldId,request.key)).orElse(null)
        if(previous!=null) {
            if(previous.requestHash!=hash) throw WorldConflict()
            if(expanded!=null) {
                val progress=expandedSeeds.findById(worldId).orElse(null) ?: throw WorldConflict()
                if(progress.inputHash!=expanded.inputHash || !progress.completed) throw WorldConflict()
            }
            return@tx readRevision(worldId,previous.revisionId)
        }
        val progress=expanded?.let { guardExpanded(world,it) }
        guardApplication(worldId,null)
        val draft=draft(worldId);expected(draft,request.expectedDraftRevision)
        val cardData=cardDrafts.findAllByWorldId(worldId).map { payload(it.cardId,it.fields).withMemoryReviews() }
            .filter { it.lifecycle=="active" || (it.title.isNotBlank() && it.body.isNotBlank()) }
        cardData.forEach { validate(it,true) }
        val number=Math.incrementExact(revisions.findFirstByWorldIdOrderByRevisionNoDesc(worldId)?.revisionNo ?: 0L)
        val revision=revisions.saveAndFlush(WorldRevision(worldId=worldId,revisionNo=number,name=draft.name,description=draft.description,parentRevisionId=world.currentRevisionId))
        val numbers=cardVersions.versionNumbers(worldId).associate { (it[0] as UUID) to (it[1] as Number).toLong() }
        val saved=cardVersions.saveAll(cardData.map { SettingCardVersion(cardId=it.id,worldId=worldId,versionNo=Math.incrementExact(numbers[it.id] ?: 0L),fields=fields(it)) })
        cardVersions.flush();revisionCards.saveAll(saved.map { WorldRevisionCard(RevisionCardKey(revision.id,it.cardId),worldId,it.id) });revisionCards.flush()
        revision.sealed=true;revisions.flush();world.currentRevisionId=revision.id;draft.baseWorldRevisionId=revision.id
        draft.draftRevision=Math.incrementExact(draft.draftRevision);draft.updatedAt=Instant.now()
        requests.saveAndFlush(WorldSaveRequest(WorldSaveKey(worldId,request.key),hash,revision.id))
        if(progress!=null) {
            progress.completed=true;expandedSeeds.flush()
            if(progress.baseRevisionId==null) { world.visibility="public";world.publishedAt=Instant.now() }
        }
        readRevision(worldId,revision.id)
    }
    fun revision(worldId:UUID,subject:UUID,revisionId:UUID):WorldRevisionResponse=tx { owned(worldId,subject);readRevision(worldId,revisionId) }
    /** 검증된 Principal의 회원 UUID만 전달한다. 새 HTTP/AI 진입점은 제공하지 않는다. */
    fun confirmedContext(worldId:UUID,subject:UUID,revisionId:UUID):WorldConfirmedContextResult {
        val saved=revision(worldId,subject,revisionId)
        val active=saved.cards.filter { it.card.lifecycle=="active" }
        return WorldConfirmedContextResult(saved.worldId,saved.revisionId,saved.revisionNo,subject,
            saved.name,saved.description,active,saved.cards.size-active.size)
    }

    fun revisionSummaries(worldId: UUID, subject: UUID): List<WorldRevisionSummaryResponse> = tx {
        owned(worldId, subject)
        revisions.findAllByWorldIdAndSealedTrueOrderByRevisionNoDesc(worldId).map { it.summary() }
    }
    fun revisionSummary(worldId: UUID, subject: UUID, revisionId: UUID): WorldRevisionSummaryResponse = tx {
        owned(worldId, subject)
        sealedRevision(worldId, revisionId).summary()
    }
    /**
     * 확정 버전 [revisionId]의 카드로 초안의 카드만 되돌린다(2026-11-17 사용자 결정). 카드 집합이 그 버전의 카드(내용·공개 범위·semanticMetadata 그대로)가 되고,
     * 그 버전에 없던 현재 활성 카드는 `removed`가 된다. 세계관 이름·설명·공개 설정·관계(Neo4j)는 그대로이고 새 확정 버전도 만들지 않는다(작가가 [save]로 남긴다).
     * 사라질 카드가 현재 관계의 끝점이면 아무것도 바꾸지 않고 [WorldRestoreBlocked]로 거절한다. 관계는 Neo4j라 PG transaction 밖에서 읽고,
     * 쓰기 직전에 초안 revision과 관계 token이 그대로인지 다시 본다.
     */
    fun restore(worldId:UUID,subject:UUID,revisionId:UUID,request:RestoreWorldRequest):WorldDraftResponse {
        val plan=tx {
            owned(worldId,subject);val state=state(worldId);ready(state);guardApplication(worldId,null)
            sealedRevision(worldId,revisionId);expected(draft(worldId),request.expectedDraftRevision)
            val target=cardVersions.findAllById(revisionCards.findAllByIdRevisionId(revisionId).map { it.versionId }).associateBy { it.cardId }
            val current=cardDrafts.findAllByWorldId(worldId)
            val changes=target.mapValues { fields(payload(it.key,it.value.fields)) }.toMutableMap()
            // 그 버전에 없는 활성 카드는 내용을 두고 삭제 상태로만 바꾼다. 이미 삭제된 카드는 그대로 둔다.
            current.filter { it.cardId !in target && it.fields.lifecycle=="active" }.forEach { changes[it.cardId]=fields(payload(it.cardId,it.fields).copy(lifecycle="removed")) }
            RestorePlan(state.graphVersion,changes,current.filter { it.fields.lifecycle=="active" && changes.getValue(it.cardId).lifecycle!="active" }.associate { it.cardId to it.fields.title })
        }
        val stored=graph.read(worldId)
        if(stored.worldId!=worldId || stored.version!=plan.graphVersion) throw WorldStudioFailure.mismatch()
        val blocked=plan.vanishing.filterKeys { id -> stored.relationships.any { it.sourceCardId==id || it.targetCardId==id } }
        if(blocked.isNotEmpty()) throw WorldRestoreBlocked(blocked.values.toList())
        tx {
            owned(worldId,subject);val state=state(worldId);ready(state);val draft=draft(worldId)
            expected(draft,request.expectedDraftRevision)
            if(state.graphVersion!=plan.graphVersion) throw WorldConflict()
            val rows=cardDrafts.findAllByWorldId(worldId).associateBy { it.cardId }
            plan.changes.forEach { (id,changed) -> rows.getValue(id).let { it.fields=changed;it.updatedAt=Instant.now() } }
            draft.baseWorldRevisionId=revisionId;draft.draftRevision=Math.incrementExact(draft.draftRevision);draft.updatedAt=Instant.now()
        }
        return draft(worldId,subject)
    }

    /**
     * 소유자가 세계관을 지운다(소프트 삭제, 2026-11-17 사용자 결정). 행·초안·확정 버전·이미지·관계는 그대로 두고 [StudioWorld.deletedAt]만 찍어 소유자·공개 조회에서 모두 없는 것으로 만든다.
     * 연결된 소설이 있으면([linked], 정본은 Content의 work.world_studio_id라 호출자가 먼저 읽어 넘긴다) 거절한다. 남의 세계관은 404다.
     */
    fun delete(worldId:UUID,subject:UUID,linked:Boolean) { tx {
        val world=owned(worldId,subject)
        if(linked) throw WorldStudioFailure.linked()
        world.deletedAt=Instant.now()
    } }

    /**
     * 소유자가 끝나지 않은 관계 저장을 마지막으로 완료된 버전으로 되돌린다(#1025).
     * 이미 완료면 그대로 돌려준다. 생성 중단(graphVersion −1)은 빈 관계로 완료한다.
     * Neo4j가 아직 그 버전이면 연결은 유지한 채 버전만 올려 재시도를 막고, 미완료 요청이 이미 반영됐으면 거절한다.
     */
    fun resetIncomplete(worldId:UUID,subject:UUID):WorldDraftResponse {
        data class Plan(val done:Boolean,val version:Long,val key:String,val hash:String)
        val plan=tx {
            owned(worldId,subject);val current=state(worldId)
            if(current.completed) Plan(true,current.graphVersion,"","")
            else { guardNoExpanded(worldId);releaseResetHold(worldId);Plan(false,current.graphVersion,current.requestKey,current.requestHash) }
        }
        if(plan.done) return draft(worldId,subject)
        if(plan.version==-1L) {
            val stored=graph.replace(worldId,-1,plan.key,plan.hash,emptyList())
            if(stored.worldId!=worldId || stored.version!=0L || stored.key!=plan.key || stored.hash!=plan.hash) throw WorldConflict()
            return finishReset(worldId,subject,-1L,0L)
        }
        val current=graph.read(worldId)
        if(current.worldId!=worldId) throw WorldStudioFailure.mismatch()
        val next=Math.incrementExact(plan.version)
        val (resetKey,resetHash)=resetFence(worldId,plan.version,plan.key,plan.hash)
        // ponytail: Neo4j는 같은 관계·같은 회차를 덮어써 이전 연결을 복원할 이력이 없다. 미완료 요청이 이미 반영된 경우(B)는 정리로 되돌리지 않고 거절한다.
        if(current.version==next && current.key==plan.key && current.hash==plan.hash) throw WorldStudioFailure.applied()
        if(current.version==next && current.key==resetKey && current.hash==resetHash) return finishReset(worldId,subject,plan.version,next)
        if(current.version!=plan.version) throw WorldStudioFailure.mismatch()
        val bumped=graph.bump(worldId,plan.version,resetKey,resetHash)
        if(bumped.worldId!=worldId || bumped.version!=next || bumped.key!=resetKey || bumped.hash!=resetHash) throw WorldStudioFailure.mismatch()
        return finishReset(worldId,subject,plan.version,bumped.version)
    }

    private fun finishReset(worldId:UUID,subject:UUID,expectedVersion:Long,version:Long):WorldDraftResponse {
        tx {
            owned(worldId,subject);val current=state(worldId)
            if(current.completed || current.graphVersion!=expectedVersion) throw WorldConflict()
            current.graphVersion=version;current.completed=true;current.requestKey="";current.requestHash="";current.expectedDraftRevision=-1
            states.flush()
        }
        return draft(worldId,subject)
    }

    /** 이 미완료를 잡은 작업이 있으면 정리 전에 가른다. 초기 세계관 적용은 종료 실패 칸이 없어 409다. 원고 구축은 이미 실패 코드가 있으면 failed로 두고 진행하고, 없으면 409다. */
    private fun releaseResetHold(worldId:UUID) {
        if(applications.findFirstByWorldIdAndStatusIn(worldId,listOf("applying","unknown"))!=null) throw WorldConflict()
        val build=buildJobs.findFirstByWorldIdAndStatusIn(worldId,listOf("loading","unknown")) ?: return
        if(build.failureCode==null) throw WorldConflict()
        build.status="failed";buildJobs.flush()
    }

    private fun resetFence(worldId:UUID,version:Long,requestKey:String,requestHash:String):Pair<String,String> {
        val digest=hash("reset",worldId,listOf(version,requestKey,requestHash))
        return "reset:$digest" to digest
    }

    private class RestorePlan(val graphVersion:Long,val changes:Map<UUID,CardFields>,val vanishing:Map<UUID,String>)

    private data class EditPlan(val draft:WorldDraftResponse,val duplicate:Boolean,val graphVersion:Long)
    private fun readDraft(world:StudioWorld,state:WorldRelationshipState):WorldDraftResponse {
        val draft=draft(world.id)
        return WorldDraftResponse(world.id,draft.draftRevision,world.currentRevisionId,draft.baseWorldRevisionId,draft.name,draft.description,
            cardDrafts.findAllByWorldId(world.id).map { payload(it.cardId,it.fields) }.sortedBy { it.id.toString() },emptyList(),state.graphVersion,
            visibility=world.visibility,genre=world.genre,hasCover=world.coverObjectKey!=null)
    }
    private fun sealedRevision(worldId: UUID, id: UUID) =
        revisions.findByIdAndWorldId(id, worldId)?.takeIf { it.sealed } ?: throw WorldNotFound()

    private fun WorldRevision.summary() = WorldRevisionSummaryResponse(worldId, id, revisionNo, name, createdAt.toString())

    private fun readRevision(worldId:UUID,id:UUID):WorldRevisionResponse {
        val revision=sealedRevision(worldId,id)
        val cs=revisionCards.findAllByIdRevisionId(id)
        val saved=cardVersions.findAllById(cs.map { it.versionId }).map { SavedCardResponse(it.id,it.versionNo,it.restoredFromVersionId,payload(it.cardId,it.fields)) }.sortedBy { it.card.id.toString() }
        return WorldRevisionResponse(worldId,id,revision.revisionNo,revision.name,revision.description,revision.parentRevisionId,revision.restoredFromRevisionId,saved,null)
    }
    private fun mergeCards(current:List<CardPayload>,request:EditWorldDraftRequest):List<CardPayload> {
        val updates=request.cards.associateBy { it.id }
        return (current.map { updates[it.id] ?: if(request.replace) it.copy(lifecycle="removed") else it }.associateBy { it.id }+updates).values.toList()
    }
    /** 카드가 가리키는 대표 이미지(#401)는 모두 이 세계관이 올린 것이어야 한다. 다른 세계관의 이미지·없는 ID는 입력 오류이며 아무것도 저장하기 전에 던져 이전 초안이 그대로 남는다. */
    private fun requireCardImages(worldId:UUID,cards:List<CardPayload>) {
        val wanted=cards.mapNotNull { cardImageId(it.semanticMetadata) }.toSet()
        if(wanted.isEmpty()) return
        require(images.findAllById(wanted).filter { it.worldId==worldId }.map { it.id }.toSet()==wanted) { "카드 이미지를 확인하세요." }
    }
    private fun validateName(name:String,description:String) {
        require(name.isNotBlank() && name.length<=100 && description.length<=20000) { "세계관 이름과 설명의 길이를 확인하세요." }
    }
    private fun validateKey(key:String) { require(key.isNotBlank() && key.toByteArray(Charsets.UTF_8).size<=200) { "저장 요청 키는 1~200 바이트여야 합니다." } }
    /**
     * 카드 유형(카테고리, 장르 DEC-56와 같은 방식)은 DB CHECK가 아니라 여기서 card_category 표로 확인한다: 존재하는 코드여야 하고, [activeOnly]이면 새로 정하는 값은 활성이어야 한다.
     * 그 카드가 이미 쓰던 값([current])은 숨긴 카테고리여도 유지할 수 있다. 어긋나면 입력 오류(422)다.
     */
    internal fun requireCardCategories(requested:List<CardPayload>,current:List<CardPayload>,activeOnly:Boolean) {
        val known=cardCategories.findAll().associateBy { it.code }
        val before=current.associate { it.id to it.cardType }
        requested.forEach { card ->
            val category=known[card.cardType]
            require(category!=null && (!activeOnly || category.active || before[card.id]==card.cardType)) { "지원하지 않는 카드 유형입니다." }
        }
    }
    private fun validate(card:CardPayload,confirmed:Boolean) {
        require(card.areaCode in setOf("basic","space","history","society","culture","special","conflict")) { "지원하지 않는 영역입니다." }
        require(card.visibility in setOf("private","public") && card.lifecycle in setOf("active","removed"))
        require(card.title.length<=200 && card.body.length<=3000 && card.classification.length<=50 && card.aliases.size<=100 && card.tags.size<=100)
        require(card.aliases.all { it.length<=200 } && card.tags.all { it.length<=200 })
        if(confirmed) require(card.title.isNotBlank() && card.body.isNotBlank()) { "카드 이름과 내용을 입력하세요." }
    }
    private fun hash(operation:String,id:UUID,value:Any)=MessageDigest.getInstance("SHA-256")
        .digest(mapper.writeValueAsBytes(listOf(operation,id,value))).joinToString("") { "%02x".format(it) }
    private fun fields(c:CardPayload)=CardFields(c.title,c.body,c.cardType,c.areaCode,c.classification,c.aliases.toList(),c.tags.toList(),c.semanticMetadata.toMap(),c.visibility,c.lifecycle)
    private fun payload(id:UUID,c:CardFields)=CardPayload(id,c.title,c.body,c.cardType,c.areaCode,c.classification,c.aliases.toList(),c.tags.toList(),c.semanticMetadata.toMap(),c.visibility,c.lifecycle)
}
