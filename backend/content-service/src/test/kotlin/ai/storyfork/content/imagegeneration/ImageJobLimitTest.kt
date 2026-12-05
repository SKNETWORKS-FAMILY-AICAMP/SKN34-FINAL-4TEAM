package ai.storyfork.content.imagegeneration

import ai.storyfork.content._common.exception.ContentFailure
import ai.storyfork.content.attachment.client.AttachmentStorageClient
import ai.storyfork.content.attachment.service.AttachmentService
import ai.storyfork.content.imagegeneration.client.ImageJobClient
import ai.storyfork.content.imagegeneration.entity.ImageJob
import ai.storyfork.content.imagegeneration.repository.ImageJobRepository
import ai.storyfork.content.imagegeneration.service.ImageJobService
import ai.storyfork.content.imagegeneration.service.ImageReferences
import ai.storyfork.content.imagegeneration.service.dto.ImageRequest
import ai.storyfork.content.work.service.WorkAccessService
import ai.storyfork.content.world.service.WorldCoverService
import ai.storyfork.content.world.service.WorldStudioService
import java.util.UUID
import java.util.concurrent.Callable
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.mockito.ArgumentMatchers.any
import org.mockito.invocation.InvocationOnMock
import org.mockito.Mockito.*
import org.springframework.transaction.PlatformTransactionManager
import org.springframework.transaction.support.SimpleTransactionStatus
import org.springframework.transaction.support.TransactionTemplate
import tools.jackson.databind.json.JsonMapper
import tools.jackson.module.kotlin.KotlinModule

/**
 * NV-04: 이미지 생성은 모든 회원이 동시성 1 큐 하나를 나눠 쓰고 운영자 비용이 든다.
 * 회원 한 명이 진행 중(접수·대기·실행) 작업을 한도 넘게 쌓으면 저장·큐 등록 전에 429로 거절한다.
 */
class ImageJobLimitTest {
 private val jobs=mock(ImageJobRepository::class.java)
 private val client=mock(ImageJobClient::class.java)
 private val manager=mock(PlatformTransactionManager::class.java).also { `when`(it.getTransaction(any())).thenAnswer { SimpleTransactionStatus() } }
 private val mapper=JsonMapper.builder().addModule(KotlinModule.Builder().build()).build()
 private val service=ImageJobService(jobs,client,mock(AttachmentStorageClient::class.java),mock(WorkAccessService::class.java),mock(WorldStudioService::class.java),
  mapper,TransactionTemplate(manager),ImageReferences(mock(AttachmentService::class.java),mock(WorldCoverService::class.java)))
 private val saved=java.util.Collections.synchronizedList(mutableListOf<ImageJob>())
 private val request=ImageRequest(purpose="work_cover",prompt="새벽 항구")
 private fun anyId()=any(UUID::class.java) ?: UUID(0,0)
 private fun active(call:InvocationOnMock)=saved.count { it.owner==call.arguments[0] && it.status in (call.arguments[1] as Collection<*>) }.toLong()
 init {
  `when`(jobs.saveAndFlush(any(ImageJob::class.java))).thenAnswer { (it.arguments[0] as ImageJob).also { job->saved+=job } }
  `when`(jobs.lock(anyId())).thenAnswer { call->saved.firstOrNull { it.id==call.arguments[0] } }
  `when`(jobs.findByOwnerAndRequestKey(anyString(),anyId())).thenAnswer { call->saved.firstOrNull { it.owner==call.arguments[0] && it.requestKey==call.arguments[1] } }
  doAnswer { active(it) }.`when`(jobs).countByOwnerAndStatusIn(anyString(),anyCollection())
 }
 private fun submit(owner:String,key:UUID=UUID.randomUUID())=service.submit(owner,key,request)

 @Test fun `a member has at most three image jobs in flight while other members and same-key retries are unaffected`() {
  val alice=UUID.randomUUID().toString();val bob=UUID.randomUUID().toString()
  val first=UUID.randomUUID()
  submit(alice,first);submit(alice);submit(alice)
  val refused=assertThrows(ContentFailure::class.java){submit(alice)}
  assertEquals(429,refused.status)
  assertEquals("이미지를 만드는 작업이 너무 많아요. 진행 중인 작업이 끝난 뒤 다시 시도해 주세요.",refused.message)
  assertEquals(3,saved.size)
  verify(client,times(3)).submit(anyId())
  // 같은 키 재요청은 한도와 상관없이 기존 작업을 그대로 돌려준다.
  assertEquals(saved[0].id,submit(alice,first).jobId)
  // 다른 회원은 접수된다.
  submit(bob)
  // 끝난 작업은 자리를 비운다.
  saved.first { it.owner==alice }.status="succeeded"
  submit(alice)
  assertEquals(5,saved.size)
 }

 @Test fun `ten simultaneous submissions from one member still admit only three`() {
  // 한도 확인이 저장보다 먼저 끝나 모두 통과하는 경합을 만들려고 개수 조회를 느리게 한다.
  doAnswer { call->active(call).also { Thread.sleep(50) } }.`when`(jobs).countByOwnerAndStatusIn(anyString(),anyCollection())
  val owner=UUID.randomUUID().toString()
  val start=CountDownLatch(1)
  val pool=Executors.newFixedThreadPool(10)
  try {
   val results=List(10) { pool.submit(Callable<Throwable?> { start.await();runCatching { submit(owner) }.exceptionOrNull() }) }
   start.countDown()
   val failures=results.map { it.get(10,TimeUnit.SECONDS) }
   assertEquals(3,failures.count { it==null },"동시에 접수돼 큐에 오른 작업 수")
   assertTrue(failures.filterNotNull().all { it is ContentFailure && it.status==429 })
   assertEquals(3,saved.size)
  } finally { pool.shutdownNow() }
 }

 @Test fun `two simultaneous same-key requests at the last free slot both get the one job instead of a 429`() {
  val owner=UUID.randomUUID().toString()
  submit(owner);submit(owner) // 진행 중 2건이라 자리가 하나 남았다.
  val key=UUID.randomUUID()
  // 두 요청이 모두 잠금 밖의 첫 조회(아직 작업 없음)를 지난 뒤에야 잠금에 들어가게 한다.
  val bothLooked=CountDownLatch(2)
  `when`(jobs.findByOwnerAndRequestKey(owner,key)).thenAnswer {
   bothLooked.countDown();bothLooked.await(5,TimeUnit.SECONDS)
   saved.firstOrNull { it.owner==owner && it.requestKey==key }
  }
  val pool=Executors.newFixedThreadPool(2)
  try {
   val results=List(2) { pool.submit(Callable { runCatching { submit(owner,key).jobId } }) }.map { it.get(10,TimeUnit.SECONDS) }
   assertTrue(results.all { it.isSuccess },"같은 키의 재요청은 한도와 상관없이 기존 작업을 받아야 한다: $results")
   assertEquals(1,results.map { it.getOrThrow() }.toSet().size)
   assertEquals(3,saved.size)
  } finally { pool.shutdownNow() }
 }
}
