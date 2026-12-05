package ai.storyfork.content.writingai.service

import ai.storyfork.content._common.exception.ContentFailure
import ai.storyfork.content._common.exception.checkContent
import ai.storyfork.content._common.helper.MemberLimiter
import ai.storyfork.content.context.service.QaScopeGrant
import ai.storyfork.content.context.service.QaScopeGrants
import ai.storyfork.content.context.service.QaScopeService
import ai.storyfork.content.context.service.dto.QaScopeRequest
import ai.storyfork.content.episode.service.EpisodeService
import ai.storyfork.content.fork.repository.ForkRepository
import ai.storyfork.content.proposal.domain.WritingSelection
import ai.storyfork.content.work.service.WorkAccessService
import ai.storyfork.content.work.service.WorkWorldService
import ai.storyfork.content.world.service.WorldStudioService
import ai.storyfork.content.writingai.client.WritingAiClient
import ai.storyfork.content.writingai.service.dto.ChatSessionCreated
import ai.storyfork.content.writingai.service.dto.WritingAiPage
import ai.storyfork.content.writingai.service.dto.WritingAiRequest
import ai.storyfork.content.writingai.service.dto.WritingAiResponse
import ai.storyfork.content.writingai.service.dto.WritingAiScene
import ai.storyfork.content.writingai.service.dto.WritingAiSimulation
import java.io.OutputStream
import java.util.UUID
import tools.jackson.databind.JsonNode
import tools.jackson.databind.node.ObjectNode

/**
 * 집필 AI 오케스트레이션의 Content 진입점. 로그인한 작가 본인으로 Q&A 조회 범위를 서명해 발급하고,
 * 대화는 작가·작품 scope에 묶는다. 새 턴은 요청의 근거로, resume은 AI가 저장한 멈춘 턴의 근거 회차·판본(basis)으로 토큰을 새로 발급한다(#668).
 * basis가 없는 턴(판본을 저장하기 전에 멈춤, 발행 회차 없이 시작한 턴 #729)은 토큰을 보내지 않아 AI가 그 턴의 토큰(없으면 없음)을 그대로 쓴다.
 * Writing 문맥·웹 조사 질문 같은 단계 입력은 AI가 입력 대기(waiting)로 멈춘 뒤 작가가 resume.inputs로 채운다.
 * 새 턴은 Writing 반영 대상(작품·회차)을, 모든 요청은 작가의 Bearer를 함께 보낸다. Writing 결과를 작가가 resume으로
 * 승인하면 AI가 그 Bearer로 Content MCP `episode_update_draft`를 호출하고, 인가·revision 확인은 기존 Service가 한다.
 *
 * 대화 세션(#331)은 AI의 LangGraph 체크포인터에만 저장한다. Content는 작품 권한을 확인하고 scope를 붙여 중계할 뿐
 * 대화 테이블을 두지 않는다. 다른 작가·작품의 대화는 AI가 scope 불일치로 404를 준다.
 */
