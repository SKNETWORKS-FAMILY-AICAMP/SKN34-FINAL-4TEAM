package ai.storyfork.content.world.relationship

import ai.storyfork.content.world.domain.WorldNotFound
import ai.storyfork.content.world.domain.WorldStudioFailure
import ai.storyfork.content.world.service.dto.RelationshipPayload
import ai.storyfork.content.world.service.dto.RelationshipChange
import ai.storyfork.content.world.service.dto.RelationshipStateResult
import java.time.Duration
import java.util.UUID
import org.neo4j.driver.Driver
import org.neo4j.driver.SessionConfig
import org.neo4j.driver.TransactionConfig
import org.neo4j.driver.TransactionContext
import org.neo4j.driver.exceptions.Neo4jException
import org.springframework.beans.factory.annotation.Value
import org.springframework.stereotype.Repository
import tools.jackson.databind.json.JsonMapper

/**
 * Neo4j 한 트랜잭션에서 관계를 회차별 연결 `(:StudioCard)-[:RELATED {relationId, worldId, fromEpisode, ended, payload}]->(:StudioCard)`로 CAS 기록한다(DEC-51).
 * 시점 조회·저장 회차·변경분 계산·회차 이력은 순수 함수([relationsAsOf]·[saveEpisode]·[episodeEdges]·[relationHistory])가 하고 여기서는 읽고 쓰기만 한다.
 * 관계마다 다른 회차에 기록할 수 있다(요청의 관계별 회차, DEC-54 2단계): [replaceWithEpisodes]·[readAfterWithEpisodes]가 그 쓰기·계산이고 [replace]·[readAfter]는 관계별 회차가 없는 같은 일이다.
 * 세계관 노드(`StudioRelationshipWorld`)의 token·요청 key/hash·잠금은 #132 그대로다. 노드 `count`는 이 세계관의 RELATED 연결 수(종료 연결 포함)이며
 * 읽을 때마다 실제 연결 수와 맞는지 본다. 아직 연결로 옮기지 않은 기존(StudioRelationship) 세계관이 빈 관계 성공으로 보이지 않고 불일치로 드러난다.
 *
 * ponytail: 관계 ID 확인은 `RELATED(relationId)` 인덱스가 없어 모든 연결을 훑는다. 느려지면 [ensureSchema]에 인덱스를 둔다.
 * 관계 ID는 노드가 없어 두 세계관이 같은 새 ID를 동시에 처음 쓰는 경합까지는 잠그지 못한다(이미 커밋된 다른 세계관의 ID는 막는다). 카드는 노드 잠금으로 막는다.
 */
