package ai.storyfork.content._common.config

import ai.storyfork.content.world.studio.entity.ManuscriptBuildJob
import ai.storyfork.content.world.studio.entity.ManuscriptBuildLoadStep
import ai.storyfork.content.world.studio.entity.SettingCard
import ai.storyfork.content.world.studio.entity.StudioWorld
import ai.storyfork.content.world.studio.entity.WorldRelationshipState
import ai.storyfork.content.world.studio.entity.WorldRestrictionNotice
import ai.storyfork.content.world.studio.entity.WorldDraft
import ai.storyfork.content.world.studio.entity.WorldSaveRequest
import ai.storyfork.content.world.studio.entity.SampleSeedCompletion
import ai.storyfork.content.world.service.SampleSeedMigrationCallback
import jakarta.persistence.EntityManager
import jakarta.persistence.EntityManagerFactory
import javax.sql.DataSource
import org.flywaydb.core.Flyway
import org.springframework.beans.factory.annotation.Qualifier
import org.springframework.beans.factory.annotation.Value
import org.springframework.context.annotation.*
import org.springframework.data.jpa.repository.config.EnableJpaRepositories
import org.springframework.orm.jpa.*
import org.springframework.orm.jpa.vendor.HibernateJpaVendorAdapter
import org.springframework.transaction.support.TransactionTemplate
import tools.jackson.databind.json.JsonMapper

/** 같은 DB 대상에서 콘텐츠만 소유한다. 새 개발 스키마 전용이며 기존 이력을 자동 repair하지 않는다. */
@Configuration(proxyBeanMethods = false)
@org.springframework.transaction.annotation.EnableTransactionManagement
@EnableJpaRepositories(
    basePackages = ["ai.storyfork.content.work.repository", "ai.storyfork.content.episode.repository", "ai.storyfork.content.episode_version.repository", "ai.storyfork.content.publication.repository", "ai.storyfork.content.world.repository", "ai.storyfork.content.fork.repository", "ai.storyfork.content.proposal.repository", "ai.storyfork.content.plan.repository", "ai.storyfork.content.comment.repository", "ai.storyfork.content.feedbackreport.repository", "ai.storyfork.content.like.repository", "ai.storyfork.content.interest.repository", "ai.storyfork.content.reading.repository", "ai.storyfork.content.editsuggestion.repository", "ai.storyfork.content.notice.repository", "ai.storyfork.content.preprocessing.repository", "ai.storyfork.content.imagegeneration.repository", "ai.storyfork.content.serial.repository"],
    entityManagerFactoryRef = "contentEntityManagerFactory",
    transactionManagerRef = "contentTransactionManager",
)
class ContentPersistenceConfig {
    companion object {
        // One history, globally ordered versions; never scan the root or other owners' leaves.
        val MIGRATION_LOCATIONS = arrayOf(
            "classpath:db/migration/work", "classpath:db/migration/episode",
            "classpath:db/migration/world", "classpath:db/migration/episode_version",
            "classpath:db/migration/publication", "classpath:db/migration/fork",
            "classpath:db/migration/proposal",
            "classpath:db/migration/plan",
            // 회차 원고 전처리 작업 기록(#343, DEC-50). 같은 전역 버전 순서를 쓴다(V41).
            "classpath:db/migration/preprocessing",
            // Development sample rows (generated from infrastructure/sample-data CSV), same global version order.
            "classpath:db/migration/sample",
        )
    }

    @Bean
    @DependsOn("worldStudioEntityManagerFactory")
    fun contentEntityManagerFactory(
        @Qualifier("contentDataSource") ds: DataSource,
        mapper: JsonMapper,
        @Value("\${app.worldstudio.sample-world-link-enabled:true}") sampleWorlds: Boolean,
    ): LocalContainerEntityManagerFactoryBean {
        val flyway = Flyway.configure().dataSource(ds).locations(*MIGRATION_LOCATIONS)
            .table("content_schema_history")
            .baselineOnMigrate(true).baselineVersion("0").validateOnMigrate(true)
        if (sampleWorlds) flyway.callbacks(SampleSeedMigrationCallback(mapper))
        flyway.load().migrate()
        return LocalContainerEntityManagerFactoryBean().apply {
            dataSource = ds
            persistenceUnitName = "content"
            setPackagesToScan("ai.storyfork.content.work.entity", "ai.storyfork.content.episode.entity", "ai.storyfork.content.episode_version.entity", "ai.storyfork.content.publication.entity", "ai.storyfork.content.world.entity", "ai.storyfork.content.fork.entity", "ai.storyfork.content.proposal.entity", "ai.storyfork.content.plan.entity", "ai.storyfork.content.comment.entity", "ai.storyfork.content.feedbackreport.entity", "ai.storyfork.content.like.entity", "ai.storyfork.content.interest.entity", "ai.storyfork.content.reading.entity", "ai.storyfork.content.editsuggestion.entity", "ai.storyfork.content.notice.entity", "ai.storyfork.content.preprocessing.entity", "ai.storyfork.content.imagegeneration.entity", "ai.storyfork.content.serial.entity")
            // 원고 재접수·샘플 연결·제한 알림 이관은 WorldStudio 행과 Content 행을 같은 트랜잭션에서 다룬다.
            setPersistenceUnitPostProcessors({ unit ->
                listOf(ManuscriptBuildJob::class, ManuscriptBuildLoadStep::class, StudioWorld::class,
                    SettingCard::class, WorldRelationshipState::class, WorldDraft::class, WorldSaveRequest::class,
                    SampleSeedCompletion::class, WorldRestrictionNotice::class).forEach { unit.addManagedClassName(it.java.name) }
            })
            jpaVendorAdapter = HibernateJpaVendorAdapter()
            setJpaPropertyMap(mapOf("hibernate.hbm2ddl.auto" to "validate", "hibernate.jdbc.time_zone" to "UTC"))
        }
    }


    @Bean
    fun contentTransactionManager(@Qualifier("contentEntityManagerFactory") factory: EntityManagerFactory) = JpaTransactionManager(factory)

    @Bean(name=["contentTransactions"], defaultCandidate=false)
    fun contentTransactions(@Qualifier("contentTransactionManager") manager: JpaTransactionManager) = TransactionTemplate(manager)

    @Bean("contentEntityManager")
    fun contentEntityManager(@Qualifier("contentEntityManagerFactory") factory: EntityManagerFactory): EntityManager = SharedEntityManagerCreator.createSharedEntityManager(factory)
}
