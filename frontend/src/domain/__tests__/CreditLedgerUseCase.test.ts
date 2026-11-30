import { describe, expect, it, vi } from 'vitest'

import type { CreditBalance, CreditHistoryItem } from '../entities/creditLedger'
import { creditHistoryDetail, creditHistoryLabel, creditHistorySign, creditHistorySourceLine, creditHistoryTitle, creditKindLabel, creditOperationLabel } from '../entities/creditLedger'
import type { CreditLedgerRepository } from '../repositories/CreditLedgerRepository'
import { CreditLedgerUseCase } from '../usecases/CreditLedgerUseCase'

const balance: CreditBalance = { total: 40, items: [{ kind: 'reward', remaining: 10, expiresAt: '2026-12-01T00:00:00+09:00' }] }
const history: CreditHistoryItem[] = [{ type: 'grant', kind: 'reward', amount: 10, occurredAt: '2026-11-10T01:00:00Z' }]
const repo = (over: Partial<CreditLedgerRepository> = {}): CreditLedgerRepository => ({ balance: async () => balance, history: async () => history, ...over })

describe('CreditLedgerUseCase', () => {
  it('보유 크레딧과 지급·사용·소멸 내역을 함께 돌려준다', async () => {
    expect(await new CreditLedgerUseCase(repo()).overview()).toEqual({ balance, history })
  })

  it('둘 중 하나라도 읽지 못하면 일부만 보여 주지 않고 실패한다', async () => {
    await expect(new CreditLedgerUseCase(repo({ history: async () => { throw new Error('boom') } })).overview()).rejects.toThrow('boom')
    await expect(new CreditLedgerUseCase(repo({ balance: async () => { throw new Error('boom') } })).overview()).rejects.toThrow('boom')
  })

  it('취소 신호를 두 조회에 모두 전달한다', async () => {
    const balanceFn = vi.fn(async () => balance), historyFn = vi.fn(async () => history)
    const signal = new AbortController().signal
    await new CreditLedgerUseCase(repo({ balance: balanceFn, history: historyFn })).overview(signal)
    expect(balanceFn).toHaveBeenCalledWith(signal)
    expect(historyFn).toHaveBeenCalledWith(signal)
  })

  it('잔액만 읽고 지급·사용·소멸 내역은 읽지 않는다(계정 메뉴의 보유 크레딧 줄)', async () => {
    const historyFn = vi.fn(async () => history)
    expect(await new CreditLedgerUseCase(repo({ history: historyFn })).balance()).toEqual(balance)
    expect(historyFn).not.toHaveBeenCalled()
  })

  it('잔액 조회에도 취소 신호를 전달하고 실패는 그대로 알린다', async () => {
    const balanceFn = vi.fn(async (_signal?: AbortSignal) => balance)
    const signal = new AbortController().signal
    await new CreditLedgerUseCase(repo({ balance: balanceFn })).balance(signal)
    expect(balanceFn).toHaveBeenCalledWith(signal)
    await expect(new CreditLedgerUseCase(repo({ balance: async () => { throw new Error('boom') } })).balance()).rejects.toThrow('boom')
  })
})

