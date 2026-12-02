import type { InboxItem } from '../entities/feedback'
import { epsOf, isMine, type Work } from '../entities/work'
import type { FeedbackRepository } from '../repositories/FeedbackRepository'
import { FEEDBACK_UNAVAILABLE, type WorkRepository } from '../repositories/WorkRepository'

/** 수신 항목에 작품 제목·현재 문단을 붙입니다. 작품 목록이 아직 없으면 제목은 비고 항목은 그대로 둡니다. */
export function inboxView(items: InboxItem[], works: Work[], sel: string | null) {
  const titled = items.map((x) => ({ ...x, title: works.find((w) => w.id === x.w)?.title ?? '' }))
  const it = titled.find((x) => x.id === sel) ?? titled[0]
  const w = it && works.find((x) => x.id === it.w)
  return { items: titled, it, current: it?.from && w ? epsOf(w)[it.n - 1]?.p[it.pi] ?? '' : '' }
}

export type InboxAct = 'approve' | 'reject' | 'resolve' | 'publishRevision'


/** 목업 inbox()·act==='approve'|'reject'|'resolve'|'publishRevision': U20 독자 피드백함. 원문은 작가가 승인·발행해야만 바뀝니다. */
export class InboxUseCase {
  private readonly workRepository: WorkRepository
  private readonly feedbackRepository: FeedbackRepository
  constructor(workRepository: WorkRepository, feedbackRepository: FeedbackRepository) {
    this.workRepository = workRepository
    this.feedbackRepository = feedbackRepository
  }

  /** 수신함 구획. 작품 목록을 기다리지 않습니다. */
  listItems() { return this.feedbackRepository.listInbox() }

  /** 수신함 구획 안의 작품 제목·문단. 수신함 조회를 기다리지 않습니다. */
  listWorks() { return this.workRepository.listWorks() }

  /** 처리 결과 안내 문구를 돌려줍니다. 내 작품이 아니거나 승인되지 않은 수정안을 발행하려 하면 null */
  async act(id: string, act: InboxAct, answer = ''): Promise<string | null> {
    const [works, inbox, reports] = await Promise.all([this.workRepository.listWorks(), this.feedbackRepository.listInbox(), this.feedbackRepository.listReports()])
    const it = inbox.find((i) => i.id === id)
    const w = it && works.find((x) => x.id === it.w)
    if (!it || !w || !isMine(w)) return null
    if (w.canonical) return FEEDBACK_UNAVAILABLE
    const r = reports.find((x) => x.id === it.rid)
    const save = async (msg: string) => {
      await this.feedbackRepository.saveInbox(it)
      if (r) await this.feedbackRepository.saveReport(r)
      return msg
    }
    if (act === 'approve') {
      const current = epsOf(w)[it.n - 1]?.p[it.pi]
      if (!current || (it.baseText !== undefined && current !== it.baseText)) { it.status = '반영 실패'; return save('원문이 변경되어 수정안을 다시 검토해 주세요') }
      it.baseText = current
      it.status = '승인됨'
      if (r) r.status = '수정 진행 중'
      return save('수정안을 승인했어요. 발행은 별도로 확인해 주세요')
    }
    if (act === 'publishRevision') {
      if (it.status !== '승인됨') return null // 이미 발행했거나 거절한 항목의 상태를 덮어쓰지 않는다
      // 발행은 직접 쓴 회차(w.eps)만: 포크의 원작 스냅샷 회차(n <= snap.eps.length)는 음수 인덱스라 발행 대상에서 빠진다.
      const ep = w.eps[it.n - 1 - (epsOf(w).length - w.eps.length)], text = ep?.p[it.pi]
      if (w.hidden || !text || text !== it.baseText || !it.from || !text.includes(it.from)) { it.status = '반영 실패'; return save('원고나 공개 상태가 바뀌어 발행하지 않았어요') }
      ep.p[it.pi] = text.replace(it.from, it.to ?? '')
      await this.workRepository.saveWork(w)
      it.status = '발행 완료'
      if (r) r.status = '처리 완료'
      return save('수정안을 발행했어요 (데모)')
    }
    if (act === 'reject') {
      it.status = '거절됨'
      if (r) r.status = '처리 완료'
    } else {
      // 목업은 '의도한 설정이에요'·'답변 보내기' 모두 상태를 '처리 완료'로 둡니다 (목업 그대로).
      it.status = '처리 완료'
      it.answer = answer.trim()
      if (r) { r.status = '처리 완료'; if (answer.trim()) r.reply = '작가 답변: ' + answer.trim() }
    }
    return save('처리했어요 (데모)')
  }
}
