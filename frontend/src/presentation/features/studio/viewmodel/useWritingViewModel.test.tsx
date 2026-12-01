// @vitest-environment jsdom
import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { useWritingViewModel } from './useWritingViewModel'
import { SessionExpired } from '../../../../domain/repositories/ProfileRepository'

afterEach(()=>{cleanup();vi.useRealTimers()})
it.each(['deleteDraft','deleteEpisode'] as const)('%s는 계획 이탈을 거절하면 삭제하지 않는다',async action=>{
  const api=deletionApi([row(1)])
  const confirmPlanLeave=vi.fn(()=>false)
  const {result}=renderHook(()=>useWritingViewModel('w',api,undefined,undefined,confirmPlanLeave))
  await act(async()=>{})
  await act(async()=>{expect(await result.current[action]()).toBe(false)})
  expect(confirmPlanLeave).toHaveBeenCalledOnce()
  expect(api[action]).not.toHaveBeenCalled()
  expect(result.current.active?.number).toBe(1)
})

it('저장 실패 후 새 회차를 만들면 이전 회차의 저장 오류를 지운다',async()=>{
  const api=deletionApi([row(1)])
  api.writeEpisode.mockRejectedValue(new Error('저장 실패'))
  api.createEpisode.mockResolvedValue(row(2))
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(true)
  try {
    const {result}=renderHook(()=>useWritingViewModel('w',api))
    await act(async()=>{})
    act(()=>result.current.edit({body:'미저장 입력'}))
    await act(async()=>{await result.current.save()})
    expect(result.current.saveError).toBe('저장 실패')
    await act(async()=>{await result.current.create('2화')})
    expect(result.current.active?.number).toBe(2)
    expect(result.current.saveError).toBe('')
  } finally {confirm.mockRestore()}
})

it('inserts an uploaded immutable image reference at the cursor and keeps it through a saved version',async()=>{
 const id='b142427a-cd9d-4fdc-a40d-c9e553d87d30';const imageId='e25ffb25-8128-48c0-8d66-e1d56831cd56'
 const episode={number:1,draft:{title:'1화',body:'앞뒤',revision:0},versions:[],publishedVersionId:null,inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[]}
 const body=`앞\n\n[[image:${imageId}]]\n\n뒤`
 const api={setPublicationVisibility:vi.fn(),history:vi.fn(),writingList:vi.fn().mockResolvedValue([episode]),createEpisode:vi.fn(),writeEpisode:vi.fn().mockResolvedValue({...episode,draft:{...episode.draft,body,revision:1}}),restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}
 const media={upload:vi.fn().mockResolvedValue({id:imageId})}
 const {result}=renderHook(()=>useWritingViewModel(id,api,media))
 await act(async()=>{})
 await act(async()=>{await result.current.addImage(new File(['png'],'본문.png'),1,1)})
 expect(result.current.draft.body).toBe(body)
 await act(async()=>{await result.current.save()})
 expect(api.writeEpisode).toHaveBeenLastCalledWith(id,1,{...episode.draft,body},true,expect.any(AbortSignal))
 media.upload.mockRejectedValue(new Error('저장소 실패'))
 await act(async()=>{await result.current.addImage(new File(['png'],'실패.png'),0,0)})
 expect(result.current.draft.body).toBe(body);expect(result.current.error).toBe('저장소 실패')
})

it('accepts server-normalized titles without an endless autosave loop',async()=>{
  vi.useFakeTimers()
  const episode={number:1,draft:{title:'제목',body:'기존',revision:0},versions:[],publishedVersionId:null,inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[]}
  const api={setPublicationVisibility:vi.fn(),history:vi.fn(),writingList:vi.fn().mockResolvedValue([episode]),createEpisode:vi.fn(),writeEpisode:vi.fn().mockResolvedValue({...episode,draft:{...episode.draft,revision:1}}),restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({title:' 제목 '}))
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  expect(result.current.draft.title).toBe('제목')
  expect(result.current.dirty).toBe(false)
  await act(async()=>{await vi.advanceTimersByTimeAsync(5000)})
  expect(api.writeEpisode).toHaveBeenCalledTimes(1)
})
it('autosaves only the draft after two seconds and retains edits on conflict',async()=>{
  vi.useFakeTimers()
  const episode={number:1,draft:{title:'1화',body:'기존',revision:0},versions:[],publishedVersionId:null,inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[]}
  const api={setPublicationVisibility:vi.fn(),history:vi.fn(),writingList:vi.fn().mockResolvedValue([episode]),createEpisode:vi.fn(),writeEpisode:vi.fn().mockRejectedValue(new Error('동시 수정 충돌')),restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({body:'내 수정'}))
  await act(async()=>{await vi.advanceTimersByTimeAsync(1999)})
  expect(api.writeEpisode).not.toHaveBeenCalled()
  await act(async()=>{await vi.advanceTimersByTimeAsync(1)})
  expect(api.writeEpisode).toHaveBeenCalledWith('w',1,{title:'1화',body:'내 수정',revision:0},false,expect.any(AbortSignal))
  expect(result.current.draft.body).toBe('내 수정')
  expect(result.current.error).toBe('동시 수정 충돌')
  await act(async()=>{await vi.advanceTimersByTimeAsync(5000)})
  expect(api.writeEpisode).toHaveBeenCalledTimes(1)
})

it('late autosave response preserves newer typing and manual save creates a version',async()=>{
  vi.useFakeTimers()
  const episode={number:1,draft:{title:'1화',body:'기존',revision:0},versions:[],publishedVersionId:null,inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[]}
  let resolveSave: (value:typeof episode)=>void=()=>{}
  const api={setPublicationVisibility:vi.fn(),history:vi.fn(),writingList:vi.fn().mockResolvedValue([episode]),createEpisode:vi.fn(),writeEpisode:vi.fn().mockImplementationOnce(()=>new Promise(resolve=>{resolveSave=resolve})).mockResolvedValue({...episode,draft:{title:'1화',body:'최신 입력',revision:2}}),restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({body:'첫 입력'}))
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  expect(result.current.editingLocked).toBe(false)
  // 자동 저장은 서버에 가 있어도(writeEpisode 호출됨) 화면을 진행 중으로 잠그지 않는다.
  expect(api.writeEpisode).toHaveBeenCalledTimes(1)
  expect(result.current.busy).toBe(false)
  act(()=>result.current.edit({body:'최신 입력'}))
  await act(async()=>resolveSave({...episode,draft:{title:'1화',body:'첫 입력',revision:1}}))
  expect(result.current.draft.body).toBe('최신 입력')
  await act(async()=>{await result.current.save()})
  expect(api.writeEpisode).toHaveBeenLastCalledWith('w',1,{title:'1화',body:'최신 입력',revision:1},true,expect.any(AbortSignal))
})

