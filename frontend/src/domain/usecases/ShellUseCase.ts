import type { FeedbackRepository } from '../repositories/FeedbackRepository'
import type { NotificationPrefs, NotificationRepository, PushDevice } from '../repositories/NotificationRepository'

const PENDING_INBOX = ['작가 검토 대기', '수정 진행 중', '발행 대기', '반영 실패']

/** 모든 화면 상단 메뉴(GNB) 배지와 U42 알림함 */
export class ShellUseCase {
  private readonly notificationRepository: NotificationRepository
  private readonly feedbackRepository: FeedbackRepository
  constructor(notificationRepository: NotificationRepository, feedbackRepository: FeedbackRepository) {
    this.notificationRepository = notificationRepository
    this.feedbackRepository = feedbackRepository
  }

  /** 알림 수 조회가 실패해도(비로그인·일시 오류) 그 배지만 0으로 둡니다. 피드백 배지와 따로 읽습니다. */
  unreadCount() { return this.notificationRepository.unreadCount().catch(() => 0) }

  /** 상단바의 처리할 독자 제보 수. 알림 수를 기다리지 않고, 실패는 던집니다. */
  async pendingCount() {
    const inbox = await this.feedbackRepository.listInbox()
    return inbox.filter((i) => PENDING_INBOX.includes(i.status)).length
  }

  listNotifications(cursor?: string | null, signal?: AbortSignal) { return this.notificationRepository.list(cursor, signal) }
  listNoticeGroups(signal?: AbortSignal) { return this.notificationRepository.groups(signal) }
  listNoticeGroupItems(group: Parameters<NotificationRepository['groupItems']>[0], signal?: AbortSignal) { return this.notificationRepository.groupItems(group, signal) }
  getNotification(id: string, signal?: AbortSignal) { return this.notificationRepository.get(id, signal) }
  getPrefs(signal?: AbortSignal) { return this.notificationRepository.getPrefs(signal) }
  markRead(id: string) { return this.notificationRepository.markRead(id) }
  markAllRead(upTo: string) { return this.notificationRepository.markAllRead(upTo) }
  removeNotification(id: string) { return this.notificationRepository.remove(id) }
  savePrefs(prefs: NotificationPrefs) { return this.notificationRepository.savePrefs(prefs) }
  syncPushDevice(device: PushDevice, signal: AbortSignal) { return this.notificationRepository.syncPushDevice(device, signal) }
}