describe('크레딧 표시 이름', () => {
  it('지급 종류 코드를 화면 이름으로 바꾸고 모르는 코드는 그대로 둔다', () => {
    expect(creditKindLabel('signup-trial')).toBe('가입 체험 크레딧')
    expect(creditKindLabel('reward')).toBe('보상 크레딧')
    expect(creditKindLabel('event')).toBe('이벤트 크레딧')
    expect(creditKindLabel('operator')).toBe('운영자 지급 크레딧')
    expect(creditKindLabel('new-kind')).toBe('new-kind')
  })
  it('내역 종류를 지급·사용·소멸로 부르고 운영자 회수는 사용과 구분해 회수로 부른다', () => {
    expect(creditHistoryLabel).toEqual({ grant: '지급', spend: '사용', expire: '소멸', revoke: '회수' })
    // 내역 표의 변동 부호: 지급만 +이고 사용·소멸·회수는 -다.
    expect(creditHistorySign).toEqual({ grant: '+', spend: '-', expire: '-', revoke: '-' })
  })

  it('사용처 접두사를 화면 이름으로 바꾸고 모르는 접두사는 그대로 둔다', () => {
    expect(creditOperationLabel('serial-run')).toBe('AI 자율 연재 · 회차 집필')
    expect(creditOperationLabel('serial-choice')).toBe('AI 자율 연재 · 다음 회차 선택지')
    expect(creditOperationLabel('serial-summary')).toBe('AI 자율 연재 · 회차 요약')
    expect(creditOperationLabel('serial-sim')).toBe('AI 자율 연재 · 시뮬레이션 미리보기')
    expect(creditOperationLabel('operator-revoke')).toBe('운영자 회수')
    expect(creditOperationLabel('custom-op')).toBe('custom-op')
    expect(creditOperationLabel(null)).toBe('')
    expect(creditOperationLabel(undefined)).toBe('')
  })

  it('행 제목은 사용처·지급 종류를 말하고 사용 행만 어느 지급분에서 차감했는지 보조 줄로 붙인다', () => {
    const at = '2026-11-30T01:00:00Z'
    const use = { type: 'spend' as const, kind: 'operator', amount: -8.5, occurredAt: at, operation: 'serial-run', sources: [{ kind: 'operator', amount: -5 }, { kind: 'event', amount: -3.5 }] }
    expect(creditHistoryDetail(use)).toBe('AI 자율 연재 · 회차 집필')
    expect(creditHistoryTitle(use)).toBe(`${creditHistoryLabel.spend} · ${creditHistoryDetail(use)}`)
    expect(creditHistoryDetail({ type: 'spend', kind: 'reward', amount: 5, occurredAt: at })).toBe('보상 크레딧')
    expect(creditHistoryDetail({ type: 'grant', kind: 'operator', amount: 10, occurredAt: at, operation: null })).toBe('운영자 지급')
    expect(creditHistoryDetail({ type: 'expire', kind: 'operator', amount: 1, occurredAt: at })).toBe('운영자 지급분')
    expect(creditHistoryDetail({ type: 'revoke', kind: 'reward', amount: 5, occurredAt: at })).toBe('운영자 회수')
    expect(creditHistorySourceLine(use)).toBe('운영자 지급분 5 · 이벤트분 3.5에서 차감')
    expect(creditHistoryTitle({ type: 'spend', kind: 'reward', amount: 5, occurredAt: at })).toBe('사용 · 보상 크레딧')
    expect(creditHistorySourceLine({ type: 'spend', kind: 'operator', amount: 5, occurredAt: at, sources: [{ kind: 'operator', amount: 5 }] })).toBe('운영자 지급분에서 차감')
    expect(creditHistoryTitle({ type: 'grant', kind: 'operator', amount: 10, occurredAt: at, operation: null })).toBe('지급 · 운영자 지급')
    expect(creditHistoryTitle({ type: 'grant', kind: 'signup-trial', amount: 30, occurredAt: at })).toBe('지급 · 가입 체험')
    expect(creditHistoryTitle({ type: 'grant', kind: 'reward', amount: 10, occurredAt: at })).toBe('지급 · 보상')
    expect(creditHistoryTitle({ type: 'expire', kind: 'operator', amount: 1, occurredAt: at })).toBe('소멸 · 운영자 지급분')
    expect(creditHistoryTitle({ type: 'expire', kind: 'event', amount: 7, occurredAt: at })).toBe('소멸 · 이벤트분')
    expect(creditHistoryTitle({ type: 'revoke', kind: 'reward', amount: 5, occurredAt: at })).toBe('회수 · 운영자 회수')
    expect(creditHistoryTitle({ type: 'revoke', kind: 'reward', amount: 5, occurredAt: at, operation: 'operator-revoke' })).toBe('회수 · 운영자 회수')
    expect(creditHistoryTitle({ type: 'spend', kind: 'operator', amount: 1, occurredAt: at, operation: 'custom-op' })).toBe('사용 · custom-op')
    expect(creditHistoryTitle({ type: 'grant', kind: 'new-kind', amount: 1, occurredAt: at })).toBe('지급 · new-kind')
    expect(creditHistorySourceLine({ type: 'grant', kind: 'operator', amount: 10, occurredAt: at })).toBeNull()
    expect(creditHistorySourceLine({ type: 'expire', kind: 'operator', amount: 1, occurredAt: at })).toBeNull()
    expect(creditHistorySourceLine({ type: 'revoke', kind: 'reward', amount: 5, occurredAt: at })).toBeNull()
  })
})