it('returns false when episode navigation is cancelled and keeps the dirty draft',async()=>{
  const first={number:1,draft:{title:'1화',body:'기존',revision:0},versions:[],publishedVersionId:null,inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[]}
  const second={...first,number:2,draft:{...first.draft,title:'2화'}}
  const api={setPublicationVisibility:vi.fn(),history:vi.fn(),writingList:vi.fn().mockResolvedValue([first,second]),createEpisode:vi.fn(),writeEpisode:vi.fn(),restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({body:'미저장'}))
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(false)
  try {
    await act(async()=>{expect(await result.current.select(second)).toBe(false)})
    expect(result.current.active?.number).toBe(1)
    expect(result.current.draft.body).toBe('미저장')
    confirm.mockReturnValue(true)
    await act(async()=>{expect(await result.current.select(second)).toBe(true)})
    expect(result.current.active?.number).toBe(2)
  } finally {confirm.mockRestore()}
})


it.each([
  ['deleteDraft','작업 초안을 삭제했어요.'],
  ['deleteEpisode','회차를 삭제했어요.'],
] as const)('%s warns about unsaved input and clears it even when refreshing fails',async(action,notice)=>{
  const episode={number:1,draft:{title:'1화',body:'기존',revision:4},versions:[],publishedVersionId:null,inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[]}
  const api={setPublicationVisibility:vi.fn(),history:vi.fn(),writingList:vi.fn().mockResolvedValueOnce([episode]).mockRejectedValueOnce(new Error('목록 조회 실패')),createEpisode:vi.fn(),writeEpisode:vi.fn(),restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn().mockResolvedValue(undefined),deleteEpisode:vi.fn().mockResolvedValue(undefined)}
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({body:'버릴 입력'}))
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(true)
  try {
    await act(async()=>{await result.current[action]()})
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining('저장하지 않은 입력은 사라져요.'))
    expect(api[action]).toHaveBeenCalledWith('w',1,4,expect.any(AbortSignal))
    expect(result.current.active).toBeNull()
    expect(result.current.draft.body).toBe('')
    expect(result.current.notice).toContain(notice)
    expect(result.current.error).toBe('목록 조회 실패')
    expect(api.writeEpisode).not.toHaveBeenCalled()
  } finally {confirm.mockRestore()}
})

const row=(number:number,patch:Record<string,unknown>={})=>({number,draft:{title:`${number}화`,body:'기존',revision:4},versions:[],publishedVersionId:null,inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[],...patch})
const deletionApi=(rows:ReturnType<typeof row>[])=>({setPublicationVisibility:vi.fn(),history:vi.fn(),writingList:vi.fn().mockResolvedValue(rows),createEpisode:vi.fn(),writeEpisode:vi.fn(),restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn().mockResolvedValue(undefined),deleteEpisode:vi.fn().mockResolvedValue(undefined)})

it('없는 회차 주소는 다른 원고를 열지 않고 목록에서 선택하게 한다',async()=>{
  const api=deletionApi([row(1),row(2)])
  const {result}=renderHook(()=>useWritingViewModel('w',api,undefined,9))
  await act(async()=>{})
  expect(result.current.active).toBeNull()
  expect(result.current.error).toContain('요청한 회차가 없어요')
  act(()=>{result.current.select(result.current.episodes[1])})
  expect(result.current.active?.number).toBe(2)
  expect(result.current.error).toBe('')
})

// 정상으로 읽은 빈 목록은 오류가 아니다. 오류를 내면 화면이 레일·'새 회차' 버튼까지 숨겨 첫 회차를 만들 길이 막힌다.
it('회차가 하나도 없는 작품을 ?ep=n으로 열어도 오류 없이 첫 회차를 만들 수 있게 둔다',async()=>{
  const api=deletionApi([])
  const {result}=renderHook(()=>useWritingViewModel('w',api,undefined,3))
  await act(async()=>{})
  expect(result.current.ready).toBe(true)
  expect(result.current.error).toBe('')
  expect(result.current.active).toBeNull()
  expect(result.current.episodes).toEqual([])
})

it('자동 저장 진행과 네트워크 실패를 표시하고 새 시트에서 옛 완료 안내를 비운다',async()=>{
  vi.useFakeTimers()
  const episode=row(1)
  const api=deletionApi([episode])
  let fail:(e:Error)=>void=()=>{}
  api.writeEpisode.mockImplementationOnce(()=>new Promise((_resolve,reject)=>{fail=reject})).mockResolvedValue({...episode,updatedAt:'2026-11-16T06:00:00Z'})
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({body:'입력'}))
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  expect(result.current.saving).toBe(true)
  await act(async()=>{fail(new TypeError('Failed to fetch'))})
  expect(result.current.saving).toBe(false)
  expect(result.current.saveError).toContain('서버에 연결하지 못했어요')
  expect(result.current.draft.body).toBe('입력')
  await act(async()=>{await result.current.save()})
  expect(result.current.saveError).toBe('')
  expect(result.current.notice).not.toBe('')
  act(()=>result.current.clearNotice())
  expect(result.current.notice).toBe('')
})

it.each(['edit','retry'] as const)('자동 저장 실패 후 %s로 초안만 다시 저장한다',async action=>{
  vi.useFakeTimers()
  const episode=row(1)
  const api=deletionApi([episode])
  api.writeEpisode.mockRejectedValueOnce(new Error('오프라인')).mockImplementation(async(_id,_number,draft)=>({...episode,draft:{...draft,revision:5}}))
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({body:'잃으면 안 되는 입력'}))
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  expect(result.current.error).toBe('오프라인')
  expect(result.current.draft.body).toBe('잃으면 안 되는 입력')
  await act(async()=>{await vi.advanceTimersByTimeAsync(10000)})
  expect(api.writeEpisode).toHaveBeenCalledTimes(1)
  await act(async()=>{if(action==='edit')result.current.edit({body:'계속 쓴 입력'});else result.current.retrySave()})
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  expect(api.writeEpisode).toHaveBeenCalledTimes(2)
  expect(api.writeEpisode.mock.calls.every(call=>call[3]===false)).toBe(true)
  expect(result.current.dirty).toBe(false)
  expect(result.current.error).toBe('')
})

it('자동 저장을 기다리며 입력한 글은 이전 요청 실패 후에도 저장된다',async()=>{
  vi.useFakeTimers()
  const episode=row(1)
  const api=deletionApi([episode])
  let reject:(e:Error)=>void=()=>{}
  api.writeEpisode.mockImplementationOnce(()=>new Promise((_resolve,rejectSave)=>{reject=rejectSave})).mockImplementation(async(_id,_number,draft)=>({...episode,draft:{...draft,revision:5}}))
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({body:'전송한 입력'}))
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  act(()=>result.current.edit({body:'요청 중 추가 입력'}))
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000);reject(new Error('연결 끊김'))})
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  expect(api.writeEpisode).toHaveBeenCalledTimes(2)
  expect(result.current.draft.body).toBe('요청 중 추가 입력')
  expect(result.current.dirty).toBe(false)
})

it.each([
  ['the last episode without versions has nothing to explain',[row(1)],''],
  ['a published episode',[row(1,{publishedVersionId:'v1'})],'발행본이 있는 회차는 삭제할 수 없어요.'],
  ['an episode with a saved version',[row(1,{versions:[{id:'v1'}]})],'저장한 버전이 있는 회차는 삭제할 수 없어요.'],
  ['a published episode with saved versions',[row(1,{publishedVersionId:'v1',versions:[{id:'v1'}]})],'발행본·저장한 버전이 있는 회차는 삭제할 수 없어요.'],
  ['an episode followed by another one',[row(1),row(2)],'마지막 회차(2화)만 삭제할 수 있어요.'],
  ['every unmet condition together',[row(1,{versions:[{id:'v1'}]}),row(3)],'저장한 버전이 있는 회차는 삭제할 수 없어요. 마지막 회차(3화)만 삭제할 수 있어요.'],
  ['an inherited episode',[row(1,{inherited:true,publishedVersionId:'v1'})],'원작 기준 회차는 삭제할 수 없어요.'],
])('deleteBlocker for %s uses only values the screen already has',async(_name,rows,expected)=>{
  const api=deletionApi(rows)
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  expect(result.current.deleteBlocker).toBe(expected)
})

