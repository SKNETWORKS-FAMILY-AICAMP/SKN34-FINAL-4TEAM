import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import '../../test/testLocks'
import { HttpEpisodeRepository } from './HttpEpisodeRepository'
import { EpisodeUseCase } from '../../domain/usecases/EpisodeUseCase'
import { login, refresh } from '../api/auth'

beforeEach(async () => {
  vi.stubGlobal('fetch', vi.fn(async (path: string) => path.endsWith('/csrf')
    ? Response.json({ csrfToken: 'content-csrf' })
    : Response.json({ accessToken: 'content-bearer', user: { id: 'writer', email: 'writer@example.invalid', nickname: 'Writer', operator: false } })))
  await login('writer@example.invalid', 'test-password')
})
afterEach(() => vi.unstubAllGlobals())

it('reads authenticated storage usage and the server item sizes', async () => {
  const usage = {
    items: [
      { id: 'episode', kind: 'manuscript', title: '1화 · 시작', parentTitle: '작품', bytes: 3 },
      { id: 'image', kind: 'manuscript_image', title: '시장.png', parentTitle: '작품 · 1화', bytes: 500 },
    ],
  }
  const fetcher = vi.fn().mockResolvedValue(Response.json(usage))
  const signal = new AbortController().signal

  expect(await new HttpEpisodeRepository(fetcher).storageUsage(signal)).toEqual(usage)
  expect(fetcher).toHaveBeenCalledWith('/api/v1/me/storage-usage', expect.objectContaining({
    method: 'GET', headers: expect.objectContaining({ Authorization: 'Bearer content-bearer' }), signal: expect.any(AbortSignal),
  }))
})

describe('작품 운영 설정', () => {
  it('소유자 경로에서 미설정 상태를 읽고 설정 버전으로 집필 방식을 저장한다', async () => {
    const version = { revision: 1, writingMode: 'assisted', changedAt: '2026-11-19T03:00:00Z' }
    const defaults = { worldUpdateMode: 'manual', proofreadingMode: 'review', autoserialState: 'off' }
    const fetcher = vi.fn()
      .mockResolvedValueOnce(Response.json({ ...defaults, current: { revision: 0, writingMode: null, changedAt: null }, history: [] }))
      .mockResolvedValueOnce(Response.json({ ...defaults, current: version, history: [version] }))
    const api = new EpisodeUseCase(new HttpEpisodeRepository(fetcher))

    expect((await api.workSettings('work 1')).current.writingMode).toBeNull()
    expect((await api.updateWorkSettings('work 1', 0, 'assisted')).history).toEqual([version])
    expect(fetcher).toHaveBeenNthCalledWith(1, '/api/v1/works/work%201/operating-settings', expect.objectContaining({ method: 'GET' }))
    expect(fetcher).toHaveBeenNthCalledWith(2, '/api/v1/works/work%201/operating-settings', expect.objectContaining({
      method: 'PUT', body: JSON.stringify({ revision: 0, writingMode: 'assisted' }),
    }))
  })

  // AI 자율 집필(autonomous)을 저장하면 서버가 켠다(계약 'AI 자율 집필 = 집필 방식'). 읽기·이력에도 같은 값이 온다.
  it('AI 자율 집필(autonomous)을 저장하고 응답의 설정 버전·이력으로 받는다', async () => {
    const version = { revision: 2, writingMode: 'autonomous', changedAt: '2026-11-22T03:00:00Z' }
    const defaults = { worldUpdateMode: 'manual', proofreadingMode: 'review', autoserialState: 'off' }
    const fetcher = vi.fn().mockResolvedValue(Response.json({ ...defaults, current: version, history: [version] }))
    const saved = await new EpisodeUseCase(new HttpEpisodeRepository(fetcher)).updateWorkSettings('w', 1, 'autonomous')
    expect(saved.current).toEqual(version)
    expect(fetcher).toHaveBeenCalledWith('/api/v1/works/w/operating-settings', expect.objectContaining({ method: 'PUT', body: JSON.stringify({ revision: 1, writingMode: 'autonomous' }) }))
  })

  it('실행 중에 AI 자율 집필에서 다른 방식으로 바꾸는 저장의 409 SERIAL_RUNNING은 서버 detail을 그대로 알린다', async () => {
    const detail = 'AI 집필을 실행하는 중이라 지금은 끌 수 없어요. 끝난 뒤에 다시 시도해 주세요.'
    const fetcher = vi.fn().mockResolvedValue(Response.json({ detail, code: 'SERIAL_RUNNING' }, { status: 409 }))
    const error = await new EpisodeUseCase(new HttpEpisodeRepository(fetcher)).updateWorkSettings('w', 2, 'direct').catch((e: unknown) => e)
    expect((error as Error).message).toBe(detail)
    expect((error as Error).cause).toBe('SERIAL_RUNNING')
  })
})

