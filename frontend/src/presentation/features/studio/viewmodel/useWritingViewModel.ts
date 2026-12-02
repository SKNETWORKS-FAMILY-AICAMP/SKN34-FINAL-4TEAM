import { useEffect, useEffectEvent, useRef, useState } from 'react'
import { appContainer } from '../../../../app/appContainer'
import { EPISODE_NOT_LOADED, episodeBodyReady, type Draft, type EpisodeOrderScope, type WritingEpisode, type PublicationEvent } from '../../../../domain/entities/content'
import type { EpisodeUseCase } from '../../../../domain/usecases/EpisodeUseCase'
import type {MediaUseCase} from '../../../../domain/usecases/MediaUseCase'
import {imageMarker} from '../../../../domain/entities/media'
import {pickEpisode} from './pickEpisode'
import {SessionExpired} from '../../../../domain/repositories/ProfileRepository'
import {shouldAutoSave} from '../../../../domain/entities/draftAutosave'

type WritingApi = Pick<EpisodeUseCase,'writingList'|'createEpisode'|'writeEpisode'|'restoreEpisode'|'publishEpisode'|'orderScope'|'deleteDraft'|'deleteEpisode'|'setPublicationVisibility'|'history'> & Partial<Pick<EpisodeUseCase,'writingEpisode'>>
type OrderLookup = { status: 'loading' } | { status: 'failed'; message: string } | { status: 'ready'; scope: EpisodeOrderScope }
// 서버가 거절하는 조건 중 화면이 이미 아는 값(발행본·저장 버전·마지막 회차)만 미리 알린다. 이미지·설정 범위·AI·Fork 참조는 서버가 판단하고 409로 안내한다.
function deleteBlocker(active:WritingEpisode|null,episodes:WritingEpisode[]) {
  if(!active)return ''
  if(active.inherited)return '원작 기준 회차는 삭제할 수 없어요.'
  const kept=[active.publishedVersionId&&'발행본',active.versions.length>0&&'저장한 버전'].filter(Boolean).join('·')
  const last=Math.max(...episodes.map(e=>e.number))
  return [kept&&`${kept}이 있는 회차는 삭제할 수 없어요.`,active.number<last&&`마지막 회차(${last}화)만 삭제할 수 있어요.`].filter(Boolean).join(' ')
}
function readFull(api: WritingApi, id: string, row: WritingEpisode, signal: AbortSignal) {
  if (episodeBodyReady(row)) return Promise.resolve(row)
  // 메서드를 떼어 부르면 클래스 UseCase의 this가 없어진다: api에서 바로 부른다.
  if (!api.writingEpisode) return Promise.reject(new Error(EPISODE_NOT_LOADED))
  return api.writingEpisode(id, row.number, signal).then(loaded => { if (!episodeBodyReady(loaded)) throw new Error(EPISODE_NOT_LOADED); return loaded })
}
/** initialEpisode(주소의 ?ep=n)는 처음 목록을 읽을 때 열 회차다. 없는 번호면 목록에서 직접 고르게 한다. */
export function useWritingViewModel(id:string, api:WritingApi=appContainer.resolve('episodeUseCase'), media:Pick<MediaUseCase,'upload'>=appContainer.resolve('mediaUseCase'), initialEpisode?:number, confirmPlanLeave?:()=>boolean) {
  const [episodes,setEpisodes]=useState<WritingEpisode[]>([])
  const [active,setActive]=useState<WritingEpisode|null>(null)
  const [draft,setDraft]=useState<Draft>({title:'',body:'',revision:0})
  const [busy,setBusy]=useState(false)
  const [editingLocked,setEditingLocked]=useState(false)
  const [ready,setReady]=useState(false)
  const [opening,setOpening]=useState<number|null>(null)
  const [error,setError]=useState('')
  const [expired,setExpired]=useState(false)
  const [failedDraft,setFailedDraft]=useState<Draft|null>(null)
  const [saving,setSaving]=useState(false)
  const [saveError,setSaveError]=useState('')
  const [notice,setNotice]=useState('')
  const fail=(e:unknown,fallback:string)=>{setExpired(e instanceof SessionExpired);setError(e instanceof Error?e.message:fallback)}
  const [orderLookup,setOrderLookup]=useState<OrderLookup|null>(null)
  const orderRequest=useRef<AbortController|null>(null)
  const [publicationHistory,setPublicationHistory]=useState<PublicationEvent[]|null>(null)
  const [historyLoading,setHistoryLoading]=useState(false)
  const [historyError,setHistoryError]=useState('')
  // 발행 이력은 읽기 전용이라 저장 요청(run)과 분리한다. 실패해도 원고 저장·자동저장을 막지 않는다.
  const historyRequest=useRef<AbortController|null>(null)
  // 발행 상태가 바뀌면 진행 중인 이전 조회 응답이 새 상태를 덮지 않게 함께 취소한다.
  const resetHistory=()=>{historyRequest.current?.abort();setPublicationHistory(null)}
  // ?ep=n은 처음 읽은 목록에만 쓴다. 쓰고 나면 비워 다른 작품·다시 읽기가 옛 번호를 따르지 않게 한다.
  const entry=useRef(initialEpisode)
  const openingRequest=useRef<AbortController|null>(null)
  const current=useRef(draft)
  const aiReload=useRef<AbortController|null>(null)
  // 서버에 가 있는 요청은 사용자가 누른 것이든 자동 저장이든 하나뿐이다.
  const pending=useRef<AbortController|null>(null)
  // 진행 중인 자동 저장과, 그것이 끝나기를 기다리는 사용자 요청
  const autosave=useRef<Promise<void>|null>(null)
  const waiting=useRef<AbortController|null>(null)
  const dirty=!!active&&(draft.title!==active.draft.title||draft.body!==active.draft.body||(draft.authorNote??'')!==(active.draft.authorNote??''))
  // 늦게 불리는 aiApplied(반영 요청이 시작된 렌더의 함수를 스트림 콜백이 붙잡고 있다)가 옛 값이 아니라 지금의 활성 회차·입력 상태를 보게 한다.
  const latest=useRef({active,dirty})
  latest.current={active,dirty}
  const put=(d:Draft)=>{current.current=d;setDraft(d)}
  const resetOrder=()=>{orderRequest.current?.abort();orderRequest.current=null;setOrderLookup(null)}
  const install=(e:WritingEpisode)=>{
    if(!episodeBodyReady(e)){setError(EPISODE_NOT_LOADED);return}
    aiReload.current?.abort();resetOrder();setActive(e);put(e.draft);setNotice('');setError('');setSaveError('');setFailedDraft(null);setExpired(false)
  }
  const loadBody=(row:WritingEpisode,signal:AbortSignal)=>readFull(api,id,row,signal)
  useEffect(()=>{
    const controller=new AbortController()
    api.writingList(id,controller.signal,'summary').then(async rows=>{
      if(controller.signal.aborted)return
      const wanted=entry.current;const first=pickEpisode(rows,wanted);entry.current=undefined
      setEpisodes(rows)
      if(!first){if(wanted!==undefined&&rows.length)setError('요청한 회차가 없어요. 회차 목록에서 선택해 주세요.');setReady(true);return}
      try {
        const loaded=await readFull(api,id,first,controller.signal)
        if(controller.signal.aborted)return
        if(loaded!==first)setEpisodes(list=>list.map(row=>row.number===loaded.number?loaded:row))
        install(loaded)
      } catch(e:unknown) {if(!controller.signal.aborted)fail(e,'회차 본문을 불러오지 못했어요.')}
      finally {if(!controller.signal.aborted)setReady(true)}
    }).catch((e:unknown)=>{if(!controller.signal.aborted){fail(e,'회차를 불러오지 못했어요.');setReady(true)}})
    return ()=>{controller.abort();openingRequest.current?.abort();aiReload.current?.abort();pending.current?.abort();waiting.current?.abort();historyRequest.current?.abort();orderRequest.current?.abort();orderRequest.current=null}
  },[id,api])
  useEffect(()=>{
    const leave=(e:BeforeUnloadEvent)=>{if(dirty||busy)e.preventDefault()}
    window.addEventListener('beforeunload',leave)
    return ()=>window.removeEventListener('beforeunload',leave)
  },[dirty,busy])
  // 사용자가 누른 요청: 화면을 진행 중으로 잠근다. 자동 저장이 서버에 가 있으면 끝나기를 기다렸다가 실행한다(누른 요청을 버리지 않고, 옛 revision으로 보내 충돌하지도 않는다).
  const run=async(action:(signal:AbortSignal)=>Promise<void>,lockEditing=true)=>{
    if(openingRequest.current||waiting.current||(pending.current&&!autosave.current))return false
    const controller=new AbortController();setBusy(true);setError('');setExpired(false);setNotice('')
    setEditingLocked(lockEditing)
    if(autosave.current){waiting.current=controller;await autosave.current;waiting.current=null;if(controller.signal.aborted)return false}
    pending.current=controller
    try {await action(controller.signal);return !controller.signal.aborted}
    // 실패한 입력은 자동 저장도 멈춘다: 2초 뒤 자동 저장이 이 실패 안내를 지우거나 같은 입력으로 되풀이하면 안 된다. 다음 편집이나 `초안 저장 다시 시도`가 다시 시작한다.
    catch(e){if(!controller.signal.aborted){setFailedDraft(current.current);fail(e,'저장에 실패했어요. 입력은 화면에 남아 있어요.')}return false}
    finally {if(pending.current===controller){pending.current=null;if(!controller.signal.aborted){setBusy(false);setEditingLocked(false)}}}
  }
  const merge=(e:WritingEpisode)=>{if(!episodeBodyReady(e))throw new Error(EPISODE_NOT_LOADED);setEpisodes(rows=>[...rows.filter(x=>x.number!==e.number),e].sort((a,b)=>a.number-b.number));setActive(e)}
  const write=async(version:boolean,signal:AbortSignal)=>{
    if(!active||active.inherited)return
    if(!episodeBodyReady(active))throw new Error(EPISODE_NOT_LOADED)
    const sent=current.current
    setSaving(true);setSaveError('')
    try {
    // TypeError는 fetch가 연결하지 못했을 때만 이 안내로 바꾼다. 응답을 반영하다 난 코드 오류는 원인 그대로 알린다.
    const result=await api.writeEpisode(id,active.number,sent,version,signal).catch((e:unknown)=>{throw e instanceof TypeError?new Error('서버에 연결하지 못했어요. 연결을 확인하고 저장을 다시 시도해 주세요.'):e})
    if(signal.aborted)return
    if(version)resetOrder()
    merge(result)
    // A response acknowledges the sent draft, never typing that happened while it was in flight.
    put(current.current.title===sent.title && current.current.body===sent.body && current.current.authorNote===sent.authorNote ? result.draft : {...current.current,revision:result.draft.revision})
    // 자동 저장의 성공은 상단의 저장 상태('저장됨')가 알린다. 알림 문단은 사용자가 누른 버전 저장만 쓴다.
    if(version)setNotice('새 원고 버전을 저장했어요. 발행본은 그대로예요.')
    } catch(e) {
      if (!signal.aborted) setSaveError(e instanceof Error ? e.message : '저장에 실패했어요. 입력은 화면에 남아 있어요.')
      throw e
    } finally {if(!signal.aborted)setSaving(false)}
  }
  const save=()=>run(signal=>write(true,signal))
  // 발행과 체크포인트 되돌리기는 같은 회차 발행 요청이다. 완료 안내만 다르고, 성공 표시는 실제 응답을 받은 뒤에만 한다.
  const publishVersion=(versionId:string,rights:boolean,done:string)=>run(async signal=>{if(!active)return;if(!episodeBodyReady(active))throw new Error(EPISODE_NOT_LOADED);const e=await api.publishEpisode(id,active.number,current.current.revision,versionId,rights,signal);if(!signal.aborted){resetHistory();merge(e);put({...current.current,revision:e.draft.revision});setNotice(done)}})
  // 실패한 입력만 멈춘다. 새 입력·명시적 재시도는 공용 오류와 관계없이 초안 저장을 다시 예약한다.
  // 서버에 가 있는 동안 다시 예약된 자동 저장은 건너뛰고, 응답으로 active가 바뀌면 아래 효과가 남은 입력을 다시 예약한다.
  const autoSave=()=>{
    if(openingRequest.current||pending.current||waiting.current)return
    const sent=current.current
    const controller=new AbortController();pending.current=controller;setError('')
    const saving=write(false,controller.signal)
      .catch((e:unknown)=>{if(!controller.signal.aborted){setFailedDraft(sent);fail(e,'저장에 실패했어요. 입력은 화면에 남아 있어요.')}})
      .finally(()=>{if(pending.current===controller)pending.current=null;if(autosave.current===saving)autosave.current=null})
    autosave.current=saving
  }
  const scheduledAutoSave=useEffectEvent(autoSave)
  useEffect(()=>{
    if(!shouldAutoSave({dirty,busy,inherited:active?.inherited??false,draft,failedDraft}))return
    const timer=window.setTimeout(()=>scheduledAutoSave(),2000)
    return ()=>window.clearTimeout(timer)
  },[draft,active,busy,failedDraft,dirty])
  // 요청이 서버에 가 있으면 true다. 그것이 자동 저장이면 끝날 때까지 화면을 진행 중으로 올려, 회차 전환·이동·삭제가 왜 안 되는지 보이고 취소할 수 있게 한다.
  const inFlight=()=>{
    if(!pending.current)return false
    if(autosave.current)void run(async()=>{},false)
    return true
  }
  const mayLeave=()=>!inFlight()&&(confirmPlanLeave?.()??true)&&(!dirty||window.confirm('저장하지 않은 입력을 버리고 이동할까요?'))
  // 삭제가 서버에 확정되면 true다. 뒤이은 목록 재조회가 실패해도 true라서 화면이 사라진 버튼 대신 초점을 옮길 수 있다.
  const remove=async(whole:boolean)=>{
    if(!active||active.inherited||inFlight())return false
    if(!(confirmPlanLeave?.()??true))return false
    if(!window.confirm(whole?'회차를 삭제할까요? 삭제하면 되돌릴 수 없어요. 같은 번호로 새 회차를 만들 수 있어요. 저장하지 않은 입력은 사라져요.':'작업 초안을 삭제할까요? 저장 버전과 발행본은 보존하며, 저장하지 않은 입력은 사라져요.'))return false
    let removed=false
    await run(async signal=>{
      const removeAction=whole?api.deleteEpisode.bind(api):api.deleteDraft.bind(api)
      await removeAction(id,active.number,active.draft.revision,signal)
      if(signal.aborted)return
      removed=true
      resetOrder()
      setNotice(whole?'회차를 삭제했어요.':'작업 초안을 삭제했어요. 새로 입력하면 새 초안으로 저장돼요.')
      // The deletion is committed: never retain a dirty buffer that could auto-save it back.
      setActive(null);put({title:'',body:'',revision:0});setEpisodes([]);setSaveError('');setFailedDraft(null)
      const rows=await api.writingList(id,signal,'summary')
      if(signal.aborted)return
      const next=rows.find(e=>e.number===active.number)??rows[0]
      if(!next){setEpisodes(rows);return}
      const loaded=await loadBody(next,signal)
      if(signal.aborted)return
      setEpisodes(rows.map(row=>row.number===loaded.number?loaded:row))
      setActive(loaded);put(loaded.draft)
    })
    return removed
  }
  const changeVisibility=(visible:boolean,rights:boolean)=>{
    if(!active||active.inherited||dirty||inFlight())return Promise.resolve(false)
    if(!visible&&!window.confirm('이 회차의 공개를 중단할까요? 저장 버전과 기존 Fork는 보존돼요.'))return Promise.resolve(false)
    return run(async signal=>{
      const result=await api.setPublicationVisibility(id,active.number,current.current.revision,visible,rights,signal)
      if(signal.aborted)return
      resetHistory();merge(result);put({...current.current,revision:result.draft.revision})
      setNotice(visible?'중단했던 발행본을 다시 공개했어요.':'회차 공개를 중단했어요.')
    })
  }
  // 서버 값으로 목록과 활성 회차를 다시 읽는다. 저장하지 않은 입력은 확인 없이 버리므로, 확인이 필요한 메뉴(reload)는 mayLeave 뒤에 부르고
  // 다른 곳(MCP)에서 바뀐 알림(useMcpChangeWatch)은 입력이 없을 때 자동으로, 있으면 배너를 사용자가 누른 뒤에 부른다. 읽었으면 true다.
  const refresh=()=>run(async signal=>{
    const rows=await api.writingList(id,signal,'summary')
    if(signal.aborted)return
    const target=rows.find(x=>x.number===active?.number)??rows[0]
    if(!target){setEpisodes(rows);resetOrder();setActive(null);put({title:'',body:'',revision:0});setReady(true);return}
    const loaded=await loadBody(target,signal)
    if(signal.aborted)return
    setEpisodes(rows.map(row=>row.number===loaded.number?loaded:row));install(loaded);setReady(true)
  })
  return {publicationHistory,changeVisibility,
    orderLookup,
    historyLoading,historyError,
    loadPublicationHistory:async()=>{
      historyRequest.current?.abort()
      const controller=new AbortController();historyRequest.current=controller
      setPublicationHistory(null);setHistoryError('');setHistoryLoading(true)
      try {
        const result=await api.history(id,controller.signal)
        if(controller.signal.aborted)return
        if(!result.publicationHistory)throw new Error('발행 이력 응답을 확인할 수 없어요.')
        setPublicationHistory(result.publicationHistory)
      } catch(e) {if(!controller.signal.aborted)setHistoryError(e instanceof Error?e.message:'발행 이력을 불러오지 못했어요.')}
      finally {if(historyRequest.current===controller){historyRequest.current=null;setHistoryLoading(false)}}
    },
    /** 집필 AI가 작가 승인으로 회차 초안을 바꿨다(Content MCP). 목록을 다시 읽고, 고치던 글이 없으면 새 초안을 연다. */
    aiApplied:async(number:number)=>{
      aiReload.current?.abort()
      const controller=new AbortController();aiReload.current=controller
      const before=current.current
      try{
        const rows=await api.writingList(id,controller.signal,'summary')
        if(controller.signal.aborted)return
        const next=rows.find(e=>e.number===number)
        setEpisodes(previous=>rows.map(row=>{
          const saved=previous.find(episode=>episode.number===row.number)
          if(saved&&saved.draft.revision>row.draft.revision)return saved
          if(!episodeBodyReady(row)&&saved&&episodeBodyReady(saved)&&saved.draft.revision===row.draft.revision)return {...row,draft:saved.draft,versions:saved.versions}
          return row
        }))
        if(latest.current.active?.number!==number)return
        // 재조회 중 편집·저장·회차 이동이 있으면 그 화면 상태가 우선이다.
        if(latest.current.dirty||current.current!==before){
          setNotice('AI가 이 회차 초안을 바꿨어요. 작성 중인 변경을 복사해 둔 뒤 회차를 다시 열어 주세요.')
          return
        }
        if(next&&!pending.current&&!waiting.current){
          const loaded=await loadBody(next,controller.signal)
          if(controller.signal.aborted||latest.current.active?.number!==number||latest.current.dirty||current.current!==before)return
          setEpisodes(list=>list.map(row=>row.number===loaded.number?loaded:row))
          install(loaded)
        }
      }catch(e){if(!controller.signal.aborted)fail(e,'AI가 반영한 초안을 다시 불러오지 못했어요.')}
      finally{if(aiReload.current===controller)aiReload.current=null}
    },
    episodes,active,draft,busy,editingLocked,ready,opening,error,expired,notice,dirty,saving,saveError,mayLeave,deleteBlocker:deleteBlocker(active,episodes),
    clearNotice:()=>setNotice(''),
    // 회차 목록의 항목별 메뉴가 선택하지 않은 회차의 삭제 가능 여부도 같은 규칙으로 알린다.
    deleteBlockerOf:(e:WritingEpisode)=>deleteBlocker(e,episodes),
    edit:(patch:Partial<Pick<Draft,'title'|'body'|'authorNote'>>)=>{put({...current.current,...patch});setNotice('')},
    // 버전 그래프에서 고른 저장 버전의 제목·본문·작가의 말을 작업 초안에 불러온다(#730). 새 저장 버전은 만들지 않고, 입력처럼 자동 저장이 초안으로 저장한다(버전으로 남기려면 버전 저장).
    // 저장하지 않은 입력이 있으면 덮어쓰기 전에 확인을 받고, 취소하거나 없는 버전이면 아무것도 바꾸지 않는다. 편집이 잠긴 회차인지는 부르는 화면이 정한다(제목·본문 readOnly와 같다).
    // ponytail: 이미 자동 저장된 초안은 묻지 않고 덮어쓴다(버전으로 남기지 않았다면 되돌릴 수 없다). 초안이 어떤 저장 버전과도 다를 때 묻는 규칙은 정책이 정해지면 더한다.
    loadVersion:(versionId:string)=>{
      if(!episodeBodyReady(active)){setError(EPISODE_NOT_LOADED);return}
      const at=active?.versions.findIndex(v=>v.id===versionId)??-1
      const version=active?.versions[at]
      if(!version)return
      if(dirty&&!window.confirm('저장하지 않은 입력을 버리고 이 버전을 불러올까요?'))return
      put({...current.current,title:version.title,body:version.body,authorNote:version.authorNote})
      setNotice(`버전 ${at+1}의 내용을 본문에 불러왔어요. 버전으로 남기려면 버전 저장을 눌러 주세요.`)
    },
    save,
    retrySave:()=>{if(active&&!active.inherited&&dirty&&!pending.current&&!waiting.current){setFailedDraft(null);setError('');autoSave()}},
    deleteDraft:()=>remove(false),
    deleteEpisode:()=>remove(true),
    checkOrder:async()=>{
      if(!active||orderRequest.current)return
      const controller=new AbortController()
      orderRequest.current=controller
      setOrderLookup({status:'loading'})
      try {
        const scope=await api.orderScope(id,active.number,controller.signal)
        if(!controller.signal.aborted)setOrderLookup({status:'ready',scope})
      } catch(failure) {
        if(!controller.signal.aborted)setOrderLookup({status:'failed',message:failure instanceof Error?failure.message:'순서 변경 후보를 불러오지 못했어요.'})
      } finally {
        if(orderRequest.current===controller)orderRequest.current=null
      }
    },
    select:async (e:WritingEpisode)=>{
      if(!mayLeave())return false
      if(episodeBodyReady(e)){
        openingRequest.current?.abort()
        openingRequest.current=null
        setOpening(null)
        setEditingLocked(false)
        install(e)
        return true
      }
      openingRequest.current?.abort()
      const controller=new AbortController();openingRequest.current=controller
      const snapshot=current.current
      setOpening(e.number);setEditingLocked(true);setError('')
      try{
        const loaded=await loadBody(e,controller.signal)
        if(controller.signal.aborted)return false
        setEpisodes(rows=>rows.map(row=>row.number===loaded.number?loaded:row))
        if(current.current!==snapshot||pending.current||waiting.current)return false
        install(loaded)
        return true
      }catch(err:unknown){
        if(!controller.signal.aborted)fail(err,'회차 본문을 불러오지 못했어요.')
        return false
      }finally{
        if(openingRequest.current===controller){openingRequest.current=null;setOpening(null);setEditingLocked(false)}
      }
    },
    addImage:(file:File,start:number,end:number)=>run(async signal=>{
      if(!active||active.inherited)throw new Error('편집 가능한 내 회차를 선택해 주세요.')
      const sent=current.current
      const from=Math.max(0,Math.min(start,sent.body.length));const to=Math.max(from,Math.min(end,sent.body.length))
      if(sent.body.length-(to-from)+50>40000)throw new Error('이미지 참조를 넣을 공간이 부족해요. 원고를 40,000자 이내로 줄여 주세요.')
      const item=await media.upload({kind:'episode',workId:id,number:active.number},file,undefined,signal)
      if(signal.aborted)return
      resetOrder()
      put({...current.current,body:sent.body.slice(0,from)+`\n\n${imageMarker(item.id)}\n\n`+sent.body.slice(to)})
      setNotice('이미지를 서버에 업로드했어요. 본문 참조는 초안·버전 저장 후 유지돼요. 참조를 지워도 과거 저장본의 이미지는 보존돼요.')
    }),
    cancel:()=>{pending.current?.abort();waiting.current?.abort();pending.current=null;setFailedDraft(current.current);setSaving(false);setBusy(false);setEditingLocked(false);setError('요청을 취소했어요. 서버에서 이미 처리했을 수 있어요. 원고를 복사해 보관하고 다시 불러오기로 확인해 주세요.')},
    create:(title:string)=>{if(!mayLeave())return Promise.resolve(false);return run(async signal=>{const e=await api.createEpisode(id,title,signal);if(!signal.aborted){merge(e);install(e);setNotice('비공개 회차를 만들었어요.')}})},
    refresh,
    reload:()=>mayLeave()?refresh():Promise.resolve(false),
    restore:(versionId:string)=>{if(!mayLeave())return Promise.resolve(false);return run(async signal=>{if(!active)return;if(!episodeBodyReady(active))throw new Error(EPISODE_NOT_LOADED);const e=await api.restoreEpisode(id,active.number,current.current.revision,versionId,signal);if(!signal.aborted){merge(e);install(e);setNotice('선택한 원고를 새 버전으로 복원했어요. 발행본은 그대로예요.')}})},
    publish:(versionId:string,rights:boolean)=>publishVersion(versionId,rights,'선택한 저장 버전을 공개했어요.'),
    revertCheckpoint:(versionId:string,rights:boolean)=>publishVersion(versionId,rights,'선택한 체크포인트로 되돌렸어요. 작업 초안과 체크포인트 이력은 그대로예요.'),
  }
}