it('deleteBlocker follows the selected episode and is empty before one is loaded',async()=>{
  const api=deletionApi([row(1),row(2)])
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  expect(result.current.deleteBlocker).toBe('')
  await act(async()=>{})
  expect(result.current.deleteBlocker).toBe('마지막 회차(2화)만 삭제할 수 있어요.')
  act(()=>{result.current.select(result.current.episodes[1])})
  expect(result.current.deleteBlocker).toBe('')
})

it('deleteBlockerOf explains any listed episode with the same rules, whichever episode is selected',async()=>{
  const api=deletionApi([row(1,{publishedVersionId:'v1'}),row(2),row(3,{inherited:true})])
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  const [first,second,third]=result.current.episodes
  expect(result.current.active?.number).toBe(1)
  expect(result.current.deleteBlockerOf(first)).toBe('발행본이 있는 회차는 삭제할 수 없어요. 마지막 회차(3화)만 삭제할 수 있어요.')
  expect(result.current.deleteBlockerOf(second)).toBe('마지막 회차(3화)만 삭제할 수 있어요.')
  expect(result.current.deleteBlockerOf(third)).toBe('원작 기준 회차는 삭제할 수 없어요.')
  expect(result.current.deleteBlockerOf(first)).toBe(result.current.deleteBlocker)
})

it('confirms an episode deletion as irreversible and says the number can be reused',async()=>{
  const api=deletionApi([row(1)])
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(false)
  try {
    await act(async()=>{expect(await result.current.deleteEpisode()).toBe(false)})
    const message=String(confirm.mock.calls[0][0])
    expect(message).toContain('삭제하면 되돌릴 수 없어요.')
    expect(message).toContain('같은 번호로 새 회차를 만들 수 있어요.')
    expect(message).toContain('저장하지 않은 입력은 사라져요.')
    expect(message).not.toContain('숨겨져요')
    expect(api.deleteEpisode).not.toHaveBeenCalled()
  } finally {confirm.mockRestore()}
})

it.each(['deleteDraft','deleteEpisode'] as const)('%s resolves true once the deletion is committed even if refreshing the list fails',async action=>{
  const api=deletionApi([row(1)])
  api.writingList.mockResolvedValueOnce([row(1)]).mockRejectedValueOnce(new Error('목록 조회 실패'))
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(true)
  try {
    await act(async()=>{expect(await result.current[action]()).toBe(true)})
    expect(result.current.error).toBe('목록 조회 실패')
    expect(result.current.active).toBeNull()
  } finally {confirm.mockRestore()}
})

it.each(['deleteDraft','deleteEpisode'] as const)('%s resolves false and keeps the episode when the server rejects it',async action=>{
  const api=deletionApi([row(1)])
  api[action].mockRejectedValue(new Error('삭제할 수 없어요.'))
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(true)
  try {
    await act(async()=>{expect(await result.current[action]()).toBe(false)})
    expect(result.current.error).toBe('삭제할 수 없어요.')
    expect(result.current.active?.number).toBe(1)
    expect(api.writingList).toHaveBeenCalledTimes(1)
  } finally {confirm.mockRestore()}
})