describe('회차 예약 발행', () => {
  const path = '/api/v1/works/w/episodes/2/publication-schedules'
  const scheduledAt = '2099-11-10T01:30:00.000Z'
  const schedule = { id: 's1', versionId: 'v1', scheduledAt, status: 'pending', revision: 0, completedAt: null, failureReason: null }

  it('예약과 실행 결과를 조회하고 취소 신호를 전달한다', async () => {
    const failed = { ...schedule, id: 'old', status: 'failed', completedAt: scheduledAt, failureReason: '공개 제한 중이에요.' }
    const fetcher = vi.fn().mockResolvedValue(Response.json([schedule, failed]))
    const api = new EpisodeUseCase(new HttpEpisodeRepository(fetcher))
    const controller = new AbortController()
    expect(await api.publicationSchedules('w', 2, controller.signal)).toEqual([schedule, failed])
    const [url, request] = fetcher.mock.calls[0]
    expect(url).toBe(path)
    controller.abort()
    expect(request.signal.aborted).toBe(true)
  })

  it.each(['POST', 'PUT'])('%s로 한국 시각과 고정 저장 버전을 전송한다', async method => {
    const fetcher = vi.fn().mockResolvedValue(Response.json(schedule))
    const api = new EpisodeUseCase(new HttpEpisodeRepository(fetcher))
    await api.savePublicationSchedule('w', 2, 'v1', '2099-11-10T10:30', true, method === 'PUT' ? schedule : undefined)
    const [url, request] = fetcher.mock.calls[0]
    expect(url).toBe(method === 'PUT' ? path + '/s1' : path)
    expect(request.method).toBe(method)
    expect(JSON.parse(request.body)).toEqual({ versionId: 'v1', scheduledAt, rightsConfirmed: true, ...(method === 'PUT' ? { revision: 0 } : {}) })
  })

  it('권리 확인과 유효한 미래 시각이 필요하다', async () => {
    const fetcher = vi.fn()
    const api = new EpisodeUseCase(new HttpEpisodeRepository(fetcher))
    await expect(api.savePublicationSchedule('w', 2, 'v1', '2099-11-10T10:30', false)).rejects.toThrow('공개 권리')
    await expect(api.savePublicationSchedule('w', 2, 'v1', '2000-11-10T10:30', true)).rejects.toThrow('미래')
    await expect(api.savePublicationSchedule('w', 2, 'v1', '2099-02-30T10:30', true)).rejects.toThrow('시각')
    expect(fetcher).not.toHaveBeenCalled()
  })

  it('예약 수정 번호로 취소하고 서버가 거절하면 오류를 반환한다', async () => {
    const fetcher = vi.fn()
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(Response.json({ detail: '이미 실행한 예약이에요.' }, { status: 409 }))
    const api = new EpisodeUseCase(new HttpEpisodeRepository(fetcher))
    await expect(api.cancelPublicationSchedule('w', 2, schedule)).resolves.toBeUndefined()
    expect(fetcher.mock.calls[0]).toEqual([path + '/s1?revision=0', expect.objectContaining({ method: 'DELETE' })])
    await expect(api.cancelPublicationSchedule('w', 2, schedule)).rejects.toThrow('이미 실행한 예약이에요.')
  })
})

describe('설정 이력 연결', () => {
  const world = { id: 'w', name: '세계관', revision: 3, mode: 'own', basis: null, draft: null, drafts: [], settings: [], history: [], sourceToken: 't', changes: [] }
  it.each(['read', 'restore'])('이력 %s 요청에 호출자의 취소 신호를 전달한다', async action => {
    const fetcher = vi.fn().mockResolvedValue(Response.json(world))
    const api = new EpisodeUseCase(new HttpEpisodeRepository(fetcher))
    const controller = new AbortController()
    if (action === 'read') await api.world('w', controller.signal)
    else await api.revertSetting('w', 's', 3, 'v1', controller.signal)
    const [url, init] = fetcher.mock.calls[0]
    expect(url).toBe(action === 'read' ? '/api/v1/works/w/world' : '/api/v1/works/w/settings/s/revert')
    if (action === 'restore') expect(JSON.parse(init.body)).toEqual({ revision: 3, versionId: 'v1' })
    controller.abort()
    expect(init.signal.aborted).toBe(true)
  })
})

describe('content authentication bridge', () => {
  it('sends the memory bearer and same-origin credentials on private GET without a csrf request', async () => {
    const fetcher = vi.fn().mockResolvedValue(Response.json([]))
    await new HttpEpisodeRepository(fetcher).list()
    expect(fetcher).toHaveBeenCalledWith('/api/v1/works', expect.objectContaining({
      credentials: 'same-origin', headers: expect.objectContaining({ Authorization: 'Bearer content-bearer' }),
    }))
    expect(fetcher).toHaveBeenCalledTimes(1)
  })
  it.each(['POST', 'PUT'])('adds csrf and bearer to %s without losing the injected fetcher', async method => {
    const value = { title: '제목', body: '본문', revision: 1 }
    const fetcher = vi.fn().mockResolvedValue(method === 'PUT' ? Response.json(value) : Response.json({
      id: 'w', title: '제목', summary: '', visibility: 'private', allowFork: false, source: null, episodes: [], draft: value, revision: 0,
    }))
    const repo = new HttpEpisodeRepository(fetcher)
    if (method === 'PUT') await repo.save('w', value)
    else await repo.create('제목', '')
    expect(fetcher).toHaveBeenCalledWith(expect.any(String), expect.objectContaining({
      method, credentials: 'same-origin', signal: expect.any(AbortSignal),
      headers: expect.objectContaining({ Authorization: 'Bearer content-bearer', 'X-CSRF-TOKEN': 'content-csrf' }),
    }))
  })
  it('preserves caller cancellation and refreshes a private 401 through the existing auth flow', async () => {
    const controller = new AbortController()
    const fetcher = vi.fn().mockResolvedValueOnce(new Response(null, { status: 401 })).mockResolvedValueOnce(Response.json([]))
    await new HttpEpisodeRepository(fetcher).list(controller.signal)
    expect(fetcher).toHaveBeenCalledTimes(2)
    const signal = fetcher.mock.calls[0][1].signal as AbortSignal
    controller.abort()
    expect(signal.aborted).toBe(true)
  })
  it('keeps public GET anonymous even without a memory token', async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => path.endsWith('/csrf') ? Response.json({ csrfToken: 'c' }) : new Response(null, { status: 401 })))
    await refresh().catch(() => {})
    const fetcher = vi.fn().mockResolvedValue(Response.json([]))
    await new HttpEpisodeRepository(fetcher).publicList()
    expect(fetcher).toHaveBeenCalledTimes(1)
    expect(fetcher.mock.calls[0][1].credentials).toBe('same-origin')
    expect(new Headers(fetcher.mock.calls[0][1].headers).has('Authorization')).toBe(false)
    expect(new Headers(fetcher.mock.calls[0][1].headers).has('X-CSRF-TOKEN')).toBe(false)
  })
})

