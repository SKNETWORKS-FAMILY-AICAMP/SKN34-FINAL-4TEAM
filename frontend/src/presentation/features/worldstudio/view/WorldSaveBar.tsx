import { useId } from 'react'

import { writingIssueLabel } from '../../../../domain/entities/worldStudioWriting'
import type { useWorldStudioViewModel } from '../viewmodel/useWorldStudioViewModel'

type VM = ReturnType<typeof useWorldStudioViewModel>

/**
 * 관리 모드의 상시 저장 영역(설정집 화면의 왼쪽 사이드바 아래쪽, 편집 화면의 상단 바). 바뀐 것이 있으면 '저장하지 않은 변경 있음'과 세계관 저장 버튼, 없으면 '저장됨'뿐이다(잠긴 버튼이 같은 말을 되풀이하지 않는다). 한 번도 저장한 적 없는 세계관은 첫 저장 버튼이 있다.
 * 저장 전에 확인할 문제가 있으면 첫 사유와 건수를 버튼 옆에 보이고 저장을 막는다. 사유에는 어느 설정의 문제인지 이름이 붙고(`writingIssueLabel`), 누르면 그 설정의 편집 화면으로 간다:
 * 하나를 고치면 다음 사유가 첫 사유가 되므로 눌러서 차례로 고칠 수 있다(관계의 N화부터가 빠진 사유는 그 관계의 편집 패널로 간다). 지난 회차를 연 채 관계를 삭제했다면 삭제한 관계가 어느 회차에서 끝나는지 저장 버튼 곁에 알린다(`vm.episodeSaveNote`). 저장 로직·검증·충돌 처리는 작성 모드와 같은 `vm.save`다. 화면을 옮겨도 입력은 그대로다.
 */
export function WorldSaveBar({ vm, lockNote }: { vm: VM; lockNote?: string }) {
  const reason = useId()
  const lockReason = useId()
  const first = vm.writingIssues[0]
  const lock = vm.writeLock
  const text = vm.saveState === 'saving' ? '저장 중…'
    : vm.saveState === 'failed' ? '저장 실패 · 입력은 유지돼요'
    : vm.dirty ? '저장하지 않은 변경 있음'
    : vm.saved?.version === 0 ? '아직 저장하지 않았어요'
    : '저장됨'
  return (
    <div className="world-save-bar" role="group" aria-label="저장 상태">
      <span role="status" className={'world-save-state ' + (text === '저장됨' ? 'ok' : vm.saveState === 'failed' ? 'bad' : 'wait')}>{text}</span>
      {first && vm.editing && (
        <span id={reason} className="small world-save-issue">
          <button type="button" onClick={() => vm.openIssue(first)}>{writingIssueLabel(vm.editing, first)}</button>
          {vm.writingIssues.length > 1 && ` 외 ${vm.writingIssues.length - 1}건`}
        </span>
      )}
      {vm.episodeSaveNote && <span className="small muted">{vm.episodeSaveNote}</span>}
      {(vm.dirty || vm.canSave || first || lock) && <button type="button" className="btn pri sm" disabled={!vm.canSave} aria-describedby={lock ? (lockNote ?? lockReason) : first ? reason : undefined} onClick={vm.save}>세계관 저장</button>}
      {lock && !lockNote && <span id={lockReason} className="small muted">{lock}</span>}
    </div>
  )
}