internal class WritingAiService(
    private val scopes: QaScopeService,
    private val grants: QaScopeGrants,
    private val client: WritingAiClient,
    private val access: WorkAccessService,
    private val episodes: EpisodeService,
    private val forks: ForkRepository,
    private val workWorlds: WorkWorldService,
    private val worlds: WorldStudioService,
) {
    private val limiter = MemberLimiter()

    /** 회원별 동시 3건·분당 30건 AI 호출 상한 안에서 [action]을 실행한다. 넘으면 [action]을 시작하기 전에 429다(NV-03·NV-08). */
    fun <T> limited(owner: String, action: () -> T): T = limiter.run(owner, action)

    fun run(workId: String, owner: String, authorization: String, request: WritingAiRequest): WritingAiResponse = limited(owner) {
        checkContent(request.resume == null || request.threadId != null, message="이어갈 대화를 지정해 주세요.")
        val threadId = request.threadId ?: UUID.randomUUID().toString()
        WritingAiResponse(threadId, client.orchestrate(message(workId, owner, threadId, request), authorization))
    }

    fun relay(body: Map<String, Any?>, authorization: String, out: OutputStream) = client.stream(body, authorization, out)

    fun open(workId: String, owner: String): ChatSessionCreated {
        access.own(workId, owner)
        return ChatSessionCreated(UUID.randomUUID().toString())
    }

    fun sessions(workId: String, owner: String): JsonNode = client.sessions(owned(workId, owner))
    fun history(workId: String, owner: String, threadId: String): JsonNode = client.history(threadId, owned(workId, owner))
    fun rename(workId: String, owner: String, threadId: String, title: String) = client.rename(threadId, owned(workId, owner), title)
    fun delete(workId: String, owner: String, threadId: String) = client.delete(threadId, owned(workId, owner))
    fun feedback(workId: String, owner: String, threadId: String, index: Int, feedback: String?) =
        client.feedback(threadId, owned(workId, owner), index, feedback)
    fun truncate(workId: String, owner: String, threadId: String, index: Int) =
        client.truncate(threadId, owned(workId, owner), index)

    private fun owned(workId: String, owner: String): String {
        access.own(workId, owner)
        return scopeOf(workId, owner)
    }

    private fun scopeOf(workId: String, owner: String) = "user:$owner/work:$workId"

    /** 장면 조작(resume.scene). 보낸 항목만 담는다. AI 요청 DTO가 모르는 필드를 거절하므로 null 필드를 싣지 않는다. */
    private fun body(scene: WritingAiScene) = buildMap<String, Any?> {
        put("action", scene.action)
        scene.turn?.let { put("turn", it) }
        scene.text?.let { put("text", it) }
        scene.note?.let { put("note", it) }
    }

    /** 시뮬레이션 시작 양식(simulation). 위와 같은 이유로 보낸 항목만 담는다. */
    /** 반영 회차가 이 작품의 활성 회차인지 확인한다(발행 전 초안이어도 된다). 없으면 422이고 권한 같은 다른 오류는 그대로 둔다. */
    private fun requireEpisode(workId: String, owner: String, number: Int) {
        try { episodes.read(workId, owner, number) }
        catch (error: ContentFailure) { throw if (error.status == 404) ContentFailure(422, "반영할 회차를 찾을 수 없어요.") else error }
    }

    /**
     * 작가가 보는 화면(#554)을 사용자 권한으로 다시 확인한다. studio의 회차는 이 작품의 활성 회차이면서 반영 회차(reflect)와 같아야 하고(422),
     * 선택 글은 회차 없이 받지 않는다(#635). world의 세계관은 이 작품에 연결된 작가 본인의 세계관이어야 하며(아니면 422·남의 것은 404)
     * 카드는 그 세계관의 삭제되지 않은 카드여야 한다(422). 화면이 준 id는 인가 근거가 아니다.
     */
    private fun checkPage(workId: String, owner: String, page: WritingAiPage, reflect: Int) {
        checkContent(page.selection == null || page.episode != null, message = "선택한 글의 회차를 알 수 없어요. 집필실에서 회차를 열고 다시 보내 주세요.")
        if (page.kind == "studio") {
            checkContent(page.worldId == null && page.cardId == null, message = "집필실 화면 정보가 올바르지 않아요.")
            page.episode?.let {
                requireEpisode(workId, owner, it)
                checkContent(it == reflect, message = "화면의 회차와 반영할 회차가 달라요. 회차를 다시 열고 보내 주세요.")
            }
            return
        }
        checkContent(page.episode == null && (page.worldId != null || page.cardId == null), message = "세계관 화면 정보가 올바르지 않아요.")
        val world = page.worldId ?: return
        val subject = runCatching { UUID.fromString(owner) }.getOrNull()
        val id = runCatching { UUID.fromString(world) }.getOrNull()
        checkContent(id != null && id == workWorlds.linkedWorldId(workId, owner), message = "이 작품에 연결된 세계관이 아니에요.")
        page.cardId?.let { card ->
            val cardId = runCatching { UUID.fromString(card) }.getOrNull()
            checkContent(cardId != null && worlds.hasCard(id!!, subject ?: throw ContentFailure(404, "세계관을 찾을 수 없어요."), cardId),
                message = "이 세계관의 설정 카드가 아니에요.")
        }
    }

    /** 검증을 통과한 화면 정보. 보낸 항목만 담는다(AI 요청 DTO가 모르는 필드를 거절하므로 null 필드를 싣지 않는다). */
    private fun body(page: WritingAiPage) = buildMap<String, Any?> {
        put("path", page.path)
        put("kind", page.kind)
        page.episode?.let { put("episode", it) }
        page.worldId?.let { put("worldId", it) }
        page.cardId?.let { put("cardId", it) }
        page.view?.let { put("view", it) }
        page.selection?.let { put("selection", it) }
        page.content?.let { content ->
            put("content", buildMap<String, Any?> {
                content.title?.let { put("title", it) }
                put("body", content.body)
                put("unsaved", true)
                content.truncated?.let { put("truncated", it) }
            })
        }
    }

    /**
     * 이어가기 입력은 멈춘 단계([waiting]의 missingInputs)가 물은 것만 받고 아니면 422다(#677). AI는 받은 입력을 턴 전체에 합쳐 쓰기 때문이다.
     * story_context 발췌는 서명 토큰의 근거 회차를 거치지 않으므로 물었어도 받지 않는다.
     */
    private fun checkAsked(waiting: JsonNode, inputs: JsonNode) {
        val asked = waiting.path("missingInputs").values().map { it.asString() }.toSet() - "story_context"
        checkContent(inputs.propertyNames().all { it in asked },
            message = "이 대화가 기다리는 입력이 아니에요. 대화를 다시 불러온 뒤 보내 주세요.")
    }

    /**
     * 채팅 구간 입력(#497): 작가가 입력 대기 카드에서 고른 `inputs.writing_editing.span`(episode·revision·start·end·instruction)을 확인해
     * AI의 `patch`(선택 문장·앞뒤 2,000자·지시)로 바꾼다. 작품 소유는 회차 조회가 확인하고(남의 작품·없는 회차는 그 오류),
     * 초안 revision이 다르면 409, 구간 규칙(공백 아님·5,000자 이하·서로게이트 분할 금지)은 부분 수정과 같은 [WritingSelection]이 422로 막는다.
     * 허용 문맥은 싣지 않는다(AI가 Content MCP로 채운다). span.episode는 멈춘 턴([waiting])의 반영 회차(approvalEpisode)와 같아야 하며
     * 다르거나 알 수 없으면 422다(#635). span 없이 보낸 patch는 422, draft는 episodeNumber가 그 반영 회차이고 context가 없을 때만 받는다(#668).
     */
    private fun patchInputs(workId: String, owner: String, waiting: JsonNode, inputs: JsonNode): JsonNode {
        val writing = inputs.path("writing_editing")
        val span = writing.path("span")
        fun whole(node: JsonNode) = node.takeIf { it.isIntegralNumber && it.canConvertToInt() }?.asInt()
        val reflect = whole(waiting.path("approvalEpisode"))
        if (span.isMissingNode) {
            checkContent(!writing.hasNonNull("patch"), message = "수정할 구간은 초안에서 골라 보내 주세요.")
            if (writing.hasNonNull("draft")) {
                val draft = writing.path("draft")
                checkContent(reflect != null && whole(draft.path("episodeNumber")) == reflect && !draft.has("context"),
                    message = "이 대화에서 쓸 회차의 장면 계획이 아니에요. 대화를 다시 불러온 뒤 보내 주세요.")
            }
            return inputs
        }
        val episode = whole(span.path("episode"))
        val revision = whole(span.path("revision"))
        val start = whole(span.path("start"))
        val end = whole(span.path("end"))
        val instruction = span.path("instruction").takeIf { it.isString }?.asString()
        checkContent(episode != null && revision != null && start != null && end != null &&
            instruction != null && instruction.isNotBlank() && instruction.length <= 2000, message = "수정 구간과 지시를 다시 확인해 주세요.")
        val draft = episodes.read(workId, owner, episode!!).draft
        checkContent(reflect == episode,
            message = "이 대화에서 고칠 회차의 구간이 아니에요. 대화를 다시 불러온 뒤 구간을 골라 주세요.")
        checkContent(draft.revision == revision, 409, "초안이 바뀌었어요. 수정할 구간을 다시 선택해 주세요.")
        val selection = WritingSelection.of(draft.body, start!!, end!!)
        val replaced = (inputs as ObjectNode).deepCopy()
        replaced.putObject("writing_editing").putObject("patch").apply {
            put("selection", selection.before)
            put("instruction", instruction)
            put("precedingText", selection.preceding)
            put("followingText", selection.following)
        }
        return replaced
    }

    /**
     * AI가 저장한 멈춘 턴(이력의 마지막)의 응답.
     * shortcut: 값 두 개를 위해 대화 이력 전체를 읽는다. 긴 대화에서 느리면 AI에 대기 상태만 읽는 경로를 둔다.
     */
    private fun waitingReply(workId: String, owner: String, threadId: String): JsonNode {
        val turns = client.history(threadId, scopeOf(workId, owner)).path("turns")
        return turns.path(turns.size() - 1).path("reply")
    }

    private fun body(form: WritingAiSimulation) = buildMap<String, Any?> {
        put("mode", form.mode)
        form.premise?.let { put("premise", it) }
        form.beats?.let { put("beats", it) }
        put("characterIds", form.characterIds)
    }

    /** AI 요청 본문. 검증·권한 실패는 SSE 응답 헤더를 보내기 전에 여기서 HTTP 오류가 된다. fromTurn은 메시지 수정이다. */
    fun message(workId: String, owner: String, threadId: String, request: WritingAiRequest, fromTurn: Int? = null): Map<String, Any?> {
        checkContent((request.request == null) != (request.resume == null), message="새 요청과 이어가기 중 하나만 보내 주세요.")
        checkContent(fromTurn == null || request.resume == null, message="메시지 수정은 새 요청으로만 보낼 수 있어요.")
        request.simulation?.let { form ->
            checkContent(request.operation == "character_simulation" && request.resume == null,
                message="시뮬레이션 설정은 시뮬레이션 새 요청에서만 보낼 수 있어요.")
            checkContent(form.beats.orEmpty().all { it.length in 1..200 } && form.characterIds.all { it.length in 1..100 },
                message="시뮬레이션 비트는 200자, 인물 id는 100자 이하의 글이어야 해요.")
            checkContent(form.premise == null || form.premise.isNotBlank(), message="시뮬레이션 전제는 비워 둘 수 없어요.")  // 값이 있으면 AI가 1자 이상을 요구한다
        }
        checkContent(request.attachments.isNullOrEmpty() || request.resume == null, message = "첨부는 새 요청에만 보낼 수 있어요.")
        checkContent(request.resume?.refresh != true || !request.resume.approved, message = "제안 다시 받기는 승인과 함께 보낼 수 없어요.")
        checkContent(request.resume == null || request.resume.approved || (request.resume.selected == null && request.resume.edited == null),
            message = "고른 제안·고친 내용은 승인과 함께만 보낼 수 있어요.")
        checkContent(request.resume?.selected?.all { it >= 0 } != false, message = "고른 제안 번호는 0 이상이어야 해요.")
        request.resume?.scene?.let { scene ->
            checkContent(scene.text == null || scene.text.isNotBlank(), message="고친 줄의 글은 비워 둘 수 없어요.")  // AI가 edit의 빈 글을 거절하면 502가 된다
        }
        // 반영 회차는 근거 회차와 다를 수 있다(발행 전 초안을 열어 둔 경우). 새 요청에서만 정하고, 이어가기는 대화에 저장된 target을 쓴다.
        val reflect = request.targetEpisode ?: request.episode
        if (request.resume == null) {
            checkContent(reflect >= request.episode, message="반영할 회차는 근거 회차보다 앞설 수 없어요.")
            // 판본이 없는 턴은 근거 회차가 곧 반영 회차다(확인하지 않은 근거 회차가 지식 상한이 되지 않게, #729)
            checkContent(request.episodeVersionId != null || reflect == request.episode, message="발행 회차 없이 대화할 때는 연 회차만 보낼 수 있어요.")
            // 모델 호출 전에 권한 밖 작품·회차를 막는다. 실제 근거 조회 때 Content가 다시 확정한다.
            // 판본이 없으면(발행 회차 없음, #729) 원고 근거 없이 대화하므로 반영할 초안 회차만 확인한다.
            request.episodeVersionId?.let { scopes.resolve(workId, owner, QaScopeRequest(request.episode, it)) }
            if (reflect != request.episode || request.episodeVersionId == null) requireEpisode(workId, owner, reflect)
            request.page?.let { checkPage(workId, owner, it, reflect) }
        }
        // 이어가기의 episode·episodeVersionId는 작가가 지금 연 회차라 쓰지 않는다(#668).
        val waiting = request.resume?.let { waitingReply(workId, owner, threadId) }
        val grant = if (waiting == null) request.episodeVersionId?.let { QaScopeGrant(workId, owner, request.episode, it) }
            else waiting.path("basis").takeIf { it.isObject }?.let {
                QaScopeGrant(workId, owner, it.path("episode").asInt(), it.path("episodeVersionId").asString())
            }
        val scope = grant?.let { mapOf("scopeToken" to grants.issue(it)) }
        return buildMap {
            put("conversation", mapOf("threadId" to threadId, "scope" to scopeOf(workId, owner)))
            if (request.resume != null) {
                put("resume", buildMap {
                    put("approved", request.resume.approved)
                    scope?.let { put("scope", it) }
                    request.resume.inputs?.let {
                        checkAsked(waiting!!, it)
                        put("inputs", patchInputs(workId, owner, waiting, it))
                    }
                    request.resume.scene?.let { put("scene", body(it)) }
                    if (request.resume.refresh == true) put("refresh", true)
                    request.resume.selected?.let { put("selected", it) }
                    request.resume.edited?.let { put("edited", it) }
                })
            } else {
                put("request", request.request)
                put("scope", scope)
                // episode는 AI가 승인 뒤 초안을 쓸 회차다. 근거 회차와 다르면 baseEpisode로 근거 회차(세계관 지식 상한)를 따로 알린다.
                put("target", buildMap<String, Any> {
                    put("workId", workId)
                    put("episode", reflect)
                    if (reflect != request.episode) put("baseEpisode", request.episode)
                    request.episodeVersionId?.let { put("episodeVersionId", it) }
                    // Fork 작품 요청은 AI 추적이 가를 수 있게 알린다(DEC-55). 아니면 키를 싣지 않는다(AI 요청 DTO가 모르는 필드를 거절한다).
                    if (forks.existsById(workId)) put("fork", true)
                })
                request.operation?.let { put("operation", it) }
                request.simulation?.let { put("simulation", body(it)) }
                request.page?.let { put("page", body(it)) }
                if (!request.attachments.isNullOrEmpty()) put("attachments", request.attachments.map { mapOf("name" to it.name, "mediaType" to it.mediaType, "data" to it.data) })
                fromTurn?.let { put("fromTurn", it) }
            }
        }
    }
}
