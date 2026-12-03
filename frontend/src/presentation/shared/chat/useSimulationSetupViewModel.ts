import { appContainer } from '../../../app/appContainer'
import { beatCharacterIds, inheritedCharacters, planBeats, rankByLinks, worldCharacters } from '../../../domain/entities/characterSimulation'
import type { WorldStudioUseCase } from '../../../domain/usecases/WorldStudioUseCase'
import { useAsyncData } from '../useAsyncData'
import { useCardImages } from '../useCardImages'

/** 세계관 관리와 같은 대규모 기준(관계 수, #1038). */
const LARGE_WORLD_RELATIONS = 3000

/**
 * 이 작품에 연결된 내 세계관의 조회 상태. 내 세계관 연결이 없거나 읽기 전용인 원작 세계관을 이어받으면 성공 응답은 null이다.
 * 집필실에서 설정집으로 이동하거나(#601), 비트 거부로 멈춘 장면에서 해당 인물 카드 편집 화면으로 이동할 때 쓴다(#356).
 */
export function useLinkedWorld(workId: string) {
  const worlds = appContainer.resolve('worldStudioUseCase')
  return useAsyncData(async (signal) => (await worlds.list(signal)).find((world) => world.linkedWorkId === workId)?.id ?? null, [worlds, workId])
}

/**
 * 연결한 세계관도 Fork가 이어받는 원작 세계관도 없는 작품인가(#910). 조회 중·실패는 data가 없어 참으로 보지 않는다.
 * 집필실 AI 채팅의 빈 화면이 세계관 탭 안내를 보일지 정한다. 추출이 진행 중이면 새 세계관이 이미 연결돼 있어 거짓이다.
 */
export function useWorldMissing(workId: string, linked: string | null | undefined) {
  const episodes = appContainer.resolve('episodeUseCase')
  // linked는 useLinkedWorld의 결과다(목록을 다시 읽지 않는다). 연결이 없다고 확인됐을 때만 Fork 상속을 묻는다
  return useAsyncData(async (signal) => linked === null && !(await episodes.inheritedWorld(workId, undefined, signal)), [episodes, workId, linked])
}

/**
 * 무대 인물 줄의 프로필 이미지(#1098): 연결 세계관의 인물 카드 대표 이미지를 카드 id로 찾게 한다. 새로 고친 뒤에는 시작 양식의 인물이 없어 세계관에서 다시 읽는다.
 * imageId는 가벼운 summary 카드에도 있어 그것으로 읽고(summary 없는 데모는 전체 읽기), 그림은 `useCardImages`가 imageId마다 한 번 읽는다. 읽지 못하면 imageIds가 없어 첫 글자 원이고 오류로 막지 않는다.
 * ponytail: 연결한 세계관이 없는 Fork(이어받은 원작 세계관)와 운영자 열람은 읽지 않아 늘 첫 글자 원이다.
 */
export function useStageAvatars(workId: string) {
  const worlds = appContainer.resolve('worldStudioUseCase')
  const { data: worldId } = useLinkedWorld(workId)
  const { data: imageIds } = useAsyncData(async (signal) => {
    if (!worldId) return undefined
    const { settings } = worlds.supportsLazyRelations ? (await worlds.readSummary(worldId, signal)).world : await worlds.read(worldId, signal)
    return new Map(worldCharacters(settings).flatMap((character) => (character.imageId ? [[character.id, character.imageId] as const] : [])))
  }, [worlds, worldId])
  return { images: useCardImages(worlds, worldId ?? undefined), imageIds }
}

/**
 * 시뮬레이션 시작 양식(#58 버튼 진입)이 쓰는 값. 양식이 열릴 때마다 다시 읽어 플롯·세계관에서 고친 것을 따른다.
 * - 인물 후보: 이 작품에 연결된 WorldStudio 세계관의 인물 카드(내 세계관 목록에서 linkedWorkId가 이 작품인 것을 읽는다).
 *   서버가 characterIds를 연결 세계관의 활성 인물 카드 id로 검증하므로 레거시 설정집이나 장면 계획의 인물 id는 쓰지 않는다.
 *   연결한 세계관이 없는 Fork는 원작 세계관을 읽기 전용으로 이어받는다(#365): 소유하지 않은 세계관이라 내 세계관 읽기가 아니라
 *   서버가 공개 카드·Fork 기준 회차로 거른 이어받은 카드를 받고, 서버도 같은 카드 집합으로 characterIds를 검증한다.
 * - 흐름 비트: 열린 회차의 장면 계획(기존 StoryPlanUseCase). 참여 인물은 그 비트 문장에 이름이 나오는 카드를 미리 고른다.
 */
/**
 * 연결 세계관의 인물 후보를 관계가 많은 순으로 고른다(주인공이 위로). 관계 수는 summary 응답의 relationshipDegrees다.
 * summary는 카드 목록만 실어(#1038) 인물 문서를 모르므로, 대규모가 아닌 세계관(관계 3000개 이하)은 전체를 다시 읽어 빈 문서 잠금(#357)을 지킨다.
 * 대규모 세계관은 131MB 전체 읽기를 하지 않고 서버 시작 검증에 맡긴다. 메모리 데모(summary 없음)는 전체 읽기 그대로다.
 */
async function linkedCharacters(worlds: WorldStudioUseCase, id: string, signal: AbortSignal) {
  if (!worlds.supportsLazyRelations) return worldCharacters((await worlds.read(id, signal)).settings)
  const summary = await worlds.readSummary(id, signal)
  const large = (summary.relationshipCount ?? 0) > LARGE_WORLD_RELATIONS
  const settings = large ? summary.world.settings : (await worlds.read(id, signal)).settings
  return rankByLinks(worldCharacters(settings), summary.relationshipDegrees)
}

export function useSimulationSetupViewModel(workId: string, episode: number | null, plansVersion = 0) {
  const plans = appContainer.resolve('storyPlanUseCase')
  const worlds = appContainer.resolve('worldStudioUseCase')
  const episodes = appContainer.resolve('episodeUseCase')
  const { data, isLoading, isRefreshing, isError, retry } = useAsyncData(async (signal) => {
    const [list, owned] = await Promise.all([plans.list(workId, signal), worlds.list(signal)])
    const linked = owned.find((world) => world.linkedWorkId === workId)
    // 상한은 지금 여는 회차다. 서버가 Fork 기준 회차를 넘지 않게 자르고 AI 요청의 근거 회차도 같은 규칙으로 잘려, 후보와 서버 검증이 같은 카드 집합이 된다.
    const inherited = linked ? null : await episodes.inheritedWorld(workId, episode ?? undefined, signal)
    const characters = linked ? await linkedCharacters(worlds, linked.id, signal) : inherited ? inheritedCharacters(inherited.cards, inherited.identity) : []
    const beats = planBeats(list, episode)
    return { plansVersion, linked: !!linked, inheritedUpto: inherited?.upto ?? null, characters, beats, characterIds: beatCharacterIds(beats, characters) }
  }, [plans, worlds, episodes, workId, episode], [plansVersion])
  return { ready: data, loading: isLoading, refreshing: isRefreshing || !!data && data.plansVersion !== plansVersion, failed: isError, retry }
}