it('keeps an order lookup failure separate from draft saving',async()=>{
  const episode={number:1,draft:{title:'1화',body:'기존',revision:4},versions:[],publishedVersionId:null,inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[]}
  const api={setPublicationVisibility:vi.fn(),history:vi.fn(),writingList:vi.fn().mockResolvedValue([episode]),createEpisode:vi.fn(),writeEpisode:vi.fn().mockResolvedValue(episode),restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn().mockRejectedValue(new Error('후보 조회 실패')),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  await act(async()=>{await result.current.checkOrder()})
  expect(result.current.orderLookup).toEqual({status:'failed',message:'후보 조회 실패'})
  expect(result.current.error).toBe('')
  await act(async()=>{await result.current.save()})
  expect(api.writeEpisode).toHaveBeenCalledWith('w',1,episode.draft,true,expect.any(AbortSignal))
})

it('reports whether leaving the studio would lose work: clean may leave, dirty asks first, in-flight requests block',async()=>{
  const episode={number:1,draft:{title:'1화',body:'기존',revision:0},versions:[],publishedVersionId:null,inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[]}
  let release:()=>void=()=>{}
  const api={setPublicationVisibility:vi.fn(),history:vi.fn(),writingList:vi.fn().mockResolvedValue([episode]),createEpisode:vi.fn(),writeEpisode:vi.fn().mockImplementation(()=>new Promise(resolve=>{release=()=>resolve(episode)})),restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(false)
  try {
    const {result}=renderHook(()=>useWritingViewModel('w',api))
    await act(async()=>{})
    expect(result.current.mayLeave()).toBe(true)
    expect(confirm).not.toHaveBeenCalled()
    act(()=>result.current.edit({body:'저장 전'}))
    expect(result.current.mayLeave()).toBe(false)
    expect(confirm).toHaveBeenCalledWith('저장하지 않은 입력을 버리고 이동할까요?')
    confirm.mockClear().mockReturnValue(true)
    expect(result.current.mayLeave()).toBe(true)
    let saving:Promise<unknown>=Promise.resolve()
    act(()=>{saving=result.current.save()})
    confirm.mockClear()
    expect(result.current.mayLeave()).toBe(false)
    expect(confirm).not.toHaveBeenCalled()
    await act(async()=>{release();await saving})
  } finally {
    confirm.mockRestore()
  }
})

const checkpointRows=[{versionId:'v1',publishedAt:'2026-11-01T00:00:00Z',active:false},{versionId:'v2',publishedAt:'2026-11-02T00:00:00Z',active:true}]
const checkpointEpisode={number:1,draft:{title:'1화',body:'기존',revision:3},versions:[],publishedVersionId:'v2',inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:checkpointRows}
const idleApi={setPublicationVisibility:vi.fn(),history:vi.fn(),createEpisode:vi.fn(),writeEpisode:vi.fn(),restoreEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}

it('reverts to an earlier checkpoint by republishing that version and reports only the server result',async()=>{
  const reverted={...checkpointEpisode,draft:{...checkpointEpisode.draft,revision:4},publishedVersionId:'v1',checkpoints:checkpointRows.map(c=>({...c,active:c.versionId==='v1'}))}
  const api={...idleApi,writingList:vi.fn().mockResolvedValue([checkpointEpisode]),publishEpisode:vi.fn().mockResolvedValue(reverted)}
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  let done=false
  await act(async()=>{done=await result.current.revertCheckpoint('v1',true)})
  expect(done).toBe(true)
  expect(api.publishEpisode).toHaveBeenCalledWith('w',1,3,'v1',true,expect.any(AbortSignal))
  expect(result.current.active?.checkpoints.map(c=>[c.versionId,c.active])).toEqual([['v1',true],['v2',false]])
  expect(result.current.notice).toContain('되돌렸어요')
  expect(result.current.error).toBe('')
})

it('does not announce a revert the server rejected and keeps the current checkpoint active',async()=>{
  const api={...idleApi,writingList:vi.fn().mockResolvedValue([checkpointEpisode]),publishEpisode:vi.fn().mockRejectedValue(new Error('공개 권리와 저장된 원고를 확인해 주세요.'))}
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  let done=true
  await act(async()=>{done=await result.current.revertCheckpoint('v1',true)})
  expect(done).toBe(false)
  expect(result.current.error).toBe('공개 권리와 저장된 원고를 확인해 주세요.')
  expect(result.current.notice).toBe('')
  expect(result.current.active?.checkpoints.find(c=>c.active)?.versionId).toBe('v2')
})

it('공개 상태 실패는 기존 상태를 보존하고 재요청 성공만 반영한다',async()=>{
  const episode={number:1,draft:{title:'1화',body:'원고',revision:4},versions:[],publishedVersionId:'v1',publicationStatus:'published' as const,inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[]}
  const stopped={...episode,publishedVersionId:null,publicationStatus:'suspended' as const,draft:{...episode.draft,revision:5}}
  const api={setPublicationVisibility:vi.fn().mockRejectedValueOnce(new Error('공개 상태 충돌')).mockResolvedValue(stopped),history:vi.fn().mockResolvedValue({versions:[],proposals:[],publicationHistory:[]}),writingList:vi.fn().mockResolvedValue([episode]),createEpisode:vi.fn(),writeEpisode:vi.fn(),restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(true)
  try {
    const {result}=renderHook(()=>useWritingViewModel('w',api))
    await act(async()=>{})
    await act(async()=>{await result.current.loadPublicationHistory()})
    await act(async()=>{expect(await result.current.changeVisibility(false,false)).toBe(false)})
    expect(result.current.active?.publishedVersionId).toBe('v1')
    expect(result.current.error).toBe('공개 상태 충돌')
    expect(result.current.publicationHistory).toEqual([])
    await act(async()=>{expect(await result.current.changeVisibility(false,false)).toBe(true)})
    expect(result.current.active?.publicationStatus).toBe('suspended')
    expect(result.current.draft.revision).toBe(5)
    expect(result.current.publicationHistory).toBeNull()
    await act(async()=>{await result.current.loadPublicationHistory()})
    expect(result.current.publicationHistory).toEqual([])
  } finally {confirm.mockRestore()}
})


it('자동저장은 조회한 발행 이력을 유지하고 실제 발행 성공만 무효화한다',async()=>{
  vi.useFakeTimers()
  const episode={number:1,draft:{title:'1화',body:'기존 원고',revision:4},versions:[],publishedVersionId:'v1',inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[]}
  const events=[{episode:1,versionId:'v1',publishedAt:'2026-11-09T00:00:00Z',action:'publish' as const}]
  const saved={...episode,draft:{...episode.draft,body:'수정 원고',revision:5}}
  const api={setPublicationVisibility:vi.fn(),history:vi.fn().mockResolvedValue({versions:[],proposals:[],publicationHistory:events}),writingList:vi.fn().mockResolvedValue([episode]),createEpisode:vi.fn(),writeEpisode:vi.fn().mockResolvedValue(saved),restoreEpisode:vi.fn(),publishEpisode:vi.fn().mockResolvedValue({...saved,publishedVersionId:'v2'}),orderScope:vi.fn(),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({body:'수정 원고'}))
  await act(async()=>{await result.current.loadPublicationHistory()})
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  expect(api.writeEpisode).toHaveBeenCalledWith('w',1,{...episode.draft,body:'수정 원고'},false,expect.any(AbortSignal))
  expect(result.current.dirty).toBe(false)
  expect(result.current.publicationHistory).toEqual(events)
  expect(api.history).toHaveBeenCalledTimes(1)
  await act(async()=>{await result.current.publish('v2',true)})
  expect(result.current.publicationHistory).toBeNull()
})

it('발행 이력 조회 실패는 이력 오류로만 표시하고 자동저장을 멈추지 않는다',async()=>{
  vi.useFakeTimers()
  const episode={number:1,draft:{title:'1화',body:'기존',revision:4},versions:[],publishedVersionId:'v1',inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[]}
  const api={setPublicationVisibility:vi.fn(),history:vi.fn().mockRejectedValue(new Error('이력 조회 실패')),writingList:vi.fn().mockResolvedValue([episode]),createEpisode:vi.fn(),writeEpisode:vi.fn().mockResolvedValue({...episode,draft:{...episode.draft,body:'새 입력',revision:5}}),restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  await act(async()=>{await result.current.loadPublicationHistory()})
  expect(result.current.historyError).toBe('이력 조회 실패')
  expect(result.current.error).toBe('')
  act(()=>result.current.edit({body:'새 입력'}))
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  expect(api.writeEpisode).toHaveBeenCalledTimes(1)
})

it('공개 상태 변경 뒤 늦게 도착한 이전 발행 이력 응답은 무시한다',async()=>{
  const episode={number:1,draft:{title:'1화',body:'원고',revision:4},versions:[],publishedVersionId:'v1',publicationStatus:'published' as const,inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[]}
  const stopped={...episode,publishedVersionId:null,publicationStatus:'suspended' as const,draft:{...episode.draft,revision:5}}
  let resolveHistory:(value:{versions:never[];proposals:never[];publicationHistory:{episode:number;versionId:string;publishedAt:string;action:'publish'}[]})=>void=()=>{}
  const api={setPublicationVisibility:vi.fn().mockResolvedValue(stopped),history:vi.fn().mockImplementation(()=>new Promise(resolve=>{resolveHistory=resolve})),writingList:vi.fn().mockResolvedValue([episode]),createEpisode:vi.fn(),writeEpisode:vi.fn(),restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(true)
  try {
    const {result}=renderHook(()=>useWritingViewModel('w',api))
    await act(async()=>{})
    let loading:Promise<void>=Promise.resolve()
    act(()=>{loading=result.current.loadPublicationHistory()})
    await act(async()=>{expect(await result.current.changeVisibility(false,false)).toBe(true)})
    await act(async()=>{resolveHistory({versions:[],proposals:[],publicationHistory:[{episode:1,versionId:'v1',publishedAt:'2026-11-09T00:00:00Z',action:'publish'}]});await loading})
    expect(result.current.publicationHistory).toBeNull()
    expect(result.current.historyLoading).toBe(false)
  } finally {confirm.mockRestore()}
})

it('autosaves note-only edits and preserves notes typed while saving', async () => {
  vi.useFakeTimers()
  const episode={number:1,draft:{title:'제목',body:'본문',authorNote:'',revision:0},versions:[],publishedVersionId:null,inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[]}
  let resolveSave: (value:typeof episode)=>void=()=>{}
  const api={setPublicationVisibility:vi.fn(),history:vi.fn(),writingList:vi.fn().mockResolvedValue([episode]),createEpisode:vi.fn(),writeEpisode:vi.fn().mockImplementationOnce(()=>new Promise(resolve=>{resolveSave=resolve})),restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({authorNote:'첫 후기'}))
  expect(result.current.dirty).toBe(true)
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  expect(api.writeEpisode).toHaveBeenCalledWith('w',1,{...episode.draft,authorNote:'첫 후기'},false,expect.any(AbortSignal))
  act(()=>result.current.edit({authorNote:'추가 입력'}))
  await act(async()=>resolveSave({...episode,draft:{...episode.draft,authorNote:'첫 후기',revision:1}}))
  expect(result.current.draft.authorNote).toBe('추가 입력')
  expect(result.current.dirty).toBe(true)
})

it('opens the episode named by the entry number once and leaves a missing episode unselected', async () => {
  const first={number:1,draft:{title:'1화',body:'첫 원고',revision:0},versions:[],publishedVersionId:null,inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[]}
  const second={...first,number:2,draft:{title:'2화',body:'둘째 원고',revision:3}}
  const api={setPublicationVisibility:vi.fn(),history:vi.fn(),writingList:vi.fn().mockResolvedValue([first,second]),createEpisode:vi.fn(),writeEpisode:vi.fn(),restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}
  const named=renderHook(()=>useWritingViewModel('w',api,undefined,2))
  await act(async()=>{})
  expect(named.result.current.active?.number).toBe(2)
  expect(named.result.current.draft).toEqual(second.draft)
  expect(named.result.current.episodes.map(e=>e.number)).toEqual([1,2])
  // 다시 불러오면 열려 있던 회차를 유지하고, 옛 ?ep 번호로 되돌리지 않는다.
  await act(async()=>{await named.result.current.select(first)})
  await act(async()=>{await named.result.current.reload()})
  expect(named.result.current.active?.number).toBe(1)
  const missing=renderHook(()=>useWritingViewModel('w',api,undefined,9))
  await act(async()=>{})
  expect(missing.result.current.active).toBeNull()
  const plain=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  expect(plain.result.current.active?.number).toBe(1)
})

// ── 자동 저장은 조용히: 화면을 잠그거나 알림을 바꾸지 않고, 그사이 누른 요청은 버리지 않는다 ──
const quietEpisode={number:1,draft:{title:'1화',body:'기존',revision:0},versions:[],publishedVersionId:null,inherited:false,updatedAt:null,checkpointStatus:'content_only',checkpoints:[]}
/** 첫 저장(자동 저장)은 테스트가 풀어 줄 때까지 서버에 머문다. 그다음 저장은 보낸 초안을 revision 2로 돌려준다. */
function quietApi(episodes=[quietEpisode]) {
  let resolveSave:(value:typeof quietEpisode)=>void=()=>{}
  const api={setPublicationVisibility:vi.fn(),history:vi.fn(),writingList:vi.fn().mockResolvedValue(episodes),createEpisode:vi.fn(),
    writeEpisode:vi.fn().mockImplementationOnce(()=>new Promise<typeof quietEpisode>(resolve=>{resolveSave=resolve})).mockImplementation(async(_id:string,_n:number,draft:typeof quietEpisode.draft)=>({...quietEpisode,draft:{...draft,revision:2}})),
    restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}
  return {api,finishAutosave:(body:string)=>resolveSave({...quietEpisode,draft:{...quietEpisode.draft,body,revision:1}})}
}

it('자동 저장은 화면을 잠그지 않고 알림도 바꾸지 않는다',async()=>{
  vi.useFakeTimers()
  const {api,finishAutosave}=quietApi()
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({body:'입력'}))
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  expect(api.writeEpisode).toHaveBeenCalledTimes(1)
  expect(result.current.busy).toBe(false)
  expect(result.current.editingLocked).toBe(false)
  await act(async()=>finishAutosave('입력'))
  expect(result.current.dirty).toBe(false)
  expect(result.current.draft.revision).toBe(1)
  expect(result.current.busy).toBe(false)
  expect(result.current.notice).toBe('')
  expect(result.current.error).toBe('')
})

it('자동 저장 중에 누른 버전 저장은 버려지지 않고 자동 저장이 끝난 뒤 새 revision으로 실행된다',async()=>{
  vi.useFakeTimers()
  const {api,finishAutosave}=quietApi()
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({body:'입력'}))
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  let saved:Promise<boolean>=Promise.resolve(false)
  act(()=>{saved=result.current.save()})
  // 누른 요청은 바로 진행 중으로 보이지만, 서버에는 아직 자동 저장만 가 있다.
  expect(result.current.busy).toBe(true)
  expect(api.writeEpisode).toHaveBeenCalledTimes(1)
  await act(async()=>{finishAutosave('입력');expect(await saved).toBe(true)})
  expect(api.writeEpisode).toHaveBeenCalledTimes(2)
  expect(api.writeEpisode).toHaveBeenLastCalledWith('w',1,{title:'1화',body:'입력',revision:1},true,expect.any(AbortSignal))
  expect(result.current.busy).toBe(false)
  expect(result.current.notice).toBe('새 원고 버전을 저장했어요. 발행본은 그대로예요.')
})

it('자동 저장을 기다리던 요청을 취소하면 그 요청은 서버로 가지 않는다',async()=>{
  vi.useFakeTimers()
  const {api,finishAutosave}=quietApi()
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({body:'입력'}))
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  let saved:Promise<boolean>=Promise.resolve(true)
  act(()=>{saved=result.current.save()})
  act(()=>result.current.cancel())
  await act(async()=>{finishAutosave('입력');expect(await saved).toBe(false)})
  expect(api.writeEpisode).toHaveBeenCalledTimes(1)
  expect(result.current.busy).toBe(false)
  expect(result.current.error).toContain('요청을 취소했어요.')
})

it('자동 저장이 서버에 가 있는 동안 회차를 바꾸려 하면 바꾸지 않고, 끝날 때까지 진행 중으로 보여 준다',async()=>{
  vi.useFakeTimers()
  const second={...quietEpisode,number:2,draft:{...quietEpisode.draft,title:'2화'}}
  const {api,finishAutosave}=quietApi([quietEpisode,second])
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(true)
  try {
    const {result}=renderHook(()=>useWritingViewModel('w',api))
    await act(async()=>{})
    act(()=>result.current.edit({body:'입력'}))
    await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
    expect(result.current.busy).toBe(false)
    await act(async()=>{expect(await result.current.select(second)).toBe(false)})
    expect(confirm).not.toHaveBeenCalled()
    expect(result.current.active?.number).toBe(1)
    expect(result.current.busy).toBe(true)
    await act(async()=>finishAutosave('입력'))
    expect(result.current.busy).toBe(false)
    expect(result.current.dirty).toBe(false)
    // 저장이 끝난 뒤에는 묻지 않고 바꾼다.
    await act(async()=>{expect(await result.current.select(second)).toBe(true)})
    expect(result.current.active?.number).toBe(2)
    expect(confirm).not.toHaveBeenCalled()
    expect(api.writeEpisode).toHaveBeenCalledTimes(1)
  } finally {confirm.mockRestore()}
})

it('자동 저장이 끝났을 때 그사이 입력이 남아 있으면 2초 뒤 다시 자동 저장한다',async()=>{
  vi.useFakeTimers()
  const {api,finishAutosave}=quietApi()
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({body:'첫 입력'}))
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  act(()=>result.current.edit({body:'둘째 입력'}))
  // 첫 자동 저장이 아직 서버에 가 있는 동안에는 다시 보내지 않는다.
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  expect(api.writeEpisode).toHaveBeenCalledTimes(1)
  await act(async()=>finishAutosave('첫 입력'))
  expect(result.current.dirty).toBe(true)
  await act(async()=>{await vi.advanceTimersByTimeAsync(1999)})
  expect(api.writeEpisode).toHaveBeenCalledTimes(1)
  await act(async()=>{await vi.advanceTimersByTimeAsync(1)})
  expect(api.writeEpisode).toHaveBeenCalledTimes(2)
  expect(api.writeEpisode).toHaveBeenLastCalledWith('w',1,{title:'1화',body:'둘째 입력',revision:1},false,expect.any(AbortSignal))
  expect(result.current.dirty).toBe(false)
})

it('keeps typing that starts while the AI draft is reloading', async () => {
  const episode = { number: 1, draft: { title: '1화', body: '기존', revision: 0 }, versions: [], publishedVersionId: null, inherited: false, updatedAt: null, checkpointStatus: 'content_only', checkpoints: [] }
  let finishReload: (rows: typeof episode[]) => void = () => {}
  const writingList = vi.fn().mockResolvedValueOnce([episode])
    .mockImplementationOnce(() => new Promise(resolve => { finishReload = resolve }))
  const api = { writingList, setPublicationVisibility: vi.fn(), history: vi.fn(), createEpisode: vi.fn(), writeEpisode: vi.fn(), restoreEpisode: vi.fn(), publishEpisode: vi.fn(), orderScope: vi.fn(), deleteDraft: vi.fn(), deleteEpisode: vi.fn() }
  const { result } = renderHook(() => useWritingViewModel('w', api))
  await act(async () => {})
  let reloading: Promise<void> | undefined
  act(() => { reloading = result.current.aiApplied(1) })
  act(() => result.current.edit({ body: '새로 입력한 문장' }))
  await act(async () => {
    finishReload([{ ...episode, draft: { ...episode.draft, body: '서버의 AI 초안', revision: 1 } }])
    await reloading
  })
  expect(result.current.draft.body).toBe('새로 입력한 문장')
  expect(result.current.episodes[0].draft.body).toBe('서버의 AI 초안')
})

// 4화에서 시작한 반영 요청의 스트림 콜백은 그때 렌더의 aiApplied를 붙잡고 있다. 그 뒤 3화로 옮겨 입력해도 옛 active·dirty를 보고 4화를 덮어쓰던 문제.
it('does not replace the typing in another episode when a late aiApplied call from an older render arrives', async () => {
  const base = { versions: [], publishedVersionId: null, inherited: false, updatedAt: null, checkpointStatus: 'content_only', checkpoints: [] }
  const three = { ...base, number: 3, draft: { title: '3화', body: '셋째 원고', revision: 0 } }
  const four = { ...base, number: 4, draft: { title: '4화', body: '넷째 원고', revision: 0 } }
  const writingList = vi.fn().mockResolvedValueOnce([three, four])
    .mockResolvedValueOnce([three, { ...four, draft: { ...four.draft, body: 'AI가 이어 쓴 넷째', revision: 1 } }])
  const api = { writingList, setPublicationVisibility: vi.fn(), history: vi.fn(), createEpisode: vi.fn(), writeEpisode: vi.fn(), restoreEpisode: vi.fn(), publishEpisode: vi.fn(), orderScope: vi.fn(), deleteDraft: vi.fn(), deleteEpisode: vi.fn() }
  const { result } = renderHook(() => useWritingViewModel('w', api, undefined, 4))
  await act(async () => {})
  expect(result.current.active?.number).toBe(4)
  const stale = result.current.aiApplied
  act(() => { result.current.select(result.current.episodes[0]) })
  act(() => result.current.edit({ body: '3화에서 새로 쓴 문장' }))
  await act(async () => { await stale(4) })
  expect(result.current.active?.number).toBe(3)
  expect(result.current.draft.body).toBe('3화에서 새로 쓴 문장')
  // 목록의 4화 초안은 AI가 이어 쓴 내용으로 갱신돼, 나중에 4화를 열면 보인다.
  expect(result.current.episodes.find((e) => e.number === 4)?.draft.body).toBe('AI가 이어 쓴 넷째')
})

it.each([
  ['로그인이 풀려 목록을 못 불러오면 로그인 안내 표시를 켠다',new SessionExpired('서버 인증이 필요합니다. 로그인한 뒤 다시 시도해 주세요.'),true],
  ['다른 오류는 로그인 안내를 켜지 않는다',new Error('목록 조회 실패'),false],
])('%s',async(_name,failure,expected)=>{
  const api={setPublicationVisibility:vi.fn(),history:vi.fn(),writingList:vi.fn().mockRejectedValue(failure),createEpisode:vi.fn(),writeEpisode:vi.fn(),restoreEpisode:vi.fn(),publishEpisode:vi.fn(),orderScope:vi.fn(),deleteDraft:vi.fn(),deleteEpisode:vi.fn()}
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  expect(result.current.error).toBe(failure.message)
  expect(result.current.expired).toBe(expected)
})

it.each(['autosave', 'version'])('%s 도중 로그인이 만료되면 입력을 유지하고 재로그인을 안내한다', async (kind) => {
  vi.useFakeTimers()
  const { api } = quietApi()
  const failure = new SessionExpired('로그인한 뒤 다시 저장해 주세요.')
  api.writeEpisode.mockReset().mockRejectedValue(failure)
  const { result } = renderHook(() => useWritingViewModel('w', api))
  await act(async () => {})
  act(() => result.current.edit({ body: '계속 쓰던 원고' }))
  await act(async () => {
    if (kind === 'autosave') await vi.advanceTimersByTimeAsync(2000)
    else await result.current.save()
  })
  expect(result.current.saveError).toBe(failure.message)
  expect(result.current.draft.body).toBe('계속 쓰던 원고')
  expect(result.current.expired).toBe(true)
})


// ── 사용자가 누른 요청의 실패 안내는 자동 저장이 지우지 않는다 ──
it.each([
  ['오류',new Error('버전 저장에 실패했어요.'),false],
  ['로그인 만료',new SessionExpired('로그인한 뒤 다시 저장해 주세요.'),true],
] as const)('누른 버전 저장이 실패(%s)하면 2초 뒤 자동 저장이 그 안내를 지우거나 같은 입력을 다시 저장하지 않는다',async(_name,failure,expired)=>{
  vi.useFakeTimers()
  const episode=row(1)
  const api=deletionApi([episode])
  api.writeEpisode.mockRejectedValueOnce(failure).mockImplementation(async(_id,_number,draft)=>({...episode,draft:{...draft,revision:5}}))
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({body:'미저장 입력'}))
  await act(async()=>{expect(await result.current.save()).toBe(false)})
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  expect(api.writeEpisode).toHaveBeenCalledTimes(1)
  expect(result.current.error).toBe(failure.message)
  expect(result.current.saveError).toBe(failure.message)
  expect(result.current.expired).toBe(expired)
  expect(result.current.dirty).toBe(true)
})