describe('episode API boundary', () => {
  it.each([404,502,504])('handles non-JSON gateway errors (%s)', async status => {
    const repo = new HttpEpisodeRepository(vi.fn().mockResolvedValue(new Response('<html>error</html>', {status})))
    await expect(repo.list()).rejects.toThrow('요청을 처리하지 못했어요.')
  })
  it('rejects an empty successful response with a readable error', async () => {
    const repo = new HttpEpisodeRepository(vi.fn().mockResolvedValue(new Response('')))
    await expect(repo.list()).rejects.toThrow('서버 응답 형식을 확인할 수 없어요.')
  })
  it('does not bind the native fetch function to the repository instance', async () => {
    const fetcher = vi.fn(function(this: unknown) {
      if (this !== undefined) throw new Error('Illegal invocation')
      return Promise.resolve(new Response('[]'))
    })
    await expect(new HttpEpisodeRepository(fetcher).list()).resolves.toEqual([])
  })
  it('rejects malformed server data instead of showing success', async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify([{ id: 'bad' }])))
    await expect(new HttpEpisodeRepository(fetcher).list()).rejects.toThrow('응답')
  })
  it('preserves actionable 409 errors', async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({detail: '최신 원고를 불러와 주세요'}), {status:409}))
    await expect(new HttpEpisodeRepository(fetcher).save('w', {title:'제목',body:'원고',revision:1})).rejects.toThrow('최신 원고')
  })
  it('cannot publish blank text or without rights confirmation', async () => {
    const repo = new HttpEpisodeRepository(vi.fn())
    const send = vi.spyOn(repo, 'publish')
    const useCase = new EpisodeUseCase(repo)
    await expect(useCase.publish('w', {title:'제목',body:' ',revision:1}, true, false)).rejects.toThrow('원고')
    await expect(useCase.publish('w', {title:'제목',body:'본문',revision:1}, false, false)).rejects.toThrow('권리')
    expect(send).not.toHaveBeenCalled()
  })
})

it('public browsing never exposes an editable owner draft', async()=>{
 const fetcher=vi.fn().mockResolvedValue(new Response(JSON.stringify([{id:'p',title:'공개',summary:'',visibility:'public',allowFork:true,allowForkPublication:true,source:null,episodes:[],draft:null,revision:0}])))
 const rows=await new HttpEpisodeRepository(fetcher).publicList()
 expect(rows[0].readOnly).toBe(true)
 expect(rows[0].draft.body).toBe('')
 expect(fetcher.mock.calls[0][0]).toBe('/api/v1/public/works')
})


describe('episode removal contract', () => {
  it('sends a whole episode deletion with bearer, CSRF and the observed revision', async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response(null, {status:204}))
    await expect(new HttpEpisodeRepository(fetcher).deleteEpisode('w',2,7)).resolves.toBeUndefined()
    expect(fetcher).toHaveBeenCalledWith('/api/v1/works/w/episodes/2?revision=7', expect.objectContaining({
      method:'DELETE',
      headers:expect.objectContaining({Authorization:'Bearer content-bearer','X-CSRF-TOKEN':'content-csrf'}),
    }))
  })
  it('sends the observed revision and handles an empty deletion response', async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response(null, {status:204}))
    await new HttpEpisodeRepository(fetcher).deleteDraft('w',2,7)
    expect(fetcher).toHaveBeenCalledWith('/api/v1/works/w/episodes/2/draft?revision=7', expect.objectContaining({method:'DELETE'}))
  })
  it('validates order scope without mutating the episode', async () => {
    const fetcher = vi.fn().mockResolvedValue(Response.json({number:2,candidateNumbers:[2,3],reasons:[],executable:false}))
    expect((await new HttpEpisodeRepository(fetcher).orderScope('w',2)).candidateNumbers).toEqual([2,3])
    expect(fetcher).toHaveBeenCalledWith('/api/v1/works/w/episodes/2/order-scope',expect.objectContaining({method:'GET'}))
  })
})


it('does not treat an unexpected successful deletion response as confirmed removal',async()=>{
  const repo=new HttpEpisodeRepository(vi.fn().mockResolvedValue(new Response('not-json',{status:200})))
  await expect(repo.deleteEpisode('w',1,0)).rejects.toThrow()
})


