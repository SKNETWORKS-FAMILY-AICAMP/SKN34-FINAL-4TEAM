import { Fragment, useEffect, useRef } from 'react'
import { Link } from 'react-router'

import { promptViewHref, type PipelineFlowKey } from '../../../../domain/entities/admin'
import {
  RUN_STATUS, WRITING_ROLES, metricLabel, roleMetrics, runDay, observedText, officialText, passText, percent, roleLabel, runLabel,
  type WritingMetric, type WritingPromptUsed, type WritingRepetition, type WritingRole, type WritingRun, type WritingScenario,
} from '../../../../domain/entities/writingEvaluation'
import { LLM_FORBIDDEN } from '../../../../domain/entities/llmOps'
import { useWritingEvaluationViewModel, type WritingVM } from '../viewmodel/useWritingEvaluationViewModel'
import type { LlmVM, VM } from './LlmOps'
import { LiveState, Table } from './OperationsPanels'

const SEARCH = new Set<WritingRole>(['qa', 'review', 'world', 'research'])

/** 0~100% 막대(기존 에이전트 지표 막대). 값이 없으면 막대 없이 '—'다. */
function Meter({ value, label }: { value: number | null; label: string }) {
  return (
    <span className="weval-meter">
      <b>{percent(value)}</b>
      {value !== null && <span className="agent-bar" role="img" aria-label={`${label} ${percent(value)}`}><i style={{ width: `${value * 100}%` }} /></span>}
    </span>
  )
}

/** 버튼 자리: 그 대상의 대기·실행 중 실행이 있으면 실제 상태, 없으면 실행 버튼. */
function RunButton({ vm, w, role, label }: { vm: VM; w: WritingVM; role: WritingRole | null; label: string }) {
  const going = w.active(role), last = w.last(role), key = `writing:${role ?? 'pipeline'}`
  if (going) return <span className={`weval-state ${going.status}`} role="status">{RUN_STATUS[going.status]} · {runDay(going.startedAt)}</span>
  return (
    <span className="weval-run">
      <button type="button" className="btn sm" disabled={!!vm.actions[key]?.pending} onClick={() => void w.start(role)}>{label}</button>
      {last && <span className={`weval-state ${last.status}`} title={last.error ?? undefined}>직전 {RUN_STATUS[last.status]} · {runDay(last.finishedAt ?? last.startedAt)}</span>}
    </span>
  )
}

function prompts(used?: WritingPromptUsed) {
  if (!used) return '기록 없음'
  if (used.source === 'code') return `코드 지시문 · 앱 ${used.commit?.slice(0, 8) ?? '커밋 모름'}`
  return Object.entries(used.versions).map(([name, version]) => `${name} ${version === null ? '버전 모름' : `v${version}`}`).join(' · ')
}

function MetricRow({ m }: { m: WritingMetric }) {
  const notes = [m.productFailures && `제품 실패 ${m.productFailures}`, m.unscored && `미채점 ${m.unscored}`, m.notApplicable && `비적용 ${m.notApplicable}`].filter(Boolean)
  return (
    <li>
      <span className={`weval-mode ${m.mode}`} aria-label={m.mode === 'G' ? '생성(G)' : '검색(S)'}>{m.mode}</span>
      <span className="weval-metric">{metricLabel(m.metric)}</span>
      <Meter value={m.mean} label={metricLabel(m.metric)} />
      <span className="small muted">{m.scored} / {m.planned}{notes.length ? ` · ${notes.join(' · ')}` : ''}</span>
    </li>
  )
}