it.each(['edit','retry'] as const)('누른 버전 저장이 실패한 뒤에도 %s로 초안만 다시 저장한다',async action=>{
  vi.useFakeTimers()
  const episode=row(1)
  const api=deletionApi([episode])
  api.writeEpisode.mockRejectedValueOnce(new Error('버전 저장에 실패했어요.')).mockImplementation(async(_id,_number,draft)=>({...episode,draft:{...draft,revision:5}}))
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({body:'미저장 입력'}))
  await act(async()=>{await result.current.save()})
  await act(async()=>{if(action==='edit')result.current.edit({body:'계속 쓴 입력'});else result.current.retrySave()})
  await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
  expect(api.writeEpisode).toHaveBeenCalledTimes(2)
  expect(api.writeEpisode).toHaveBeenLastCalledWith('w',1,{title:'1화',body:action==='edit'?'계속 쓴 입력':'미저장 입력',revision:4},false,expect.any(AbortSignal))
  expect(result.current.dirty).toBe(false)
  expect(result.current.error).toBe('')
})

// '서버에 연결하지 못했어요'는 요청이 TypeError로 실패했을 때만 붙인다. 응답을 반영하다 난 코드 오류까지 연결 문제로 바꾸면 원인을 가린다.
it('저장 응답을 반영하다 난 TypeError는 연결 오류 안내로 바꾸지 않는다',async()=>{
  const api=deletionApi([row(1)])
  let reads=0
  const response=row(1)
  // 응답을 반영하는 첫 줄(put)에서 draft를 읽을 때만 코드 오류가 난다. 그 뒤 렌더는 정상 초안을 읽는다.
  Object.defineProperty(response,'draft',{get(){if(reads++===0)throw new TypeError('응답 반영 중 코드 오류');return {title:'1화',body:'입력',revision:5}}})
  api.writeEpisode.mockResolvedValue(response)
  const {result}=renderHook(()=>useWritingViewModel('w',api))
  await act(async()=>{})
  act(()=>result.current.edit({body:'입력'}))
  await act(async()=>{expect(await result.current.save()).toBe(false)})
  expect(result.current.saveError).toBe('응답 반영 중 코드 오류')
  expect(result.current.error).toBe('응답 반영 중 코드 오류')
})

