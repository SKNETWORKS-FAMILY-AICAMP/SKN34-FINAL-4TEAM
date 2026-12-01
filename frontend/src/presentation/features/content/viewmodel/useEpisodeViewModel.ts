import { useEffect, useRef, useState } from 'react'
import { appContainer } from '../../../../app/appContainer'
import type { WritingEpisode, History, Work, WorkRegistration, WorkTaxonomy } from '../../../../domain/entities/content'
import type { EpisodeUseCase } from '../../../../domain/usecases/EpisodeUseCase'
import { type MediaUseCase, validateMediaFile } from '../../../../domain/usecases/MediaUseCase'
import type { WorldStudioUseCase } from '../../../../domain/usecases/WorldStudioUseCase'
import { privateThenUnlink, type WorldRelease } from './unlinkWorld'

type Origin = '' | 'create' | 'fork' | 'link' | 'detach' | 'history' | 'delete'

export function workDeletePrompt(work: Work) {
  return work.source
    ? { title: `「${work.title}」 포크를 삭제할까요?`, description: '서재와 공개 화면에서 숨겨지고 되돌릴 수 없어요. 같은 원작에서 포크를 다시 만들 수 없어요.' }
    : { title: `「${work.title}」 작품을 삭제할까요?`, description: '서재와 공개 화면에서 숨겨지고 되돌릴 수 없어요. 이 작품에서 만들어진 포크는 유지돼요.' }
}

/**
 * `/content` 작품 관리 화면: 작품 생성·작품 정보(제목·소개·장르·해시태그)·표지·분기 정책·분기 정보(공개 중단)·작품 삭제(원작·포크)·분기 만들기·세계관 연결·이력 조회.
 * 작품 목록과 선택은 서재(`/lib?tab=write`)가 맡고, 이 화면은 주소의 `?work=<id>`(workId)가 가리키는 내 작품 하나를 관리하거나 쿼리가 없으면 새 작품을 만든다.
 * 열린 작품(active)은 내 작품 목록에서 workId로 도출하므로 `install`이 목록을 갱신하면 함께 바뀌고, 작품 revision도 항상 서버 응답 값이다.
 * 원고 작성·AI 이어쓰기·회차 공개는 집필실(`/studio/{id}`) 몫이다.
 */