/** 에이전트별 평가 보기 위: 집필 AI 8역할의 v3 평가(#1030). 행 하나 = 역할 하나, 펼치면 그 역할의 G·S 지표·분모·상태·사용 프롬프트. */
export function WritingRoles({ vm }: { vm: VM }) {
  const w = useWritingEvaluationViewModel(vm.live.mutate)
  const focus = useRef<HTMLTableSectionElement>(null)
  useEffect(() => {   // 파이프라인 패널의 '지표 보기'로 왔으면 그 역할 행에 초점을 둔다
    if (w.openRole && w.details.data) [...(focus.current?.querySelectorAll<HTMLButtonElement>('[data-role]') ?? [])].find((el) => el.dataset.role === w.openRole)?.focus()
  }, [w.openRole, w.details.data])
  return (
    <section className="panel admin-operations weval" aria-label="집필 AI 역할별 평가">
      <div className="weval-head">
        <h2>집필 AI 역할별 평가</h2>
        <label className="field">
          평가 결과
          <select className="inp" value={w.chosen ?? ''} onChange={(e) => w.choose(e.target.value)}>
            <option value="">역할마다 최근 완료</option>
            {w.choices.filter((r) => r.modes.some((m) => m !== 'P')).map((r) => <option key={r.id} value={r.id}>{runLabel(r)}</option>)}
          </select>
        </label>
      </div>
      <LiveState vm={vm} label="집필 AI 평가 목록" state={w.runs} forbidden={LLM_FORBIDDEN} />
      {w.runs.data && (
        <Table label="집필 AI 역할별 평가 표">
          <thead><tr><th scope="col">역할</th><th scope="col">생성 품질 · G-Eval</th><th scope="col">채점 / 대상</th><th scope="col">결과 실행</th><th scope="col">실행</th></tr></thead>
          <tbody ref={focus}>
            {WRITING_ROLES.map(({ role, label }) => {
              const run = w.roleRun(role), detail = w.detail(run), metrics = detail?.summary?.roles.find((r) => r.role === role)?.metrics ?? []
              const geval = metrics.find((m) => m.mode === 'G' && m.metric === 'geval'), open = w.openRole === role, id = `weval-role-${role}`
              return (
                <Fragment key={role}>
                  <tr className={open ? 'weval-open' : undefined}>
                    <th scope="row">
                      <button type="button" className="weval-toggle" data-role={role} aria-expanded={open} aria-controls={id} onClick={() => w.toggleRole(role)}>{label}</button>
                    </th>
                    <td>{!run ? <span className="muted">결과 없음</span> : !detail ? '불러오는 중' : <Meter value={geval?.mean ?? null} label={`${label} G-Eval`} />}</td>
                    <td className="num">{geval ? `${geval.scored} / ${geval.planned}` : '—'}</td>
                    <td className="small">{run ? runLabel(run) : '—'}</td>
                    <td><RunButton vm={vm} w={w} role={role} label={SEARCH.has(role) ? 'G·S 실행' : 'G 실행'} /></td>
                  </tr>
                  {open && (
                    <tr id={id}>
                      <td colSpan={5} className="weval-detail">
                        {!run ? <p className="admin-empty">이 역할은 완료된 평가가 없어요. 실행하면 여기에 지표가 보여요.</p> : (
                          <>
                            <ul className="weval-metrics" aria-label={`${label} 지표`}>{roleMetrics(role, metrics).map((m) => <MetricRow key={`${m.mode}:${m.metric}`} m={m} />)}</ul>
                            <p className="small muted">사용한 프롬프트: {prompts(run.prompts[role])} · 채점 모델 {run.judge ?? '모름'}</p>
                          </>
                        )}
                      </td>
                    </tr>
                  )}
                </Fragment>
              )
            })}
          </tbody>
        </Table>
      )}
      <LiveState vm={vm} label="집필 AI 평가 결과" state={w.details} forbidden={LLM_FORBIDDEN} />
      <p className="admin-note">
        G는 역할 하나의 답을 역할별 기준으로 채점(G-Eval·근거 충실도·기대 경로)하고 S는 모델 답 없이 검색·관계 결과를 채점해요. 분모의 미채점은 채점 장애, 제품 실패는 0점으로 셌어요.
        여러 프롬프트가 섞인 역할 점수라 프롬프트 승격 게이트에는 쓰지 않아요. 실행은 기존 작가 계정에 격리 작품을 만들고(지우지 않아요) 실제 모델을 불러 비용이 들어요.
      </p>
    </section>
  )
}

function repState(rep?: WritingRepetition) {
  if (!rep) return ['미실행', 'none'] as const
  return rep.passed === true ? ['통과', 'pass'] as const : rep.passed === false ? ['실패', 'fail'] as const : ['미채점', 'none'] as const
}