// #553 다른 곳(MCP)에서 바뀐 알림: 확인 없이 서버 값으로 다시 읽는 refresh와, 확인을 거치는 메뉴의 reload
it('refresh는 저장하지 않은 입력을 확인 없이 서버 값으로 바꾸고, reload는 입력이 있으면 먼저 확인한다',async()=>{
  const api=deletionApi([row(1)])
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(false)
  try {
    const {result}=renderHook(()=>useWritingViewModel('w',api))
    await act(async()=>{})
    act(()=>result.current.edit({body:'미저장 입력'}))
    expect(result.current.dirty).toBe(true)
    await act(async()=>{expect(await result.current.reload()).toBe(false)})
    expect(confirm).toHaveBeenCalledWith('저장하지 않은 입력을 버리고 이동할까요?')
    expect(api.writingList).toHaveBeenCalledTimes(1)
    expect(result.current.draft.body).toBe('미저장 입력')
    confirm.mockClear()
    api.writingList.mockResolvedValue([row(1,{draft:{title:'1화',body:'서버에서 바뀐 원고',revision:5}})])
    await act(async()=>{expect(await result.current.refresh()).toBe(true)})
    expect(confirm).not.toHaveBeenCalled()
    expect(api.writingList).toHaveBeenCalledTimes(2)
    expect(result.current.draft.body).toBe('서버에서 바뀐 원고')
    expect(result.current.dirty).toBe(false)
  } finally {confirm.mockRestore()}
})