export function useEpisodeViewModel(
  workId: string | null,
  useCase: EpisodeUseCase = appContainer.resolve('episodeUseCase'),
  media: Pick<MediaUseCase, 'upload'> = appContainer.resolve('mediaUseCase'),
  worlds: Pick<WorldStudioUseCase, 'setPublication'> = appContainer.resolve('worldStudioUseCase'),
) {
  const [works, setWorks] = useState<Work[]>([])
  const [loaded, setLoaded] = useState<{ id: string; history: History } | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  /**
   * 마지막 요청을 보낸 자리. 작품 만들기·분기 만들기·세계관 연결·이력 조회는 그 폼·카드·구획이 결과를 직접 보이고(화면 맨 위 알림은 스크롤해 내려간 자리에서 보이지 않는다),
   * 자리가 없는 요청('')의 결과는 화면 맨 위 알림이 보인다.
   */
  const [origin, setOrigin] = useState<Origin>('')
  const [ready, setReady] = useState(false)
  /** 내 작품 목록을 실제로 읽었는지. 읽기에 실패하면(인증 만료 등) 새 작품을 보내지 못하게 한다. */
  const [listed, setListed] = useState(false)
  const [coverRevision, setCoverRevision] = useState(0)
  const alive = useRef(true)
  const inFlight = useRef(false)
  const request = useRef<AbortController | null>(null)
  const active = works.find((w) => w.id === workId) ?? null
  /** 소유자 회차 조회(작성 중인 초안·저장 버전 순번의 근거). 읽는 중이면 null이고, 읽지 못하면 rows 없이 error만 있다. */
  const [writing, setWriting] = useState<{ id: string; rows?: WritingEpisode[]; error?: string } | null>(null)
  /** 열린 작품이 같아도 다시 읽게 하는 신호. works가 바뀔 때마다 읽으면 작품 정보 저장 같은 일에도 무거운 목록을 다시 받으므로 `refresh`만 올린다. */
  const [writingRefresh, setWritingRefresh] = useState(0)
  const selectedId = active?.id
  useEffect(() => {
    if (!selectedId) return
    const controller = new AbortController()
    useCase.writingList(selectedId, controller.signal, 'summary').then(rows => {
      if (!controller.signal.aborted) setWriting({ id: selectedId, rows })
    }).catch(() => {
      if (!controller.signal.aborted) setWriting({ id: selectedId, error: '초안 목록을 불러오지 못했어요.' })
    })
    return () => controller.abort()
  }, [selectedId, useCase, writingRefresh])
  /** 이력은 불러온 작품에서만 보인다(다른 작품으로 바뀌면 사라진다). 이 화면의 저장은 이력 내용을 바꾸지 않으므로 저장해도 남고, 탭을 다시 누르면 새로 읽는다. */
  const history = loaded && loaded.id === active?.id ? loaded.history : null
  const install = (w: Work) => setWorks((list) => [w, ...list.filter((x) => x.id !== w.id)])
  /** 서버가 revision을 올리는 변경(공개 중단 등) 뒤 목록과 열린 작품을 다시 읽는다. */
  const refresh = async () => {
    const id = active?.id
    const list = id && useCase.read ? [await useCase.read(id, undefined, 'summary')] : await useCase.list()
    setWorks(list)
    setWritingRefresh((n) => n + 1)
    setListed(true)
    const w = list.find((x) => x.id === id)
    if (w) install(w)
  }
  useEffect(() => {
    alive.current = true
    const controller = new AbortController()
    const load = workId && useCase.read ? useCase.read(workId, controller.signal, 'summary').then((w) => [w]) : useCase.list(controller.signal)
    load.then((list) => {
      if (!controller.signal.aborted) {
        setWorks(list)
        setListed(true)
        setReady(true)
      }
    }).catch((e: unknown) => {
      if (controller.signal.aborted) return
      // 없는 작품(404)은 불러오기 실패가 아니라 빈 화면이다. 목록에 없을 때와 같다.
      if (workId && e instanceof Error && e.message === '작품을 찾을 수 없어요.') {
        setWorks([])
        setListed(true)
        setReady(true)
        return
      }
      if (!controller.signal.aborted) {
        setError(
          e instanceof Error
            ? e.message
            : 'Core 서버에 연결하지 못했어요. 서버를 실행한 뒤 새로고침해 주세요.',
        )
        setReady(true)
      }
    })
    return () => {
      alive.current = false
      controller.abort()
      request.current?.abort()
    }
  }, [useCase, workId])
  const run = async (fn: () => Promise<void>, at: Origin = '') => {
    if (inFlight.current) return false
    inFlight.current = true
    setBusy(true)
    setError('')
    setNotice('')
    setOrigin(at)
    try {
      await fn()
      return alive.current
    } catch (e) {
      if (alive.current) {
        setError(e instanceof Error ? e.message : '요청에 실패했어요. 다시 시도해 주세요.')
      }
      return false
    } finally {
      inFlight.current = false
      if (alive.current) setBusy(false)
    }
  }
  return {
    writing: writing?.id === selectedId ? writing : null,
    works,
    active,
    history,
    busy,
    error,
    notice,
    origin,
    ready,
    listed,
    coverRevision,
    /**
     * 새 작품의 id와 표지까지 성공했는지(complete)를 돌려준다. 표지 저장만 실패해도 작품은 만들어졌으므로 id를 돌려주고(complete false, 오류는 알림으로 남김),
     * 화면을 떠났거나 생성 자체가 실패하면 null이다. 성공하면 화면이 곧바로 집필실로 이동하므로 성공 알림은 두지 않는다.
     */
    create: async (title: string, summary: string, cover?: File, registration?: WorkRegistration) => {
      let id = null as string | null
      const complete = await run(async () => {
        if (cover) validateMediaFile(cover, true)
        const controller = new AbortController()
        request.current = controller
        const work = await useCase.create(title, summary, controller.signal, registration)
        if (controller.signal.aborted) return
        install(work)
        id = work.id
        if (cover) {
          try {
            await media.upload(
              { kind: 'cover', workId: work.id },
              cover,
              undefined,
              controller.signal,
            )
          } catch (e) {
            if (controller.signal.aborted) return
            // 작품은 만들어져 화면이 그 관리 화면으로 넘어간다. 만들기 폼이 사라지므로 사유는 맨 위 알림이 보인다.
            setOrigin('')
            throw new Error(
              `작품은 생성됐지만 표지 저장에 실패했어요. 작품을 다시 만들지 말고 표지 편집에서 재시도해 주세요. ${
                e instanceof Error ? e.message : ''
              }`,
            )
          }
          if (controller.signal.aborted) return
          setCoverRevision((v) => v + 1)
        }
      }, 'create')
      return alive.current && id ? { id, complete } : null
    },
    reload: () =>
      run(async () => {
        await refresh()
        setNotice('최신 원고를 불러왔어요.')
      }),
    loadHistory: () =>
      run(async () => {
        if (active) setLoaded({ id: active.id, history: await useCase.history(active.id) })
      }, 'history'),
    /** 작품 제목·소개와 바뀐 장르·해시태그 수정. 서버가 돌려준 작품(새 revision 포함)으로 화면을 바꾼다. */
    updateWork: (title: string, summary: string, taxonomy?: WorkTaxonomy) =>
      run(async () => {
        if (!active) return
        install(await useCase.updateWork(active.id, title, summary, active.revision, undefined, taxonomy))
        setNotice('작품 정보를 저장했어요.')
      }),
    policy: (allowFork: boolean, allowForkPublication: boolean) =>
      run(async () => {
        if (!active) return
        install(await useCase.policy(active.id, active.revision, allowFork, allowForkPublication))
        setNotice('분기 생성·공개 허용 설정을 저장했어요.')
      }),
    /**
     * 내 세계관(WorldStudio)과의 1:1 연결(DEC-46). worldId가 null이면 확인을 받고 해제한다. 서버가 돌려준 연결로 열린 작품을 바꾸며 작품 revision은 그대로다.
     * 남의 것·없는 세계관(404)이나 이미 다른 소설에 연결된 세계관(409)은 서버 사유를 오류로 알린다.
     * 공개 세계관의 해제는 연결 해제 경고 대화 상자가 이미 확인을 받아 `release`를 넘기고(그래서 확인을 다시 묻지 않는다), `release.makePrivate`면 세계관을 비공개로 먼저 바꾼 뒤 성공했을 때만 해제한다(결정 4, `privateThenUnlink`).
     * 비공개 요청이 실패하면 해제하지 않고 서버 사유를 이 카드 안에 알린다. 화면을 떠나면 이 요청도 다른 요청처럼 취소하고(`request` 취소 신호), 비공개 응답 뒤 취소됐으면 해제를 보내지 않는다.
     */
    linkWorld: (worldId: string | null, release?: WorldRelease) => {
      if (!worldId && !release && !window.confirm('세계관 연결을 해제할까요? 독자 설정 위키에서 이 세계관의 설정 카드가 사라져요. 세계관과 설정 카드는 그대로 남아요.')) return Promise.resolve(false)
      return run(async () => {
        if (!active) return
        const current = active.worldStudioId
        const makePrivate = !worldId && current ? release?.makePrivate : undefined
        const controller = new AbortController()
        request.current = controller // 화면을 떠나면 목록 효과 정리가 이 요청도 취소한다
        const linked = makePrivate && current
          ? await privateThenUnlink(useCase, worlds, { id: active.id, worldId: current }, makePrivate.genre, controller.signal)
          : await useCase.linkWorldStudio(active.id, worldId)
        if (controller.signal.aborted) return
        install({ ...active, worldStudioId: linked.worldId })
        setNotice(linked.worldId ? '세계관을 연결했어요.' : makePrivate ? '세계관을 비공개로 바꾸고 연결을 해제했어요.' : '세계관 연결을 해제했어요.')
      }, 'link')
    },
    /**
     * 이어받는 원작 세계관을 내 세계관으로 독립시킨다(#583, DEC-37). 확인을 받고 보내며, 서버가 복사해 만든 새 세계관을 열린 작품의 연결로 바꾸고 그 id를 돌려준다(취소·실패·화면 이탈이면 null).
     * 이동은 화면이 한다. 이어받을 것이 없거나 이미 독립했거나(409) 관계 상태를 모르면(503) 서버 사유를 '이어받는 원작 세계관' 카드 안에 알리고(origin `detach`) 연결은 그대로 둔다.
     * 요청 중에는 확인도 다시 묻지 않는다(`run`의 busy가 화면의 버튼과 탭도 잠근다).
     */
    detachWorld: async () => {
      if (!active || inFlight.current || !window.confirm('독립하면 원작 세계관의 이후 변경은 따라오지 않아요. 원작 세계관의 카드와 관계를 내 세계관으로 복사해 이 소설에 연결할까요? 원작 세계관과 다른 포크는 바뀌지 않아요.')) return null
      let id = null as string | null
      await run(async () => {
        const detached = await useCase.detachInheritedWorld(active.id)
        install({ ...active, worldStudioId: detached.worldId })
        id = detached.worldId
      }, 'detach')
      return alive.current ? id : null
    },
    /** 새 분기 작품의 id를 돌려준다(실패하거나 화면을 떠났으면 null). */
    fork: async (episode: number, title: string, direction: string) => {
      let id = null as string | null
      await run(async () => {
        if (!active) return
        const created = await useCase.fork(active.id, episode, title, direction)
        install(created)
        id = created.id
        setNotice('선택한 회차에서 비공개 분기 작품을 만들었어요.')
      }, 'fork')
      return alive.current ? id : null
    },
    /** 분기 작품의 공개를 중단한다. 서버가 revision을 올리므로 끝나면 작품을 다시 읽는다. 발행된 회차와 원고는 남는다. */
    stopFork: () => {
      if (!active?.source || !window.confirm('포크 작품의 공개를 중단할까요? 발행된 회차와 원고는 보존돼요. 대기 중인 예약 발행은 취소되고, 원작이 공개를 허용하지 않으면 다시 공개할 수 없어요.')) return Promise.resolve(false)
      return run(async () => {
        await useCase.stopForkPublication(active.id)
        await refresh()
        setNotice('포크 공개를 중단했어요.')
      })
    },
    /** 원작과 포크를 소프트 삭제한다. 성공하면 true를 반환해 화면이 서재로 이동하므로 성공 안내는 따로 두지 않는다. */
    deleteWork: async (release?: WorldRelease) => {
      if (!active || inFlight.current) return false
      const { title, description } = workDeletePrompt(active)
      if (!release && !window.confirm(`${title} ${description}`)) return false
      const makePrivate = release?.makePrivate
      if (!makePrivate) return run(() => useCase.deleteWork(active.id), 'delete')
      const controller = new AbortController()
      request.current = controller // 화면을 떠나면 목록 효과 정리가 이 요청도 취소한다
      const ok = await run(async () => {
        if (!active.worldStudioId) throw new Error('연결된 세계관을 다시 확인해 주세요.')
        await worlds.setPublication(active.worldStudioId, { visibility: 'private', genre: makePrivate.genre }, controller.signal)
        if (controller.signal.aborted) return
        try {
          await useCase.deleteWork(active.id, controller.signal)
        } catch (error) {
          if (controller.signal.aborted) return
          const detail = error instanceof Error ? ` ${error.message}` : ''
          throw new Error(`세계관은 비공개로 바뀌었지만 작품을 삭제하지 못했어요.${detail}`)
        }
      }, 'delete')
      return ok && !controller.signal.aborted
    },
  }
}
