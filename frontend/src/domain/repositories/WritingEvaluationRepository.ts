import type { WritingRole, WritingRun, WritingRunDetail } from '../entities/writingEvaluation'

/** 집필 AI v3 평가 API(#1029, 운영 서비스가 AI 응답을 중계, llm 권한). */
export interface WritingEvaluationRepository {
  runs(): Promise<WritingRun[]>
  run(id: string): Promise<WritingRunDetail>
  /** role이 없으면 전체 파이프라인(P), 있으면 그 역할의 G(NovelBrain을 쓰는 역할은 G·N). 같은 대상이 대기·실행 중이면 409입니다. */
  start(role: WritingRole | null): Promise<void>
}