it('refresh로 다시 읽었을 때 열어 둔 회차가 서버에서 지워졌으면 첫 회차를 열고, 하나도 없으면 빈 화면으로 두며, 읽지 못하면 false와 오류를 남긴다',async()=>{
  const api=deletionApi([row(1),row(2)])
  const {result}=renderHook(()=>useWritingViewModel('w',api,undefined,2))
  await act(async()=>{})
  expect(result.current.active?.number).toBe(2)
  api.writingList.mockResolvedValue([row(1)])
  await act(async()=>{expect(await result.current.refresh()).toBe(true)})
  expect(result.current.active?.number).toBe(1)
  api.writingList.mockResolvedValue([])
  await act(async()=>{expect(await result.current.refresh()).toBe(true)})
  expect(result.current.active).toBeNull()
  expect(result.current.draft.body).toBe('')
  api.writingList.mockRejectedValue(new Error('연결 실패'))
  await act(async()=>{expect(await result.current.refresh()).toBe(false)})
  expect(result.current.error).toBe('연결 실패')
})

// #730 그래프에서 고른 저장 버전을 작업 초안에 불러온다: 새 버전은 만들지 않고, 입력처럼 자동 저장이 초안으로 저장한다.
const savedVersion=(id:string,patch:Record<string,unknown>={})=>({id,episode:1,title:'버전 제목',body:'버전 본문',authorNote:'버전 작가의 말',revision:2,savedAt:'2026-11-04T00:00:00Z',...patch})

it('loadVersion은 고른 저장 버전의 제목·본문·작가의 말을 현재 초안 revision으로 불러오고, 새 버전 없이 자동 저장이 초안으로 저장한다',async()=>{
  vi.useFakeTimers()
  const versions=[savedVersion('v1',{title:'첫 버전',body:'첫 본문',authorNote:'첫 말'}),savedVersion('v2')]
  const loaded={title:'첫 버전',body:'첫 본문',authorNote:'첫 말',revision:4}
  const api=deletionApi([row(1,{versions})])
  api.writeEpisode.mockResolvedValue(row(1,{versions,draft:{...loaded,revision:5}}))
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(true)
  try {
    const {result}=renderHook(()=>useWritingViewModel('w',api))
    await act(async()=>{})
    act(()=>result.current.loadVersion('없는 버전'))
    expect(result.current.draft.body).toBe('기존')
    expect(result.current.notice).toBe('')
    act(()=>result.current.loadVersion('v1'))
    expect(result.current.draft).toEqual(loaded)
    expect(result.current.dirty).toBe(true)
    expect(result.current.notice).toBe('버전 1의 내용을 본문에 불러왔어요. 버전으로 남기려면 버전 저장을 눌러 주세요.')
    expect(confirm).not.toHaveBeenCalled()
    expect(api.writeEpisode).not.toHaveBeenCalled()
    await act(async()=>{await vi.advanceTimersByTimeAsync(2000)})
    expect(api.writeEpisode).toHaveBeenCalledExactlyOnceWith('w',1,loaded,false,expect.any(AbortSignal))
    expect(api.restoreEpisode).not.toHaveBeenCalled()
    expect(result.current.dirty).toBe(false)
    // 자동 저장의 성공은 안내를 지우지 않는다: 작가가 다음에 입력하거나 다른 요청을 누를 때까지 상태 줄에 남는다.
    expect(result.current.notice).toContain('버전 1의 내용을')
  } finally {confirm.mockRestore()}
})