describe('work update and delete', () => {
  const work = { id: 'w', title: '새 제목', summary: '소개', visibility: 'private', allowFork: false, source: null, episodes: [], draft: { title: '', body: '', revision: 0 }, revision: 0 }
  it('puts title, summary and revision to the work and parses the response', async () => {
    const fetcher = vi.fn().mockResolvedValue(Response.json(work))
    const saved = await new HttpEpisodeRepository(fetcher).updateWork('w', '새 제목', '소개', 3)
    expect(saved.title).toBe('새 제목')
    expect(fetcher).toHaveBeenCalledWith('/api/v1/works/w', expect.objectContaining({ method: 'PUT', body: JSON.stringify({ title: '새 제목', summary: '소개', revision: 3 }) }))
  })
  it('deletes a work and accepts only 204', async () => {
    const ok = vi.fn().mockResolvedValue(new Response(null, { status: 204 }))
    await new HttpEpisodeRepository(ok).deleteWork('w')
    expect(ok).toHaveBeenCalledWith('/api/v1/works/w', expect.objectContaining({ method: 'DELETE' }))
    await expect(new HttpEpisodeRepository(vi.fn().mockResolvedValue(Response.json({}))).deleteWork('w')).rejects.toThrow()
  })
  it('sends registration metadata only when supplied and reads it back', async () => {
    const meta = { creationType: 'ORIGINAL' as const, genres: ['판타지'], hashtags: ['회귀'], rightsConfirmed: true }
    const fetcher = vi.fn().mockResolvedValue(Response.json({ ...work, creationType: 'ORIGINAL', genres: ['판타지'], hashtags: ['회귀'] }))
    const created = await new HttpEpisodeRepository(fetcher).create('제목', '', undefined, meta)
    expect(created.genres).toEqual(['판타지'])
    expect(fetcher).toHaveBeenCalledWith('/api/v1/works', expect.objectContaining({ body: JSON.stringify({ title: '제목', summary: '', ...meta }) }))
    const plain = vi.fn().mockResolvedValue(Response.json(work))
    await new HttpEpisodeRepository(plain).create('제목', '')
    expect(plain).toHaveBeenCalledWith('/api/v1/works', expect.objectContaining({ body: JSON.stringify({ title: '제목', summary: '' }) }))
  })
  it('validates registration and update input before calling the repository', async () => {
    const repo = { create: vi.fn(), updateWork: vi.fn() }
    const useCase = new EpisodeUseCase(repo as never)
    const ok = { creationType: 'ORIGINAL' as const, genres: ['판타지'], hashtags: [], rightsConfirmed: true }
    await expect(useCase.create('제목', '', undefined, { ...ok, genres: [] })).rejects.toThrow('장르')
    await expect(useCase.create('제목', '', undefined, { ...ok, genres: ['a', 'b', 'c'] })).rejects.toThrow('장르')
    await expect(useCase.create('제목', '', undefined, { ...ok, hashtags: Array(11).fill('x') })).rejects.toThrow('해시태그')
    await expect(useCase.create('제목', '', undefined, { ...ok, rightsConfirmed: false })).rejects.toThrow('권리')
    await expect(useCase.updateWork('w', ' ', '', 0)).rejects.toThrow('제목')
    expect(repo.create).not.toHaveBeenCalled()
    expect(repo.updateWork).not.toHaveBeenCalled()
  })
  it('adds genres and hashtags to the update body only when supplied, so leaving them out keeps the stored values', async () => {
    const fetcher = vi.fn().mockResolvedValue(Response.json({ ...work, genres: ['SF'], hashtags: ['회귀'] }))
    const saved = await new HttpEpisodeRepository(fetcher).updateWork('w', '새 제목', '소개', 3, undefined, { genres: ['SF'], hashtags: ['회귀'] })
    expect(saved.genres).toEqual(['SF'])
    expect(saved.hashtags).toEqual(['회귀'])
    expect(fetcher).toHaveBeenCalledWith('/api/v1/works/w', expect.objectContaining({ method: 'PUT', body: JSON.stringify({ title: '새 제목', summary: '소개', revision: 3, genres: ['SF'], hashtags: ['회귀'] }) }))
    // 한쪽만 주면 그쪽만 보낸다. 빈 배열은 '비우기'라 생략과 달리 그대로 보낸다.
    const only = vi.fn().mockResolvedValue(Response.json(work))
    await new HttpEpisodeRepository(only).updateWork('w', '새 제목', '소개', 3, undefined, { hashtags: [] })
    expect(only).toHaveBeenCalledWith('/api/v1/works/w', expect.objectContaining({ body: JSON.stringify({ title: '새 제목', summary: '소개', revision: 3, hashtags: [] }) }))
    const none = vi.fn().mockResolvedValue(Response.json(work))
    await new HttpEpisodeRepository(none).updateWork('w', '새 제목', '소개', 3, undefined, {})
    expect(none).toHaveBeenCalledWith('/api/v1/works/w', expect.objectContaining({ body: JSON.stringify({ title: '새 제목', summary: '소개', revision: 3 }) }))
  })
  it('validates the genres and hashtags of an update like registration and passes valid ones to the repository untouched', async () => {
    const repo = { updateWork: vi.fn().mockResolvedValue(work) }
    const useCase = new EpisodeUseCase(repo as never)
    await expect(useCase.updateWork('w', '제목', '', 0, undefined, { genres: [] })).rejects.toThrow('장르는 1~2개')
    await expect(useCase.updateWork('w', '제목', '', 0, undefined, { genres: ['a', 'b', 'c'] })).rejects.toThrow('장르는 1~2개')
    await expect(useCase.updateWork('w', '제목', '', 0, undefined, { hashtags: Array(11).fill('x') })).rejects.toThrow('해시태그는 10개')
    expect(repo.updateWork).not.toHaveBeenCalled()
    await useCase.updateWork('w', ' 제목 ', ' 소개 ', 2, undefined, { genres: ['판타지', 'SF'], hashtags: [] })
    expect(repo.updateWork).toHaveBeenLastCalledWith('w', '제목', '소개', 2, undefined, { genres: ['판타지', 'SF'], hashtags: [] })
    // 장르·해시태그를 주지 않는 기존 호출은 검증 없이 그대로 통과한다.
    await useCase.updateWork('w', '제목', '', 2)
    expect(repo.updateWork).toHaveBeenLastCalledWith('w', '제목', '', 2, undefined, undefined)
  })
})

