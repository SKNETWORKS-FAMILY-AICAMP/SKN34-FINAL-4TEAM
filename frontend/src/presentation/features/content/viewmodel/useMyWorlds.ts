import { appContainer } from '../../../../app/appContainer'
import type { WorldStudioUseCase } from '../../../../domain/usecases/WorldStudioUseCase'
import { useAsyncData } from '../../../shared/useAsyncData'

export type MyWorldsApi = Pick<WorldStudioUseCase, 'list' | 'cover' | 'supportsCover'>

/** 세계관 연결 카드가 고를 내 세계관 목록을 읽는다. 표지·공개 확인에 같은 UseCase를 쓰도록 함께 돌려준다. 요청 취소·늦은 응답 무시는 useAsyncData가 맡는다. */
export function useMyWorlds(worlds: MyWorldsApi = appContainer.resolve('worldStudioUseCase')) {
  return { worlds, ...useAsyncData((signal) => worlds.list(signal), [worlds]) }
}
