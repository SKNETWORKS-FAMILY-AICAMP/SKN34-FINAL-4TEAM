package ai.storyfork.content.world.domain

/** 세계관 하나의 활성 설정 카드·회차 시점 활성 관계 총량 한도(2026-11-30 사용자 결정: 각 1,000,000개, 이전 10,000개). 요청당 1,000개 제한은 따로다. */
object WorldLimits {
    const val MAX_ACTIVE_CARDS=1_000_000
    const val MAX_ACTIVE_RELATIONSHIPS=1_000_000

    fun requireCards(count:Int)=require(count<=MAX_ACTIVE_CARDS) { "설정 카드는 1,000,000개까지 저장할 수 있습니다." }
    fun requireRelationships(count:Int)=require(count<=MAX_ACTIVE_RELATIONSHIPS) { "관계는 1,000,000개까지 저장할 수 있습니다." }
}