describe('episode checkpoints (DEC-43)', () => {
  const version = { id: 'v1', title: '1화', body: '원고', revision: 1, episode: 1, savedAt: '2026-11-01T00:00:00Z' }
  const episode = { number: 1, draft: { title: '1화', body: '원고', revision: 4 }, versions: [version], publishedVersionId: 'v2', inherited: false, updatedAt: null, checkpointStatus: 'content_only' }
  const checkpoints = [{ versionId: 'v1', publishedAt: '2026-11-01T00:01:00Z', active: false }, { versionId: 'v2', publishedAt: '2026-11-02T00:00:00Z', active: true }]
  it('reads each writing episode with its published checkpoints', async () => {
    const rows = await new HttpEpisodeRepository(vi.fn().mockResolvedValue(Response.json([{ ...episode, checkpoints }]))).writingList('w')
    expect(rows[0].checkpoints).toEqual(checkpoints)
  })
  it('reads one writing episode from the existing episode endpoint and rejects a malformed draft (#497)', async () => {
    const fetcher = vi.fn().mockResolvedValue(Response.json({ ...episode, checkpoints }))
    const read = await new HttpEpisodeRepository(fetcher).writingEpisode('w', 2)
    expect(fetcher.mock.calls[0][0]).toBe('/api/v1/works/w/episodes/2')
    expect(read.draft.revision).toBe(episode.draft.revision)
    await expect(new HttpEpisodeRepository(vi.fn().mockResolvedValue(Response.json({ ...episode, draft: { title: 'x' }, checkpoints }))).writingEpisode('w', 2))
      .rejects.toThrow('서버 응답 형식을 확인할 수 없어요.')
  })
  it('rejects a response that omits checkpoints instead of assuming there are none', async () => {
    const fetcher = vi.fn().mockResolvedValue(Response.json([episode]))
    await expect(new HttpEpisodeRepository(fetcher).writingList('w')).rejects.toThrow('서버 응답 형식을 확인할 수 없어요.')
  })
  it('rejects a malformed checkpoint instead of showing it', async () => {
    const fetcher = vi.fn().mockResolvedValue(Response.json([{ ...episode, checkpoints: [{ versionId: 'v1', active: true }] }]))
    await expect(new HttpEpisodeRepository(fetcher).writingList('w')).rejects.toThrow('서버 응답 형식을 확인할 수 없어요.')
  })
  it('reverts by publishing the earlier checkpoint through the existing publish endpoint', async () => {
    const fetcher = vi.fn().mockResolvedValue(Response.json({ ...episode, publishedVersionId: 'v1', checkpoints: checkpoints.map(c => ({ ...c, active: c.versionId === 'v1' })) }))
    const reverted = await new EpisodeUseCase(new HttpEpisodeRepository(fetcher)).publishEpisode('w', 1, 4, 'v1', true)
    const [url, init] = fetcher.mock.calls[0]
    expect(url).toBe('/api/v1/works/w/episodes/1/publish')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body)).toEqual({ revision: 4, versionId: 'v1', rightsConfirmed: true })
    expect(reverted.checkpoints.map(c => [c.versionId, c.active])).toEqual([['v1', true], ['v2', false]])
  })
})

describe('회차 공개 상태와 발행 이력', () => {
  const episode = {number:2,draft:{title:'2화',body:'초안',revision:5},versions:[],publishedVersionId:null,inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[],publicationStatus:'suspended'}
  it.each([false,true])('공개 상태 %s 변경에 revision과 권리 확인을 보내고 상태를 반환한다', async visible => {
    const fetcher=vi.fn().mockResolvedValue(Response.json(episode))
    const api=new EpisodeUseCase(new HttpEpisodeRepository(fetcher))
    const controller=new AbortController()
    const result=await api.setPublicationVisibility('w',2,4,visible,visible,controller.signal)
    expect(result.publicationStatus).toBe('suspended')
    const [url,init]=fetcher.mock.calls[0]
    expect(url).toBe('/api/v1/works/w/episodes/2/visibility')
    expect(init.method).toBe('PUT')
    expect(JSON.parse(init.body)).toEqual({revision:4,visible,rightsConfirmed:visible})
    controller.abort();expect(init.signal.aborted).toBe(true)
  })
  it('권리 확인 없는 재공개는 전송하지 않는다', async () => {
    const fetcher=vi.fn()
    const api=new EpisodeUseCase(new HttpEpisodeRepository(fetcher))
    await expect(api.setPublicationVisibility('w',2,4,true,false)).rejects.toThrow('권리')
    expect(fetcher).not.toHaveBeenCalled()
  })
  it('발행 사건 목록을 보존하고 조회 취소 신호를 연결한다', async () => {
    const publicationHistory=['publish','replace','unpublish','republish'].map(action=>({episode:2,versionId:'v',publishedAt:'2026-11-09T00:00:00Z',action}))
    const fetcher=vi.fn().mockResolvedValue(Response.json({versions:[],proposals:[],publicationHistory}))
    const controller=new AbortController()
    const result=await new EpisodeUseCase(new HttpEpisodeRepository(fetcher)).history('w',controller.signal)
    expect(result.publicationHistory).toEqual(publicationHistory)
    controller.abort();expect(fetcher.mock.calls[0][1].signal.aborted).toBe(true)
  })
  it('history summary는 버전 본문 없는 경로를 부른다', async () => {
    const fetcher = vi.fn().mockResolvedValue(Response.json({
      versions: [{ id: 'v1', title: '1화', body: '', authorNote: '말', revision: 1, episode: 1, savedAt: '2026-11-01T00:00:00Z' }],
      proposals: [], publicationHistory: [],
    }))
    await new EpisodeUseCase(new HttpEpisodeRepository(fetcher)).history('w', undefined, 'summary')
    expect(fetcher.mock.calls[0][0]).toBe('/api/v1/works/w/history?view=summary')
  })
})


it('stops Fork publication through its dedicated authenticated command', async () => {
  const fetcher = vi.fn().mockResolvedValue(new Response(null, { status: 204 }))
  await new HttpEpisodeRepository(fetcher).stopForkPublication('fork-id')
  expect(fetcher).toHaveBeenCalledWith('/api/v1/works/fork-id/fork-publication', expect.objectContaining({ method: 'DELETE' }))
})

it('서버가 항상 보내는 작품 revision이 없는 응답은 거절한다', async () => {
  const value = { id: 'w', title: '작품', summary: '', visibility: 'private', allowFork: false, source: null, episodes: [], draft: { title: '새 회차', body: '', revision: 4 } }
  await expect(new HttpEpisodeRepository(vi.fn().mockResolvedValue(Response.json([value]))).list()).rejects.toThrow('서버 응답 형식을 확인할 수 없어요.')
})

