package ai.storyfork.content.world.studio.repository

import ai.storyfork.content.world.studio.entity.SettingCardImage
import java.util.UUID
import org.springframework.data.jpa.repository.JpaRepository
import org.springframework.data.jpa.repository.Query
import org.springframework.data.repository.query.Param

interface SettingCardImageRepository : JpaRepository<SettingCardImage, UUID> {
    /** 회원이 소유한 모든 세계관에 올린 카드 이미지 수다. 소프트 삭제한 세계관도 센다(객체 저장소의 바이트는 그대로 남아 있다). */
    @Query("select count(i) from SettingCardImage i, StudioWorld w where i.worldId = w.id and w.ownerSubject = :owner")
    fun countOfOwner(@Param("owner") owner: UUID): Long
}