it('loadVersion은 저장하지 않은 입력이 있으면 덮어쓰기 전에 묻고, 취소하면 입력과 안내를 그대로 둔다',async()=>{
  const api=deletionApi([row(1,{versions:[savedVersion('v1'),savedVersion('v2',{title:'둘째',body:'둘째 본문',authorNote:undefined})]})])
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(false)
  try {
    const {result}=renderHook(()=>useWritingViewModel('w',api))
    await act(async()=>{})
    act(()=>result.current.edit({body:'미저장 입력'}))
    act(()=>result.current.loadVersion('v2'))
    expect(confirm).toHaveBeenCalledExactlyOnceWith('저장하지 않은 입력을 버리고 이 버전을 불러올까요?')
    expect(result.current.draft).toEqual({title:'1화',body:'미저장 입력',revision:4})
    expect(result.current.notice).toBe('')
    confirm.mockReturnValue(true)
    act(()=>result.current.loadVersion('v2'))
    expect(result.current.draft).toEqual({title:'둘째',body:'둘째 본문',authorNote:undefined,revision:4})
    expect(result.current.notice).toContain('버전 2의 내용을')
  } finally {confirm.mockRestore()}
})

it('summary 목록의 빈 본문은 편집기에 넣지 않고 그 회차만 받은 뒤 연다', async () => {
  const lite = row(1, { lite: true, draft: { title: '1화', body: '', authorNote: '말', revision: 4 } })
  const full = row(1, { draft: { title: '1화', body: '진짜', authorNote: '말', revision: 4 } })
  const api = { ...deletionApi([lite]), writingEpisode: vi.fn().mockResolvedValue(full) }
  const { result } = renderHook(() => useWritingViewModel('w', api))
  await act(async () => {})
  expect(api.writingList).toHaveBeenCalledWith('w', expect.any(AbortSignal), 'summary')
  expect(api.writingEpisode).toHaveBeenCalledWith('w', 1, expect.any(AbortSignal))
  expect(result.current.draft.body).toBe('진짜')
  expect(result.current.active?.lite).not.toBe(true)
})

// 실제 EpisodeUseCase는 클래스라 메서드를 떼어 부르면 this가 없어진다("reading 'repository'" 오류).
it('클래스 UseCase의 writingEpisode도 this를 잃지 않고 불러 연다', async () => {
  const lite = row(1, { lite: true, draft: { title: '1화', body: '', revision: 4 } })
  const full = row(1, { draft: { title: '1화', body: '진짜', revision: 4 } })
  class Api { repository = { writingEpisode: vi.fn().mockResolvedValue(full) }; writingEpisode(id: string, n: number, signal?: AbortSignal) { return this.repository.writingEpisode(id, n, signal) } }
  const api = Object.assign(new Api(), deletionApi([lite]))
  const { result } = renderHook(() => useWritingViewModel('w', api))
  await act(async () => {})
  expect(result.current.draft.body).toBe('진짜')
})

it('본문을 못 받거나 단건도 lite면 빈 본문을 저장·발행·복원·버전 보기에 보내지 않는다', async () => {
  const lite = row(1, { lite: true, draft: { title: '1화', body: '', revision: 4 }, versions: [{ id: 'v', title: '1화', body: '', revision: 1, episode: 1, savedAt: '2026-11-01T00:00:00Z' }] })
  const api = { ...deletionApi([lite]), writingEpisode: vi.fn().mockRejectedValueOnce(new Error('실패')).mockResolvedValue(lite) }
  const failed = renderHook(() => useWritingViewModel('w', api))
  await act(async () => {})
  expect(failed.result.current.active).toBeNull()
  expect(failed.result.current.draft.body).toBe('')
  expect(failed.result.current.error).toBe('실패')
  failed.unmount()
  const again = renderHook(() => useWritingViewModel('w', api))
  await act(async () => {})
  expect(again.result.current.active).toBeNull()
  expect(again.result.current.error).toContain('회차 본문을 아직')
  await act(async () => { await again.result.current.save(); await again.result.current.publish('v', true); await again.result.current.restore('v') })
  again.result.current.loadVersion('v')
  expect(api.writeEpisode).not.toHaveBeenCalled()
  expect(api.publishEpisode).not.toHaveBeenCalled()
  expect(api.restoreEpisode).not.toHaveBeenCalled()
})

it('목록에서 고른 lite 회차는 그 회차만 받아 열고, 받는 동안 이전 본문을 비우지 않는다', async () => {
  const full = row(2, { draft: { title: '2화', body: '둘', revision: 1 } })
  let release!: (value: typeof full) => void
  const api = { ...deletionApi([row(1), row(2, { lite: true, draft: { title: '2화', body: '', revision: 1 } })]), writingEpisode: vi.fn(() => new Promise<typeof full>(resolve => { release = resolve })) }
  const { result } = renderHook(() => useWritingViewModel('w', api))
  await act(async () => {})
  expect(api.writingEpisode).not.toHaveBeenCalled()
  let pending!: Promise<boolean>
  let settled = false
  act(() => { pending = result.current.select(result.current.episodes[1]).then((ok) => { settled = true; return ok }) })
  expect(settled).toBe(false)
  expect(result.current.opening).toBe(2)
  expect(result.current.editingLocked).toBe(true)
  expect(result.current.draft.body).toBe('기존')
  await act(async () => { release(full); expect(await pending).toBe(true) })
  expect(result.current.active?.number).toBe(2)
  expect(result.current.draft.body).toBe('둘')
  expect(result.current.opening).toBeNull()
})

it('lite 회차를 받는 동안 이전 회차에 쓴 입력을 덮지 않고 저장을 시작하지 않는다', async () => {
  const full = row(2, { draft: { title: '2화', body: '둘', revision: 1 } })
  let release!: (value: typeof full) => void
  const api = { ...deletionApi([row(1), row(2, { lite: true, draft: { title: '2화', body: '', revision: 1 } })]), writingEpisode: vi.fn(() => new Promise<typeof full>((resolve) => { release = resolve })) }
  const { result } = renderHook(() => useWritingViewModel('w', api))
  await act(async () => {})
  let pending!: Promise<boolean>
  act(() => { pending = result.current.select(result.current.episodes[1]) })
  act(() => result.current.edit({ body: '지켜' }))
  await act(async () => { expect(await result.current.save()).toBe(false) })
  expect(api.writeEpisode).not.toHaveBeenCalled()
  await act(async () => { release(full); expect(await pending).toBe(false) })
  expect(result.current.active?.number).toBe(1)
  expect(result.current.draft.body).toBe('지켜')
})

it('다시 읽기는 summary의 빈 본문으로 연 원고를 덮지 않는다', async () => {
  const full = row(1, { draft: { title: '1화', body: '진짜', revision: 4 } })
  const lite = row(1, { lite: true, draft: { title: '1화', body: '', revision: 4 } })
  const api = { ...deletionApi([full]), writingEpisode: vi.fn().mockResolvedValue(full) }
  const { result } = renderHook(() => useWritingViewModel('w', api))
  await act(async () => {})
  api.writingList.mockResolvedValueOnce([lite])
  await act(async () => { await result.current.refresh() })
  expect(api.writingEpisode).toHaveBeenCalledWith('w', 1, expect.any(AbortSignal))
  expect(result.current.draft.body).toBe('진짜')
})
