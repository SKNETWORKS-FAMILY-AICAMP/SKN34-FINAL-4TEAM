import { OperationsError, orNullIfForbidden } from '../entities/operations'
import { WRITING_ROLES, type WritingRole } from '../entities/writingEvaluation'
import type { WritingEvaluationRepository } from '../repositories/WritingEvaluationRepository'

/** 집필 AI v3 평가 조회·실행(#1030). 조회는 권한이 없으면 null이라 화면이 필요한 권한을 안내합니다. */
export class WritingEvaluationUseCase {
  private readonly repository: WritingEvaluationRepository
  constructor(repository: WritingEvaluationRepository) { this.repository = repository }

  runs() { return orNullIfForbidden(this.repository.runs()) }
  run(id: string) { return orNullIfForbidden(this.repository.run(id)) }

  async start(role: WritingRole | null) {
    if (role !== null && !WRITING_ROLES.some((r) => r.role === role)) throw new OperationsError('평가할 역할을 골라 주세요.')
    return this.repository.start(role)
  }
}