describe('작품과 세계관 연결(DEC-46)', () => {
  const worldId = '11111111-1111-4111-8111-111111111111'
  const owned = { id: 'w', title: '작품', summary: '', visibility: 'private', allowFork: false, source: null, episodes: [], draft: { title: '새 회차', body: '', revision: 0 }, revision: 0 }

  it('소유자 목록 응답의 연결된 세계관 id를 읽고, 그 필드가 없는 응답도 받는다', async () => {
    const fetcher = vi.fn().mockImplementation(async () => Response.json([{ ...owned, worldStudioId: worldId }, { ...owned, id: 'w2', worldStudioId: null }, { ...owned, id: 'w3' }]))
    expect((await new HttpEpisodeRepository(fetcher).list()).map((w) => w.worldStudioId)).toEqual([worldId, null, undefined])
  })

  it('작품에 세계관을 연결하는 PUT을 CSRF와 함께 보내고 서버 결과를 돌려준다', async () => {
    const fetcher = vi.fn().mockImplementation(async () => Response.json({ workId: 'w 1', worldId }))
    const api = new EpisodeUseCase(new HttpEpisodeRepository(fetcher))
    expect(await api.linkWorldStudio('w 1', worldId)).toEqual({ workId: 'w 1', worldId })
    const [url, request] = fetcher.mock.calls[0]
    expect(url).toBe('/api/v1/works/w%201/world-studio')
    expect(request.method).toBe('PUT')
    expect(JSON.parse(request.body)).toEqual({ worldId })
    expect(request.headers).toEqual(expect.objectContaining({ Authorization: 'Bearer content-bearer', 'X-CSRF-TOKEN': 'content-csrf' }))
  })

  it('worldId가 null이면 연결 해제를 보낸다', async () => {
    const fetcher = vi.fn().mockImplementation(async () => Response.json({ workId: 'w', worldId: null }))
    expect(await new EpisodeUseCase(new HttpEpisodeRepository(fetcher)).linkWorldStudio('w', null)).toEqual({ workId: 'w', worldId: null })
    expect(JSON.parse(fetcher.mock.calls[0][1].body)).toEqual({ worldId: null })
  })

  it('이미 다른 작품에 연결된 세계관이면 서버 안내 문구로 실패한다', async () => {
    const fetcher = vi.fn().mockImplementation(async () => Response.json({ detail: '이미 다른 작품에 연결된 세계관이에요.', code: 'WORLD_ALREADY_LINKED' }, { status: 409 }))
    await expect(new EpisodeUseCase(new HttpEpisodeRepository(fetcher)).linkWorldStudio('w', worldId)).rejects.toThrow('이미 다른 작품에 연결된 세계관이에요.')
  })

  it('연결 응답이 계약 모양이 아니면 성공으로 받지 않는다', async () => {
    const fetcher = vi.fn().mockImplementation(async () => Response.json({ workId: 'w', worldId: 'not-a-uuid' }))
    await expect(new EpisodeUseCase(new HttpEpisodeRepository(fetcher)).linkWorldStudio('w', worldId)).rejects.toThrow('서버 응답 형식을 확인할 수 없어요.')
  })
})

