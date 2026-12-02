import { appContainer } from '../../../app/appContainer'
import { useAppSelector } from '../../../app/store'
import type { ShellUseCase } from '../../../domain/usecases/ShellUseCase'
import { useAsyncData } from '../useAsyncData'

export function useGnbViewModel(shellUseCase: ShellUseCase = appContainer.resolve('shellUseCase')) {
  const { role, user, noticeVersion } = useAppSelector((s) => s.session)
  const unreadState = useAsyncData(() => shellUseCase.unreadCount(), [shellUseCase, noticeVersion])
  const pendingState = useAsyncData(() => shellUseCase.pendingCount(), [shellUseCase, noticeVersion])
  return {
    role, initial: (user.nick || '나').slice(0, 1),
    unread: unreadState.data ?? 0,
    pending: pendingState.data ?? 0,
    pendingFailed: pendingState.isError && pendingState.data === undefined,
    retryPending: pendingState.retry,
  }
}