@Repository
class Neo4jRelationshipRepository(private val driver:Driver,private val mapper:JsonMapper,
    @Value("\${app.worldstudio.neo4j.database:neo4j}") private val database:String) {
    @Volatile private var schemaReady=false
    // 대규모 세계관(관계 8만 개) 회차 저장은 그 회차 관계를 다시 읽어 5초를 넘는다(#1038).
    private val timeout=TransactionConfig.builder().withTimeout(Duration.ofSeconds(60)).build()

    /**
     * [episode]화 시점의 관계다. null이면 최신(관계마다 가장 최근 연결)이다. 그 시점 관계가 시작된 회차([RelationshipStateResult.episodes])와
     * 관계마다 그 시점까지의 변화([RelationshipStateResult.history], [episode] 뒤의 변화는 담지 않고 처음 읽을 때 계산한다)를 함께 돌려준다.
     */
    fun read(worldId:UUID,episode:Int?=null):RelationshipStateResult=access {
        driver.session(SessionConfig.forDatabase(database)).use { session -> session.executeRead({ tx -> view(worldId,load(tx,worldId),episode) },timeout) }
    }

    /** 그 시점 활성 관계 수와 카드별 끝점 등장 수. payload는 클라이언트로 보내지 않는다(#1038). */
    fun countAsOf(worldId:UUID,episode:Int?):RelationshipStateResult=slice(worldId,episode,null,null,null,false)

    /** 그 시점 활성 관계 중 [cardId]가 끝점인 것. 끝점 비교는 Cypher에서 한다(#1038). */
    fun touching(worldId:UUID,cardId:UUID,episode:Int?):RelationshipStateResult=slice(worldId,episode,cardId,null,null,true)

    /** 카드에 닿는 관계만 조회하고 그 관계의 이력도 같은 트랜잭션에서 읽는다. */
    fun touchingWithHistory(worldId:UUID,cardId:UUID,episode:Int?):RelationshipStateResult=slice(worldId,episode,cardId,null,null,true,true)

    /** 양 끝이 모두 [cardIds]인 그 시점 활성 관계. 5000개를 넘으면 카드마다 상대 degree가 큰 관계를 먼저 남긴다(#1038). */
    fun among(worldId:UUID,cardIds:List<UUID>,episode:Int?):RelationshipStateResult=slice(worldId,episode,null,cardIds,5000,true)

    /**
     * 회차 시점의 최신 연결을 Cypher에서 고른 뒤 카드 조건으로 거른다.
     * [limit]가 있으면 그 관계를 자르기 전에 모두 읽고, [pickRelationIds]로 고른 뒤 그 payload만 읽는다(#1038).
     * ponytail: 시점 선택은 해당 세계관의 연결을 훑는다. 큰 세계관에서 느려지면 회차별 조회 전략을 추가한다.
     * ponytail: 카드 2000장 사이의 관계 id·끝점을 한 번에 메모리에 올린다. 완전 그래프(관계 수백만)면 페이지로 나눠 고른다.
     */
    private fun slice(worldId:UUID,episode:Int?,card:UUID?,ids:List<UUID>?,limit:Int?,withPayload:Boolean,withHistory:Boolean=false):RelationshipStateResult=access {
        driver.session(SessionConfig.forDatabase(database)).use { session -> session.executeRead({ tx ->
            val rank=limit!=null
            val params=mapOf("world" to worldId.toString(),"episode" to (episode ?: -1),"useCard" to (card!=null),"card" to (card?.toString() ?: ""),
                "useIds" to (ids!=null),"ids" to (ids?.map { it.toString() } ?: emptyList()),"payload" to withPayload,"rank" to rank)
            val result=tx.run(SLICE,params)
            if(!result.hasNext()) throw WorldStudioFailure.mismatch()
            val row=result.single()
            try {
                if(!row["countOk"].asBoolean() || row["bad"].asLong()!=0L) throw WorldStudioFailure.mismatch()
                if(limit!=null) return@executeRead ranked(tx,worldId,row,limit)
                val tips=if(!withPayload) emptyList() else row["page"].asList { item ->
                    val relation=try { mapper.readValue(item["payload"].asString(),RelationshipPayload::class.java) } catch(_:RuntimeException) { throw WorldStudioFailure.mismatch() }
                    relation to item["from"].asInt()
                }
                val degrees=if(withPayload) null else row["degrees"].asList { UUID.fromString(it["id"].asString()) to it["n"].asInt() }.toMap()
                val history = if (withHistory && tips.isNotEmpty()) {
                    val records = tx.run(HISTORY, mapOf("world" to worldId.toString(), "ids" to tips.map { it.first.id.toString() })).list()
                    val edges = records.map { item -> RelationEdge(UUID.fromString(item["rid"].asString()), item["episode"].asInt(), item["ended"].asBoolean(),
                        UUID.fromString(item["source"].asString()), UUID.fromString(item["target"].asString()), if(item["payload"].isNull) null else item["payload"].asString()) }
                    relationHistory(edges, episode).mapValues { (_, run) -> run.map { edge ->
                        val payload = mapper.readValue(requireNotNull(edge.payload), RelationshipPayload::class.java)
                        RelationshipChange(edge.fromEpisode, payload.label, payload.body)
                    } }
                } else emptyMap()
                RelationshipStateResult(worldId,row["version"].asLong(),row["key"].asString(),row["hash"].asString(),tips.map { it.first },
                    tips.associate { it.first.id to it.second },false,if(withPayload) null else row["n"].asInt(),degrees) { history }
            } catch(failure:WorldStudioFailure) { throw failure } catch(_:RuntimeException) { throw WorldStudioFailure.mismatch() }
        },timeout) }
    }

    /** [pickRelationIds]가 고른 관계의 payload만 읽는다. 끝점·회차는 앞 질의에서 이미 정해져 있다. */
    private fun ranked(tx:TransactionContext,worldId:UUID,row:org.neo4j.driver.Record,limit:Int):RelationshipStateResult {
        val degrees=row["degrees"].asList { UUID.fromString(it["id"].asString()) to it["n"].asInt() }.toMap()
        val ends=row["page"].asList { item ->
            RelationEnd(UUID.fromString(item["rid"].asString()),UUID.fromString(item["source"].asString()),UUID.fromString(item["target"].asString())) to item["from"].asInt()
        }
        val (ids,truncated)=pickRelationIds(ends.map { it.first },degrees,limit)
        val fromById=ends.associate { it.first.id to it.second }
        val page=payloads(tx,worldId,ids,fromById)
        return RelationshipStateResult(worldId,row["version"].asLong(),row["key"].asString(),row["hash"].asString(),page,ids.associateWith { fromById.getValue(it) },truncated)
    }

    private fun payloads(tx:TransactionContext,worldId:UUID,ids:List<UUID>,fromById:Map<UUID,Int>):List<RelationshipPayload> {
        if(ids.isEmpty()) return emptyList()
        val result=tx.run(PAYLOADS,mapOf("world" to worldId.toString(),"keys" to ids.map { "$it:${fromById.getValue(it)}" }))
        if(!result.hasNext()) throw WorldStudioFailure.mismatch()
        val found=result.single()["page"].asList { item ->
            try { mapper.readValue(item["payload"].asString(),RelationshipPayload::class.java) } catch(_:RuntimeException) { throw WorldStudioFailure.mismatch() }
        }
        if(found.size!=ids.size || found.map { it.id }.toSet()!=ids.toSet()) throw WorldStudioFailure.mismatch()
        val byId=found.associateBy { it.id }
        return ids.map { byId.getValue(it) }
    }

    /**
     * [rows]를 [episode]화(없으면 마지막 연결 회차)의 관계로 저장한 뒤 생길 **최신 회차 시점**의 관계다. 아무것도 쓰지 않고 저장과 같은 순수 함수([edgesAfterSave])로 계산한다.
     * 「동일 인물」의 사슬·순환을 저장 결과의 최신 시점으로 검사하는 데 쓴다(#485). 토큰은 읽은 그래프의 것이라 호출자가 저장 기준과 맞는지 확인한다.
     */
    fun readAfter(worldId:UUID,rows:List<RelationshipPayload>,episode:Int?=null):RelationshipStateResult=readAfterWithEpisodes(worldId,rows,episode,emptyMap())

    /** [readAfter]인데 [episodes](관계 id → 그 관계의 'N화부터')에 있는 관계는 자기 회차의 연결로 쓴다고 보고 계산한다. */
    fun readAfterWithEpisodes(worldId:UUID,rows:List<RelationshipPayload>,episode:Int?,episodes:Map<UUID,Int>):RelationshipStateResult=access {
        driver.session(SessionConfig.forDatabase(database)).use { session -> session.executeRead({ tx ->
            val stored=load(tx,worldId)
            val wanted=wanted(rows,saveEpisode(stored.edges,episode),episodes)
            view(worldId,Stored(stored.version,stored.key,stored.hash,edgesAfterSave(stored.edges,wanted,episode)),null)
        },timeout) }
    }

    /** 토큰과 최신 관계를 과거 회차 연결 유무와 같은 그래프 스냅샷에서 읽는다. */
    fun readWithHistory(worldId:UUID):Pair<RelationshipStateResult,Boolean> = access {
        driver.session(SessionConfig.forDatabase(database)).use { session -> session.executeRead({ tx ->
            val stored=load(tx,worldId);view(worldId,stored,null) to stored.edges.isNotEmpty()
        },timeout) }
    }

    /**
     * [rows]는 저장 회차 시점의 관계 전체다. 저장 회차는 [episode], 없으면 이 세계관의 마지막 연결 회차(연결이 없으면 1화)이며 그 시점 값과 비교해
     * 바뀐 관계만 그 회차의 연결로 쓰고 빠진 관계는 종료 연결을 쓴다. 저장 회차보다 뒤 회차의 연결은 건드리지 않는다.
     */
    fun replace(worldId:UUID,expected:Long,key:String,hash:String,rows:List<RelationshipPayload>,episode:Int?=null):RelationshipStateResult=
        replaceWithEpisodes(worldId,expected,key,hash,rows,episode,emptyMap())

    /**
     * [replace]인데 [episodes](관계 id → 그 관계의 'N화부터')에 있는 관계는 그 관계의 회차와 비교해 바뀐 것을 자기 회차의 연결로 쓴다(DEC-54 2단계).
     * 회차가 없는 관계와 종료 연결은 저장 회차에 쓴다. 같은 관계·같은 회차의 옛 연결은 덮어쓰고 그 밖의 회차의 연결은 건드리지 않는다.
     */
    fun replaceWithEpisodes(worldId:UUID,expected:Long,key:String,hash:String,rows:List<RelationshipPayload>,episode:Int?,episodes:Map<UUID,Int>):RelationshipStateResult=access {
        ensureSchema()
        driver.session(SessionConfig.forDatabase(database)).use { session -> session.executeWrite({ tx ->
            val params=mapOf("world" to worldId.toString())
            if(expected==-1L) tx.run("MERGE (w:StudioRelationshipWorld {id: \$world}) ON CREATE SET w.version=-1, w.requestKey='', w.requestHash='', w.count=0",params).consume()
            // A dependent write takes Neo4j's node lock before checking the CAS token.
            tx.run("MATCH (w:StudioRelationshipWorld {id: \$world}) SET w.mutex=coalesce(w.mutex,0)+1",params).consume()
            val current=load(tx,worldId)
            if(current.version==Math.incrementExact(expected) && current.key==key && current.hash==hash) return@executeWrite view(worldId,current,episode)
            if(current.version!=expected) throw WorldStudioFailure.mismatch()
            val at=saveEpisode(current.edges,episode)
            val wanted=wanted(rows,at,episodes)
            val changes=episodeEdges(current.edges,wanted,at)
            val checks=params+mapOf("ids" to rows.map { it.id.toString() },"cards" to wanted.flatMap { listOf(it.source,it.target) }.distinct().map { it.toString() })
            // 다른 세계관의 연결이 같은 관계 ID를 쓰거나 다른 세계관이 가진 카드면 그래프에 아무것도 쓰지 않았음이 확정되는 거절이다.
            if(tx.run("MATCH ()-[e:RELATED]->() WHERE e.relationId IN \$ids AND e.worldId <> \$world RETURN count(e) AS n",checks).single()["n"].asLong()!=0L) throw WorldNotFound()
            // MERGE plus a dependent write locks identities before checking ownership, including racing worlds.
            if(tx.run("""UNWIND ${'$'}cards AS id MERGE (n:StudioCard {id:id})
                ON CREATE SET n.worldId=${'$'}world SET n.mutex=coalesce(n.mutex,0)+1
                WITH n WHERE n.worldId <> ${'$'}world RETURN count(n) AS n""",checks).single()["n"].asLong()!=0L) throw WorldNotFound()
            if(changes.isNotEmpty()) {
                // 같은 관계·같은 회차의 옛 연결은 지우고 새로 쓴다(덮어쓰기). 끝점이 바뀌어도 그 회차에는 연결이 하나만 남는다. 관계마다 회차가 다를 수 있어 회차별로 묶어 쓴다.
                for((from,group) in changes.groupBy { it.fromEpisode }) {
                    tx.run("MATCH ()-[e:RELATED {worldId: \$world, fromEpisode: \$episode}]->() WHERE e.relationId IN \$ids DELETE e",
                        params+mapOf("episode" to from,"ids" to group.map { it.relationId.toString() })).consume()
                    val edges=group.map { mapOf("id" to it.relationId.toString(),"source" to it.source.toString(),"target" to it.target.toString(),"ended" to it.ended,"payload" to it.payload) }
                    tx.run("""UNWIND ${'$'}rows AS row MATCH (a:StudioCard {id: row.source}),(b:StudioCard {id: row.target})
                        CREATE (a)-[e:RELATED {relationId: row.id, worldId: ${'$'}world, fromEpisode: ${'$'}episode, ended: row.ended}]->(b) SET e.payload=row.payload""",
                        params+mapOf("episode" to from,"rows" to edges)).consume()
                }
            }
            tx.run("""MATCH (w:StudioRelationshipWorld {id: ${'$'}world}) OPTIONAL MATCH ()-[e:RELATED {worldId: ${'$'}world}]->() WITH w,count(e) AS total
                SET w.version=${'$'}version,w.requestKey=${'$'}key,w.requestHash=${'$'}hash,w.count=total""",
                params+mapOf("version" to Math.incrementExact(expected),"key" to key,"hash" to hash)).consume()
            view(worldId,load(tx,worldId),episode)
        },timeout) }
    }

    /**
     * 연결은 그대로 두고 세계관 노드의 버전만 [expected]+1로 올린다(미완료 정리의 CAS 울타리).
     * [expected]가 아니면 mismatch다. 이미 그 다음 버전이고 key/hash가 같으면 다시 쓰지 않는다.
     */
    fun bump(worldId:UUID,expected:Long,key:String,hash:String):RelationshipStateResult=access {
        ensureSchema()
        driver.session(SessionConfig.forDatabase(database)).use { session -> session.executeWrite({ tx ->
            val params=mapOf("world" to worldId.toString())
            tx.run("MATCH (w:StudioRelationshipWorld {id: \$world}) SET w.mutex=coalesce(w.mutex,0)+1",params).consume()
            val current=load(tx,worldId)
            val next=Math.incrementExact(expected)
            if(current.version==next && current.key==key && current.hash==hash) return@executeWrite view(worldId,current,null)
            if(current.version!=expected) throw WorldStudioFailure.mismatch()
            tx.run("MATCH (w:StudioRelationshipWorld {id: \$world}) SET w.version=\$version, w.requestKey=\$key, w.requestHash=\$hash",
                params+mapOf("version" to next,"key" to key,"hash" to hash)).consume()
            view(worldId,load(tx,worldId),null)
        },timeout) }
    }

    /** 세계관 노드의 토큰과 이 세계관의 모든 연결이다. 시점 선택은 [view]가 한다. */
    private class Stored(val version:Long,val key:String,val hash:String,val edges:List<RelationEdge>)

    private fun load(tx:TransactionContext,worldId:UUID):Stored {
        val result=tx.run("""MATCH (w:StudioRelationshipWorld {id: ${'$'}world})
            OPTIONAL MATCH (a:StudioCard)-[e:RELATED {worldId: ${'$'}world}]->(b:StudioCard)
            RETURN w.version AS version,w.requestKey AS key,w.requestHash AS hash,w.count AS count,
                collect(CASE WHEN e IS NULL THEN null ELSE {relationId:e.relationId,fromEpisode:e.fromEpisode,ended:e.ended,source:a.id,target:b.id,payload:e.payload} END) AS edges""",
            mapOf("world" to worldId.toString()))
        if(!result.hasNext()) throw WorldStudioFailure.mismatch()
        val row=result.single()
        val edges=try { row["edges"].asList { RelationEdge(UUID.fromString(it["relationId"].asString()),it["fromEpisode"].asInt(),it["ended"].asBoolean(),
            UUID.fromString(it["source"].asString()),UUID.fromString(it["target"].asString()),if(it["payload"].isNull) null else it["payload"].asString()) } }
            catch(_:RuntimeException) { throw WorldStudioFailure.mismatch() }
        if(row["count"].asLong()!=edges.size.toLong()) throw WorldStudioFailure.mismatch()
        return Stored(row["version"].asLong(),row["key"].asString(),row["hash"].asString(),edges)
    }

    private fun view(worldId:UUID,stored:Stored,episode:Int?):RelationshipStateResult {
        fun payload(edge:RelationEdge)=try { mapper.readValue(requireNotNull(edge.payload),RelationshipPayload::class.java) } catch(_:RuntimeException) { throw WorldStudioFailure.mismatch() }
        val tips=relationsAsOf(stored.edges,episode)
        return RelationshipStateResult(worldId,stored.version,stored.key,stored.hash,tips.map(::payload).sortedBy { it.id.toString() },tips.associate { it.relationId to it.fromEpisode }) {
            relationHistory(stored.edges,episode).mapValues { (_,run) -> run.map { edge -> payload(edge).let { RelationshipChange(edge.fromEpisode,it.label,it.body) } } }
        }
    }

    /** 저장할 관계 [rows]의 연결이다: 관계마다 [episodes]의 자기 회차, 없으면 저장 회차 [at]에 쓴다. 끝이 빈 관계는 RelationshipInputHelper가 저장 전에 거절하므로 두 끝점은 항상 있다. */
    private fun wanted(rows:List<RelationshipPayload>,at:Int,episodes:Map<UUID,Int>)=
        rows.map { RelationEdge(it.id,episodes[it.id] ?: at,false,requireNotNull(it.sourceCardId),requireNotNull(it.targetCardId),mapper.writeValueAsString(it)) }

    @Synchronized private fun ensureSchema() {
        if(schemaReady) return
        driver.session(SessionConfig.forDatabase(database)).use { session ->
            for(label in listOf("StudioRelationshipWorld","StudioCard"))
                session.run("CREATE CONSTRAINT ${label.lowercase()}_id IF NOT EXISTS FOR (n:$label) REQUIRE n.id IS UNIQUE").consume()
            session.run("CREATE INDEX related_world_id IF NOT EXISTS FOR ()-[e:RELATED]-() ON (e.worldId)").consume()
        }
        schemaReady=true
    }
    private fun <T> access(action:()->T):T=try { action() } catch(_:Neo4jException) { throw WorldStudioFailure.unavailable() }

    private companion object {
        // episode<0 은 최신. rank면 카드 집합의 관계를 payload 없이 모두 모으고, degree는 그 회차 활성 관계 전체로 센다.
        // hist는 관계 참조만 모은다. payload는 rank가 아닐 때만 page에 싣는다.
        val SLICE="""MATCH (w:StudioRelationshipWorld {id: ${'$'}world})
            OPTIONAL MATCH ()-[anyEdge:RELATED {worldId: ${'$'}world}]->()
            WITH w, count(anyEdge) AS total
            OPTIONAL MATCH (:StudioCard)-[e:RELATED {worldId: ${'$'}world}]->(:StudioCard)
            WHERE e IS NULL OR ${'$'}episode < 0 OR e.fromEpisode <= ${'$'}episode
            WITH w, total, e
            ORDER BY e.fromEpisode DESC
            WITH w, total, e.relationId AS rid, collect(e) AS hist
            WITH w, total, rid, [h IN hist WHERE h IS NOT NULL] AS live
            WITH w, total, rid, CASE WHEN size(live)=0 THEN null ELSE live[0] END AS tip, CASE WHEN size(live)=0 THEN 0 ELSE size([h IN live WHERE h.fromEpisode = live[0].fromEpisode]) END AS ties
            ORDER BY rid
            WITH w, total, rid, tip, ties, CASE WHEN tip IS NULL THEN null ELSE startNode(tip).id END AS source, CASE WHEN tip IS NULL THEN null ELSE endNode(tip).id END AS target
            WITH w, total, sum(CASE WHEN tip IS NOT NULL AND ties > 1 THEN 1 ELSE 0 END) AS bad,
                collect(CASE WHEN tip IS NOT NULL AND ties = 1 AND tip.ended = false
                    AND (NOT ${'$'}useCard OR source = ${'$'}card OR target = ${'$'}card)
                    AND (NOT ${'$'}useIds OR (source IN ${'$'}ids AND target IN ${'$'}ids))
                    THEN CASE WHEN ${'$'}rank THEN {rid:rid, from:tip.fromEpisode, source:source, target:target}
                        WHEN ${'$'}payload THEN {rid:rid, from:tip.fromEpisode, payload:tip.payload} ELSE rid END
                    ELSE null END) AS raw,
                collect(CASE WHEN (${'$'}rank OR NOT ${'$'}payload) AND tip IS NOT NULL AND ties = 1 AND tip.ended = false
                    AND (${'$'}rank OR NOT ${'$'}useCard OR source = ${'$'}card OR target = ${'$'}card)
                    AND (${'$'}rank OR NOT ${'$'}useIds OR (source IN ${'$'}ids AND target IN ${'$'}ids))
                    THEN [source, target] ELSE null END) AS ends
            WITH w, total, bad, [t IN raw WHERE t IS NOT NULL] AS tips, [p IN ends WHERE p IS NOT NULL] AS pairs
            CALL (pairs) {
                UNWIND CASE WHEN size(pairs) = 0 THEN [null] ELSE pairs END AS pair
                UNWIND CASE WHEN pair IS NULL THEN [null] ELSE pair END AS card
                WITH card, count(*) AS n
                WITH collect(CASE WHEN card IS NULL THEN null ELSE {id: card, n: n} END) AS rawDegrees
                RETURN [d IN rawDegrees WHERE d IS NOT NULL] AS degrees
            }
            RETURN w.version AS version, w.requestKey AS key, w.requestHash AS hash, w.count = total AS countOk, bad, size(tips) AS n,
                CASE WHEN ${'$'}payload OR ${'$'}rank THEN tips ELSE [] END AS page,
                degrees"""
        // 고른 관계의 그 회차 연결 payload만 읽는다. 키 목록 IN은 Neo4j가 해시로 찾는다(ANY 반복은 연결×키라 1분을 넘었다).
        val PAYLOADS="""MATCH ()-[e:RELATED {worldId: ${'$'}world}]->()
            WHERE e.relationId + ':' + toString(e.fromEpisode) IN ${'$'}keys
            RETURN collect({rid:e.relationId, payload:e.payload}) AS page"""
        val HISTORY="""MATCH (a:StudioCard)-[e:RELATED {worldId: ${'$'}world}]->(b:StudioCard)
            WHERE e.relationId IN ${'$'}ids
            RETURN e.relationId AS rid,e.fromEpisode AS episode,e.ended AS ended,a.id AS source,b.id AS target,e.payload AS payload"""
    }
}