describe('Fork가 이어받는 원작 세계관(#365)', () => {
  const worldId = '22222222-2222-4222-8222-222222222222'
  const card = (id: string, title: string, cardType = 'character') => ({
    id, title, body: '본문', cardType, areaCode: 'basic', classification: '', aliases: ['검은 기사'], tags: [], semanticMetadata: { revealFromEpisode: 1 }, visibility: 'public', lifecycle: 'active',
  })
  const answer = (extra: object = {}) => ({
    workId: 'fork', worldId, upto: 2, cards: [card('c1', '카엘'), card('p1', '성문', 'location')], relationships: [], relationshipStatus: 'current', relationshipVersion: 7, ...extra,
  })

  it('소유자 인증으로 읽고 upto를 그대로 보내며 시작 양식에 필요한 카드 필드만 돌려준다', async () => {
    const fetcher = vi.fn().mockImplementation(async () => Response.json(answer()))
    const inherited = await new EpisodeUseCase(new HttpEpisodeRepository(fetcher)).inheritedWorld('fork 1', 4)
    const [url, request] = fetcher.mock.calls[0]
    expect(url).toBe('/api/v1/works/fork%201/inherited-world?upto=4')
    expect(request.method).toBe('GET')
    expect(request.headers).toEqual(expect.objectContaining({ Authorization: 'Bearer content-bearer' }))
    expect(inherited).toEqual({ upto: 2, cards: [{ id: 'c1', title: '카엘', cardType: 'character', aliases: ['검은 기사'] }, { id: 'p1', title: '성문', cardType: 'location', aliases: ['검은 기사'] }], identity: [], relationshipCount: 0 })
  })

  // 「동일 인물」(#485): 시작 양식이 같은 사람의 두 카드를 함께 고르지 못하게 하려고 이어받은 세계관의 identity를 다른 이름 → 본체 쌍으로 받는다.
  it('이어받은 세계관의 「동일 인물」 관계를 다른 이름 → 본체 쌍으로 돌려주고 부정·다른 종류의 관계는 뺀다', async () => {
    const relationship = (rid: string, sourceCardId: string, targetCardId: string, category: string, polarity = 'asserted') =>
      ({ id: rid, sourceCardId, targetCardId, category, label: '', body: '', direction: 'directed', polarity, semanticMetadata: {}, lifecycle: 'active' })
    const fetcher = vi.fn().mockImplementation(async () => Response.json(answer({ relationships: [
      relationship('r1', 'c1', 'p1', 'identity'), relationship('r2', 'p1', 'c1', 'identity', 'denied'), relationship('r3', 'c1', 'p1', 'structural'),
    ] })))
    expect((await new EpisodeUseCase(new HttpEpisodeRepository(fetcher)).inheritedWorld('fork', 4))?.identity).toEqual([{ sourceCardId: 'c1', targetCardId: 'p1' }])
  })

  it('upto를 모르면 쿼리를 붙이지 않는다(서버가 Fork 기준 회차로 읽는다)', async () => {
    const fetcher = vi.fn().mockImplementation(async () => Response.json(answer()))
    await new EpisodeUseCase(new HttpEpisodeRepository(fetcher)).inheritedWorld('fork')
    expect(fetcher.mock.calls[0][0]).toBe('/api/v1/works/fork/inherited-world')
  })

  it('이어받는 세계관이 없으면(worldId null) 없음이다', async () => {
    const fetcher = vi.fn().mockImplementation(async () => Response.json(answer({ worldId: null, upto: 0, cards: [] })))
    expect(await new EpisodeUseCase(new HttpEpisodeRepository(fetcher)).inheritedWorld('fork', 4)).toBeNull()
  })

  it('서버가 거절하거나 응답 모양이 어긋나면 없음으로 바꾸지 않고 실패한다', async () => {
    const refused = vi.fn().mockImplementation(async () => Response.json({ detail: '작품을 찾을 수 없어요.' }, { status: 404 }))
    await expect(new EpisodeUseCase(new HttpEpisodeRepository(refused)).inheritedWorld('fork', 4)).rejects.toThrow('작품을 찾을 수 없어요.')
    const broken = vi.fn().mockImplementation(async () => Response.json(answer({ cards: [{ id: 'c1' }] })))
    await expect(new EpisodeUseCase(new HttpEpisodeRepository(broken)).inheritedWorld('fork', 4)).rejects.toThrow('서버 응답 형식을 확인할 수 없어요.')
  })

  // Fork 세계관 독립(#583) 화면이 '관계 N개'를 보인다. 관계 상태를 모르던 옛 응답은 current로 읽는다.
  it('이어받은 관계 수를 돌려준다', async () => {
    const relationship = (rid: string, category: string, polarity = 'asserted') =>
      ({ id: rid, sourceCardId: 'c1', targetCardId: 'p1', category, label: '', body: '', direction: 'directed', polarity, semanticMetadata: {}, lifecycle: 'active' })
    const relationships = [relationship('r1', 'identity'), relationship('r2', 'structural', 'denied'), relationship('r3', 'emotional')]
    const current = vi.fn().mockImplementation(async () => Response.json(answer({ relationships })))
    expect((await new EpisodeUseCase(new HttpEpisodeRepository(current)).inheritedWorld('fork'))?.relationshipCount).toBe(3)
    const old = vi.fn().mockImplementation(async () => Response.json(answer({ relationships, relationshipStatus: undefined })))
    expect((await new EpisodeUseCase(new HttpEpisodeRepository(old)).inheritedWorld('fork'))?.relationshipCount).toBe(3)
  })

  it('관계 저장소가 시점 상태를 보증하지 못하면(unavailable) 관계 수를 0으로 채우지 않고 null로 돌려준다', async () => {
    const fetcher = vi.fn().mockImplementation(async () => Response.json(answer({ relationships: [], relationshipStatus: 'unavailable' })))
    const inherited = await new EpisodeUseCase(new HttpEpisodeRepository(fetcher)).inheritedWorld('fork')
    expect(inherited?.relationshipCount).toBeNull()
    expect(inherited?.cards).toHaveLength(2) // 카드는 그대로 두고 관계만 알 수 없다
  })
})

describe('Fork 세계관 독립(#583)', () => {
  const worldId = '33333333-3333-4333-8333-333333333333'

  it('내 세계관으로 만드는 POST를 본문 없이 CSRF와 함께 보내고 새 세계관 id를 돌려준다', async () => {
    const fetcher = vi.fn().mockImplementation(async () => Response.json({ workId: 'fork 1', worldId }, { status: 201 }))
    expect(await new EpisodeUseCase(new HttpEpisodeRepository(fetcher)).detachInheritedWorld('fork 1')).toEqual({ workId: 'fork 1', worldId })
    const [url, request] = fetcher.mock.calls[0]
    expect(url).toBe('/api/v1/works/fork%201/inherited-world/detach')
    expect(request.method).toBe('POST')
    expect(request.body).toBeUndefined()
    expect(request.headers).toEqual(expect.objectContaining({ Authorization: 'Bearer content-bearer', 'X-CSRF-TOKEN': 'content-csrf' }))
  })

  it('서버가 거절하면(이어받을 세계관 없음 409·관계 저장소 503) 서버 문구 그대로 실패한다', async () => {
    const refused = vi.fn().mockImplementation(async () => Response.json({ detail: '이어받는 원작 세계관이 없어요.', code: 'FORK_WORLD_NOT_INHERITED' }, { status: 409 }))
    await expect(new EpisodeUseCase(new HttpEpisodeRepository(refused)).detachInheritedWorld('fork')).rejects.toThrow('이어받는 원작 세계관이 없어요.')
    const unavailable = vi.fn().mockImplementation(async () => Response.json({ detail: '관계를 읽지 못해 독립할 수 없어요.' }, { status: 503 }))
    await expect(new EpisodeUseCase(new HttpEpisodeRepository(unavailable)).detachInheritedWorld('fork')).rejects.toThrow('관계를 읽지 못해 독립할 수 없어요.')
  })

  it('응답에 새 세계관 id가 없거나 uuid가 아니면 성공으로 받지 않는다', async () => {
    for (const body of [{ workId: 'fork', worldId: null }, { workId: 'fork', worldId: 'not-a-uuid' }, { workId: 'fork' }]) {
      const fetcher = vi.fn().mockImplementation(async () => Response.json(body, { status: 201 }))
      await expect(new EpisodeUseCase(new HttpEpisodeRepository(fetcher)).detachInheritedWorld('fork')).rejects.toThrow('서버 응답 형식을 확인할 수 없어요.')
    }
  })
})

