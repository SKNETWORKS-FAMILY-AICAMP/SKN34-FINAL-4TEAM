import { appContainer } from '../../../../app/appContainer'
import type { EpisodeUseCase } from '../../../../domain/usecases/EpisodeUseCase'
import { useAsyncData } from '../../../shared/useAsyncData'

/** 집필실이 채팅을 처음 열지 정하려고 작품 운영 설정(집필 방식)을 읽는다. 데모(`--mode mockup`)는 읽지 않고 null이다. */
export function useStudioWritingMode(id: string, api: Pick<EpisodeUseCase, 'workSettings'> = appContainer.resolve('episodeUseCase')) {
  const mockup = import.meta.env.MODE === 'mockup'
  return useAsyncData((signal) => mockup ? Promise.resolve(null) : api.workSettings(id, signal), [id, api, mockup])
}