/** 전체(AI 파이프라인) 보기의 노드 기록 아래: 전체 파이프라인 평가 패널(#1030). 평가 실행일은 운영 기간 필터와 무관하다. */
export function WritingPipelinePanel({ vm, l, workflow }: { vm: VM; l: LlmVM; workflow: PipelineFlowKey }) {
  const w = useWritingEvaluationViewModel(vm.live.mutate)
  const run = w.pipelineRun, p = w.detail(run)?.summary?.pipeline, { panel } = w
  const table = useRef<HTMLTableSectionElement>(null)
  useEffect(() => {   // 뒤로 가기로 돌아오면 고른 반복에 초점을 되돌린다
    if (panel.open && panel.caseId !== null && p) [...(table.current?.querySelectorAll<HTMLButtonElement>('[data-rep]') ?? [])].find((el) => el.dataset.rep === `${panel.caseId}:${panel.rep}`)?.focus()
  }, [panel.open, panel.caseId, panel.rep, p])
  const scenarios = (p?.scenarios ?? []).filter((s) => !panel.failedOnly || s.reps.some((r) => r.passed !== true))
  const reps = Math.max(0, ...(p?.scenarios ?? []).map((s) => s.reps.length))
  return (
    <section className="panel admin-operations weval weval-pipeline" aria-label="전체 파이프라인 평가">
      <div className="weval-head">
        <h3>전체 파이프라인 평가</h3>
        <label className="field">
          평가 실행
          <select className="inp" value={run?.id ?? ''} onChange={(e) => w.choose(e.target.value)}>
            {w.choices.filter((r) => r.modes.includes('P')).map((r) => <option key={r.id} value={r.id}>{runLabel(r)}</option>)}
          </select>
        </label>
        <RunButton vm={vm} w={w} role={null} label="P 실행" />
      </div>
      <LiveState vm={vm} label="전체 파이프라인 평가" state={w.runs} forbidden={LLM_FORBIDDEN} />
      {w.runs.data && !run && <p className="admin-empty">완료된 전체 파이프라인 평가가 없어요. P 실행으로 첫 평가를 돌려 보세요.</p>}
      {run && !p && <LiveState vm={vm} label="평가 결과" state={w.details} forbidden={LLM_FORBIDDEN} />}
      {run && p && (
        <>
          <dl className="weval-summary">
            <div><dt>평가</dt><dd>{runLabel(run)}</dd></div>
            <div><dt>공식 점수</dt><dd><b className="weval-score">{officialText(p)}</b>{p.official !== null && ' / 100'}{p.held && <span className="small muted"> · 필수 점수 {p.missing.length}개 미채점</span>}</dd></div>
            <div><dt>시나리오 통과</dt><dd><b>{passText(p)}</b></dd></div>
            <div><dt>비용</dt><dd>{run.costUsd === null ? '추정 없음' : `US$ ${run.costUsd.toFixed(2)}${run.costEstimated ? ' (추정)' : ''}`}</dd></div>
          </dl>
          <button type="button" className="btn sm" aria-expanded={panel.open} aria-controls="weval-scenarios" onClick={w.togglePanel}>
            {panel.open ? '시나리오 결과 접기' : `시나리오 결과 펼치기 · ${p.scenarios.length}개 × ${reps}회`}
          </button>
          {panel.open && (
            <div id="weval-scenarios">
              <label className="weval-filter"><input type="checkbox" checked={panel.failedOnly} onChange={(e) => w.setFailedOnly(e.target.checked)} /> 실패·미채점 포함 시나리오만</label>
              <Table label="시나리오별 반복 결과">
                <thead><tr><th scope="col">시나리오</th>{Array.from({ length: reps }, (_, i) => <th key={i} scope="col">{i + 1}회</th>)}</tr></thead>
                <tbody ref={table}>
                  {scenarios.map((s) => <ScenarioRows key={s.case} s={s} reps={reps} w={w} l={l} run={run} workflow={workflow} />)}
                </tbody>
              </Table>
              {!scenarios.length && <p className="admin-empty">실패·미채점이 있는 시나리오가 없어요.</p>}
            </div>
          )}
        </>
      )}
      <p className="admin-note">공식 점수는 실행마다 적용 지표 평균 → 역할별 평균 → 8역할 같은 비중 평균 × 100이고, 필수 점수가 하나라도 없으면 0점이 아니라 산출 보류예요. 관측은 서버가 기록한 것만 보이고 원인을 추정하지 않아요.</p>
    </section>
  )
}

function ScenarioRows({ s, reps, w, l, run, workflow }: { s: WritingScenario; reps: number; w: WritingVM; l: LlmVM; run: WritingRun; workflow: PipelineFlowKey }) {
  const { panel } = w, picked = panel.caseId === s.case ? s.reps.find((r) => r.rep === panel.rep) : undefined, id = `weval-rep-${s.case}`, trace = picked?.traceId
  return (
    <>
      <tr>
        <th scope="row">{s.label}</th>
        {Array.from({ length: reps }, (_, i) => {
          const rep = s.reps.find((r) => r.rep === i), [text, tone] = repState(rep)
          return (
            <td key={i}>
              {rep ? (
                <button type="button" className={`weval-rep ${tone}`} data-rep={`${s.case}:${i}`} aria-expanded={picked?.rep === i} aria-controls={id}
                  aria-label={`${s.label} ${i + 1}회 ${text}`} onClick={() => w.selectRep(s.case, i)}>{text}</button>
              ) : <span className="muted">{text}</span>}
            </td>
          )
        })}
      </tr>
      {picked && (
        <tr id={id}>
          <td colSpan={reps + 1} className="weval-detail">
            <dl className="weval-rep-detail">
              <div><dt>{picked.rep + 1}회 결과</dt><dd>{repState(picked)[0]}</dd></div>
              <div><dt>기대 결과</dt><dd>{s.expected}</dd></div>
              <div><dt>관측</dt><dd>{observedText(picked.observed) || (picked.passed ? '통과 계약을 모두 충족했어요.' : '기록된 관측이 없어요.')}</dd></div>
              <div><dt>관련 역할</dt><dd>{picked.roles.map(roleLabel).join(' · ') || '—'}</dd></div>
            </dl>
            <p className="weval-links">
              {picked.roles.map((role) => (
                <Link key={role} to={`${promptViewHref('evals', workflow)}&wrun=${encodeURIComponent(run.id)}&wrole=${role}`}>{roleLabel(role)} 지표 보기</Link>
              ))}
              {trace && <button type="button" className="btn sm" onClick={() => l.openTrace(trace)}>실제 기록 열기</button>}
            </p>
          </td>
        </tr>
      )}
    </>
  )
}