describe('오류 응답의 code', () => {
  const failure = (body: unknown) => new HttpEpisodeRepository(vi.fn().mockResolvedValue(Response.json(body, { status: 409 })))

  it('code가 있으면 Error.cause에 싣고 문구는 detail 그대로다', async () => {
    const error = await failure({ detail: '이미 실행 중이에요.', code: 'SERIAL_RUNNING' }).deleteWork('w').catch((e: unknown) => e)
    expect(error).toBeInstanceOf(Error)
    expect((error as Error).message).toBe('이미 실행 중이에요.')
    expect((error as Error).cause).toBe('SERIAL_RUNNING')
  })

  // AI 집필이 켜져 있는 동안 소유자의 원고 수정은 서버가 거절한다(계약 'AI 집필 중 원고 잠금'). 화면은 그 문구를 그대로 보인다.
  it.each([
    ['초안 저장(PUT)', (repo: HttpEpisodeRepository) => repo.writeEpisode('w', 1, { title: '제목', body: '원고', revision: 1 }, false)],
    ['저장 버전 발행(POST)', (repo: HttpEpisodeRepository) => repo.publishEpisode('w', 1, 1, 'v1', true)],
    ['회차 삭제(DELETE)', (repo: HttpEpisodeRepository) => repo.deleteEpisode('w', 1, 1)],
  ])('%s의 409 SERIAL_LOCKED는 서버 detail을 그대로 알리고 code를 cause에 싣는다', async (_name, call) => {
    const detail = 'AI 집필 중에는 원고를 수정할 수 없습니다. AI 집필을 끄면 수정할 수 있어요.'
    const error = await call(failure({ detail, code: 'SERIAL_LOCKED' })).catch((e: unknown) => e)
    expect((error as Error).message).toBe(detail)
    expect((error as Error).cause).toBe('SERIAL_LOCKED')
  })

  it('detail 없이 code만 와도 code를 싣고 문구는 기본 안내다', async () => {
    const error = await failure({ code: 'INSUFFICIENT_CREDIT' }).deleteWork('w').catch((e: unknown) => e)
    expect((error as Error).message).toContain('요청을 처리하지 못했어요')
    expect((error as Error).cause).toBe('INSUFFICIENT_CREDIT')
  })

  it('code가 없으면 cause도 없다', async () => {
    const error = await failure({ detail: '서버 문구' }).deleteWork('w').catch((e: unknown) => e)
    expect((error as Error).message).toBe('서버 문구')
    expect((error as Error).cause).toBeUndefined()
  })
})

describe('회차·작품 summary', () => {
  const version = { id: 'v1', title: '1화', body: '원고', authorNote: '말', revision: 1, episode: 1, savedAt: '2026-11-01T00:00:00Z' }
  const episode = {
    number: 1, draft: { title: '1화', body: '원고', authorNote: '말', revision: 4 }, versions: [version],
    publishedVersionId: 'v2', inherited: false, updatedAt: null, checkpointStatus: 'content_only',
    checkpoints: [{ versionId: 'v1', publishedAt: '2026-11-01T00:01:00Z', active: true }], publicationStatus: 'draft' as const, hasDraft: true,
  }
  const work = {
    id: 'w', title: '작품', summary: '소개', visibility: 'private' as const, allowFork: false, source: null, revision: 0,
    episodes: [{ number: 1, version: 1, title: '1화', body: '원고', authorNote: '말', inherited: false }],
    draft: { title: '', body: '', revision: 0 },
  }
  it('summary 목록은 본문만 비우고 lite와 나머지 필드를 남긴다', async () => {
    const lite = { ...episode, lite: true, draft: { ...episode.draft, body: '' }, versions: [{ ...version, body: '' }] }
    const fetcher = vi.fn().mockResolvedValue(Response.json([lite]))
    const signal = new AbortController().signal
    const [row] = await new HttpEpisodeRepository(fetcher).writingList('w', signal, 'summary')
    expect(fetcher.mock.calls[0][0]).toBe('/api/v1/works/w/episodes?view=summary')
    expect(row.lite).toBe(true)
    expect(row.draft.body).toBe('')
    expect(row.draft.authorNote).toBe('말')
    expect(row.versions[0].body).toBe('')
    expect(row.versions[0].authorNote).toBe('말')
    expect(row.publishedVersionId).toBe('v2')
  })
  it('기본 목록은 쿼리 없이 본문을 유지하고 lite가 없거나 null이어도 읽는다', async () => {
    const fetcher = vi.fn().mockResolvedValue(Response.json([episode]))
    const [row] = await new HttpEpisodeRepository(fetcher).writingList('w')
    expect(fetcher.mock.calls[0][0]).toBe('/api/v1/works/w/episodes')
    expect(row.draft.body).toBe('원고')
    expect(row.lite).toBeUndefined()
    const nulled = vi.fn().mockResolvedValue(Response.json([{ ...episode, lite: null }]))
    const [again] = await new HttpEpisodeRepository(nulled).writingList('w')
    expect(again.lite).toBeNull()
    expect(again.draft.body).toBe('원고')
  })
  it('summary 작품 상세는 회차 본문을 비우고 episodesLite를 남긴다', async () => {
    const lite = { ...work, episodesLite: true, episodes: [{ ...work.episodes[0], body: '' }] }
    const fetcher = vi.fn().mockResolvedValue(Response.json(lite))
    const read = await new HttpEpisodeRepository(fetcher).read('w', undefined, 'summary')
    expect(fetcher.mock.calls[0][0]).toBe('/api/v1/works/w?view=summary')
    expect(read.episodesLite).toBe(true)
    expect(read.episodes[0].body).toBe('')
    expect(read.episodes[0].title).toBe('1화')
    expect(read.episodes[0].authorNote).toBe('말')
  })
})
