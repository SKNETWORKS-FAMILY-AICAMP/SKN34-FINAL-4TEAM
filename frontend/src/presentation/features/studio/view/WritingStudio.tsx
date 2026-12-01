import { StoryPlanPanel } from '../../plans/view/StoryPlanWorkspace'
import { useStoryPlanViewModel } from '../../../shared/plans/useStoryPlanViewModel'
import { useWritingPlanNavigation } from '../viewmodel/useWritingPlanNavigation'
import { Suspense,useEffect,useEffectEvent,useId,useRef,useState,type ReactNode } from 'react'
import { useLocation,useNavigate,useSearchParams } from 'react-router'
import { useWritingViewModel } from '../viewmodel/useWritingViewModel'
import { appContainer } from '../../../../app/appContainer'
import type { EpisodeUseCase } from '../../../../domain/usecases/EpisodeUseCase'
import { useAsyncData } from '../../../shared/useAsyncData'
import { useOperatorViewOnly } from '../viewmodel/useOperatorViewOnly'
import { useSerialLock } from '../../../shared/useSerialLock'
import { SERIAL_LOCK_NOTICE, serialEpisodeLocked, serialNewEpisodeLocked } from '../../../../domain/entities/aiSerial'
import { savedVersionLabel,publicationActionLabel,type WritingEpisode } from '../../../../domain/entities/content'
import { useVersionComparisonViewModel } from '../viewmodel/useVersionComparisonViewModel'
import './writing.css'
// 오류 상자(.ep-alert)는 작품 관리 화면과 같은 공용 모양을 쓴다.
import '../../../shared/episode.css'
import { Go } from '../../../shared/Go'
import { McpChangeBanner } from '../../../shared/McpChangeBanner'
import { useMcpChangeWatch } from '../../../shared/useMcpChangeWatch'
import { useScreenId } from '../../../shared/screenIds'
import { useDocumentTitle } from '../../../shared/useDocumentTitle'
import { requestLeave } from '../../../shared/events'
import {ManuscriptBody} from '../../../shared/media/MediaPanel'
import { ManuscriptExportPanel } from './ManuscriptExportPanel'
import { EpisodeImagePanel } from './EpisodeImagePanel'
import { EpisodeWorldBasisControl } from './EpisodeWorldBasisPanel'
import { Sheet } from '../../../shared/Sheet'
import { BackChev,ComposeIcon,FoldIcon,MoreIcon,MoreVerticalIcon,SparkIcon } from '../../../shared/icons'
import { PopMenu } from '../../../shared/PopMenu'
import { ScreenTour, type TourStep } from '../../../shared/tour/ScreenTour'
import { useTheme } from '../../../shared/shell/useTheme'
import { uiActions } from '../../../shared/ui/uiSlice'
import { sessionActions } from '../../../shared/session/sessionSlice'
import { useAppDispatch,useAppSelector } from '../../../../app/store'
import { writingStatus } from '../../../../domain/entities/writingStatus'
import { BODY_MAX,bodyLength,publishBlocker,publishHint } from '../../../../domain/entities/manuscriptLength'
import { VersionComparison } from './VersionComparison'
import { SettingHistoryPanel } from './SettingHistoryPanel'
import { CheckpointPanel } from './CheckpointPanel'
import { PublicationSchedulePanel } from './PublicationSchedulePanel'
import { versionGraphRows } from '../../../../domain/entities/versionGraph'
import { SimulationStage } from '../../../shared/chat/SimulationStage'
import { ProposalStage } from '../../../shared/chat/ProposalStage'
import { useProposalStageViewModel } from '../../../shared/chat/useProposalStageViewModel'
import { useLinkedWorld, useWorldMissing } from '../../../shared/chat/useSimulationSetupViewModel'
import { useSimulationStageViewModel } from '../../../shared/chat/useSimulationStageViewModel'
import { useWritingChatViewModel } from '../../../shared/chat/useWritingChatViewModel'
import { keepFiles } from '../../../shared/chat/keepFiles'
import { WritingChat } from '../../../shared/chat/WritingChat'
import { chatBasis, chatPage, selectionNote } from '../../../../domain/entities/writingChat'
import { VersionGraph } from './VersionGraph'
import { LazyManuscriptEditor } from './LazyManuscriptEditor'
import type { ManuscriptEditorHandle } from './ManuscriptEditor'
import { ResizeSeparator } from './ResizeSeparator'
import { StudioBookDetail, StudioBookList, StudioBookNote, StudioMenu } from './StudioWorldBook'
import { useStudioWorldBookViewModel } from '../viewmodel/useStudioWorldBookViewModel'
import './version-panels.css'

// AI 채팅 빈 상태의 추천 칩. 누르면 입력창에 글만 채운다.
const chatSuggestions=['다음 장면 아이디어','이 회차 요약','문장 다듬기']

// 사용법 투어(#971)의 화면 투어(첫 진입 1회, 사용법 버튼도 이것): 쓰는 순서대로. 열린 회차가 없거나 잠긴(원작 기준·AI 자율 연재·운영자 열람) 화면에서는 쓸 수 없는 단계의 대상(data-tour)이 그려지지 않아 단계에서 빠진다.
const tour:TourStep[]=[
  {target:'studio-rail',title:'왼쪽 메뉴',text:'회차 목록과 이 소설에 연결한 세계관의 설정집을 오가며 볼 수 있고, 설정집은 읽기만 해서 쓰던 원고는 그대로 있어요.'},
  {target:'studio-episodes',title:'회차 목록',text:'왼쪽 목록에서 쓸 회차를 골라요. 위의 새 회차 버튼으로 다음 회차를 만들고, 회차마다 ⋮ 메뉴에서 회차 설정·체크포인트·발행 이력을 열어요.'},
  {target:'studio-editor',title:'원고',text:'제목과 본문을 여기서 써요. 입력을 멈추면 2초 뒤 초안만 저장돼요.'},
  {target:'studio-chat',title:'AI 채팅',text:'AI의 제안은 내가 승인해야 원고에 들어가요.'},
  {target:'studio-publish',title:'버전 · 공개',text:'저장한 버전은 독자에게 보이지 않고, 공개해야 보여요. AI 채팅과 버전 · 공개 창은 처음 열 때 안내가 한 번 더 나와요.'},
]

// 패널별 사용법 투어(#971): AI 채팅·버전 · 공개 시트가 처음 열릴 때(화면 투어 다음) 한 번 그 안의 우리만의 기능을 짚는다. 탭 메뉴가 없어 사용법 버튼은 위 화면 투어를 열고, 시트의 대상(data-tour="studio-versions-…")은 시트 안에 있다.
// 채팅 안의 대상은 공용 채팅 컴포넌트(chat-…)의 앵커다. 시뮬레이션 칩은 빈 대화에서만, 복원·공개 버튼은 저장 버전을 고른 뒤에만 그려져 그때는 그 단계가 빠진다.
const panelTours:Record<string,TourStep[]>={
  chat:[
    {target:'chat-suggest',title:'시뮬레이션 요청',text:"칩을 누르면 예시 문장이 입력칸에 채워져요(보내지는 않아요). 'IF 시뮬레이션'과 '흐름 시뮬레이션'은 세계관이 연결된 작품에서 인물 카드로 장면을 시뮬레이션하고, 결과 카드의 '무대 열기'로 가운데 무대에서 봐요."},
    {target:'chat-composer',title:'요청 → 제안 → 승인',text:"요청을 적어 보내면 AI가 제안을 만들어요. 제안은 '초안에 반영'을 눌러 승인해야 작업 중인 초안에 들어가고, 반영해도 발행되지 않아요."},
  ],
  versions:[
    {target:'studio-versions-pick',title:'저장 버전 고르기',text:"검토할 저장 버전을 고르면 본문을 미리 볼 수 있고, 그 아래에 복원과 공개 버튼이 나와요. 저장 버전은 상단의 '버전 저장'으로 남겨요."},
    {target:'studio-versions-restore',title:'복원',text:"'선택 버전을 새 버전으로 복원'은 고른 저장 버전을 새 버전으로 되살려요."},
    {target:'studio-versions-publish',title:'공개',text:"'이 저장 원고를 공개할 권리가 있음을 확인합니다'에 체크한 뒤 '선택한 저장 버전 공개'를 눌러요. 공개하려면 본문이 5,000자 이상이어야 해요."},
  ],
}

/** 회차 설정 시트의 의미 묶음: 묶음 사이는 넉넉히, 묶음 안은 촘촘히(스타일은 writing.css). */
function Group({title,className,children}:{title:string;className?:string;children:ReactNode}){
  const titleId=useId()
  return <section className={className?`writing-group ${className}`:'writing-group'} aria-labelledby={titleId}><h3 id={titleId} className="writing-group-title">{title}</h3>{children}</section>
}

/** episode는 주소의 ?ep=n이다. 없는 번호면 회차 목록에서 직접 고른다. */
export function WritingStudio({id,episode}:{id:string;episode?:number}) {
  useScreenId('U13')
  useDocumentTitle('집필실')
  const plans=useStoryPlanViewModel(id,false,undefined,true)
  const vm=useWritingViewModel(id,undefined,undefined,episode,plans.confirmLeave)
  // 운영자가 남의 작품을 열면 열람 전용이다(2026-11-23). ponytail: 기본 집필 화면의 쓰기만 막고, 플롯·시뮬레이션·세계관 패널의 쓰기는 서버 거절 메시지로 둔다.
  const {viewOnly,notice:ownerNotice,retry:retryOwner}=useOperatorViewOnly(id)
  const worldLink=useLinkedWorld(id)
  const worldMissing=useWorldMissing(id,worldLink.data).data===true
  // AI 자율 집필 중에는 작가가 1화만 쓴다(계약 'AI 자율 집필 = 집필 방식'): 서버가 2화부터의 수정을 409 SERIAL_LOCKED로 막으므로 화면도 미리 읽기 전용으로 두고 안내한다. 켜짐 여부를 읽지 못하면 잠그지 않고 서버가 판정한다.
  const serialOn=useSerialLock(id).locked
  const frozen=serialEpisodeLocked(serialOn,vm.active?.number)
  // 저장·발행·삭제·복원처럼 열린 회차의 원고를 바꾸는 버튼은 요청 중이거나 그 회차가 잠겨 있으면 잠근다. 새 회차는 회차가 하나라도 있으면 잠근다(1화 만들기만 열린다).
  const noWrite=vm.busy||frozen
  const newLocked=serialNewEpisodeLocked(serialOn,vm.episodes.length)
  // 열린 회차의 원고를 쓰고 저장·공개할 수 있는 상태(원작 기준·AI 자율 연재 잠금·운영자 열람이 아님). 사용법 투어가 이때만 쓰기 단계를 안내한다.
  const writable=!!vm.active&&!vm.active.inherited&&!viewOnly&&!frozen
  const lockNote=frozen&&<p className="ep-alert ep-changed" role="status">{SERIAL_LOCK_NOTICE}</p>
  // AI·외부 도구(MCP)가 이 작품을 바꾸면 알림 신호로 알아차려 다시 읽는다. 저장하지 않은 원고가 있으면 덮지 않고 배너로 알린다(#553).
  const mcp=useMcpChangeWatch({targetType:'work',targetId:id,dirty:vm.dirty,reload:vm.refresh})
  useWritingPlanNavigation(vm.mayLeave,vm.dirty||plans.dirty,vm.busy||vm.saving||plans.busy)
  const editor=useRef<ManuscriptEditorHandle>(null)
  const main=useRef<HTMLElement>(null)
  // 재시도를 누르면 버튼이 있던 오류 상자가 사라지므로, 눌렀을 때만 남아 있는 상단 저장 상태 줄이 초점을 이어받는다.
  const statusLine=useRef<HTMLSpanElement>(null)
  // 좁은 화면(900px 이하)은 문서가 스크롤하고 상단 바가 화면 위에 붙어 있다. 버튼이 줄바꿈되면 높이가 달라지므로,
  // 본문 툴바가 그 바로 아래에 붙도록 실제 높이를 CSS 변수로 알린다(쓰는 곳은 writing.css의 --writing-toolbar-top).
  const bar=useRef<HTMLElement>(null)
  useEffect(()=>{
    const el=bar.current
    if(!el||typeof ResizeObserver!=='function')return
    const watch=new ResizeObserver(()=>el.parentElement?.style.setProperty('--writing-bar-height',`${el.offsetHeight}px`))
    watch.observe(el)
    return ()=>watch.disconnect()
  },[])
  const settingsButton=useRef<HTMLButtonElement>(null)
  const [settingsOpen,setSettingsOpen]=useState(false)
  const openSettings=()=>{vm.clearNotice();setSettingsOpen(true)}
  // 삭제한 회차·초안의 버튼은 사라지거나 잠기므로 확정된 뒤에만 초점을 main으로 옮긴다.
  // 설정 시트가 닫히며 열었던 버튼으로 초점을 돌리는 정리가 먼저 끝나야 하므로 효과에서 옮긴다.
  const [focusMain,setFocusMain]=useState(0)
  useEffect(()=>{if(focusMain)main.current?.focus()},[focusMain])
  const settled=(removed:boolean)=>{if(removed){setSettingsOpen(false);setFocusMain(n=>n+1)}}
  const orderLookup=vm.orderLookup
  const looking=orderLookup?.status==='loading'
  const listId=useId()
  const menuId=useId()
  // 주소의 ?ep=n이나 삭제로 활성 회차가 바뀌어도 목록에서 그 항목이 보이게 한다. 목록 상자 안에서만 옮긴다(좁은 화면의 가로 띠, 데스크톱 레일의 세로 목록) — 문서 스크롤은 건드리지 않는다.
  const list=useRef<HTMLElement>(null)
  const activeNumber=vm.active?.number
  useEffect(()=>{
    const frame=list.current
    const row=frame?.querySelector('.writing-episode.on')
    if(!frame||!row)return
    const around=frame.getBoundingClientRect(),at=row.getBoundingClientRect()
    if(at.left<around.left||at.right>around.right)frame.scrollLeft+=at.left-around.left-12
    if(at.top<around.top||at.bottom>around.bottom)frame.scrollTop+=at.top-around.top-12
  },[activeNumber,vm.ready])
  // 활성 회차가 바뀌면(목록 선택·새 회차·삭제·다시 읽기) 주소의 ?ep=n도 따라가, 새로 고침이 작가가 보던 회차로 열리게 한다(처음 연 회차는 건드리지 않고 기록은 쌓지 않는다).
  const [,setQuery]=useSearchParams()
  const shown=useRef<number>(undefined)
  const followUrl=useEffectEvent((n:number)=>setQuery(q=>{const next=new URLSearchParams(q);next.set('ep',String(n));return next},{replace:true}))
  useEffect(()=>{
    if(activeNumber===undefined)return
    if((shown.current!==undefined&&shown.current!==activeNumber)||(episode!==undefined&&episode!==activeNumber))followUrl(activeNumber)
    shown.current=activeNumber
  },[activeNumber])
  // 왼쪽 레일에서 회차 목록이 차지하는 높이 비율(%). 화면 로컬 값이라 새로 열면 처음으로 돌아온다.
  const [split,setSplit]=useState(50)
  const {dark,toggle:toggleTheme}=useTheme()
  const dispatch=useAppDispatch()
  // 로그인이 풀린 오류의 '로그인' 링크: 로그인 뒤 홈이 아니라 쓰던 회차(?ep=n 포함)로 돌아오게 현재 주소를 넘긴다(댓글·작품 화면과 같은 방식).
  const {pathname,search,key:locationKey}=useLocation()
  const navigate=useNavigate()
  const requireLogin=()=>{dispatch(sessionActions.requireLogin({next:pathname+search,msg:'로그인하면 쓰던 회차로 돌아와요. 저장하지 않은 입력은 먼저 복사해 두세요.',role:'user'}))}
  // 상단 '뒤로': 앱 안에 이전 화면이 있으면 그리로(서재든 작품 관리든 온 곳), 없으면(주소를 직접 연 첫 항목) 이 작품의 관리 화면으로 간다.
  // 이전 화면으로 갈 때의 저장 확인은 되돌아가기 보호(useWritingPlanNavigation의 popstate)가 맡으므로 여기서 묻지 않는다(묻으면 두 번 뜬다). 첫 항목으로의 이동은 링크 클릭이 아니라 그 보호가 못 잡아 직접 확인한다.
  const goBack=()=>{
    if(locationKey!=='default'){navigate(-1);return}
    if(requestLeave())navigate(`/content?work=${encodeURIComponent(id)}`)
  }
  const showSid=useAppSelector(s=>s.ui.showSid)
  const dev=import.meta.env.DEV
  // 고급 패널은 숨겨도 마운트를 유지해 계획 입력과 원고를 함께 보존한다.
  const [mode,setMode]=useState<'basic'|'advanced'>('basic')
  // 채팅이 본문 폭을 줄이지 않게, 창이 1200px 이하면 접은 채로 시작한다(세계관 작업실의 기본값과 같은 방식).
  const api=appContainer.resolve<EpisodeUseCase>('episodeUseCase')
  const mockup=import.meta.env.MODE==='mockup'
  const settings=useAsyncData((signal)=>mockup?Promise.resolve(null):api.workSettings(id,signal),[id,api,mockup])
  const [chatOverride,setChatOpen]=useState<boolean|null>(null)
  const [wide]=useState(()=>!window.matchMedia?.('(max-width: 1200px)').matches)
  const chatOpen=chatOverride??(wide&&(mockup||settings.isError||settings.data?.current.writingMode===null||settings.data?.current.writingMode==='assisted'))
  // 접기·열기 버튼은 한 번에 하나만 마운트되므로 ref 하나를 함께 쓴다. 누르면 그 버튼이 사라지니 새로 보이는 버튼으로 초점을 옮긴다(처음 렌더링에서는 옮기지 않는다).
  const chatToggle=useRef<HTMLButtonElement>(null)
  const wasChatOpen=useRef(chatOpen)
  useEffect(()=>{
    if(chatOverride!==null&&wasChatOpen.current!==chatOpen)chatToggle.current?.focus()
    wasChatOpen.current=chatOpen
  },[chatOpen,chatOverride])
  const [selection,setSelection]=useState({episode:0,id:''})
  const [rights,setRights]=useState(false)
  const [versionsOpen,setVersionsOpen]=useState(false)
  // 회차 항목의 ⋮ → 발행 이력은 그 회차의 이력만 보여 준다(null이면 전체).
  const [historyEpisode,setHistoryEpisode]=useState<number|null>(null)
  const [historyView,setHistoryView]=useState<'versions'|'compare'|'settings'|'publication'|'schedule'>('versions')
  const active=vm.active
  // 집필 AI 채팅 상태는 채팅 패널과 시뮬레이션 무대가 함께 쓰므로 여기서 만들어 둘에 내려 준다(채팅을 접어도 진행 중인 장면이 끊기지 않는다).
  // 근거는 열린 회차가 발행돼 있으면 그 회차, 아니면 가장 뒤의 발행 회차다. 데모(mockup)는 잠긴다.
  // 새 메시지마다 작가가 지금 보는 화면을 싣는다(#554): 열린 회차, 편집기에서 고른 글, 저장하지 않은 원고(dirty일 때만, 10,000자까지).
  const getPage=()=>chatPage({path:pathname+search,kind:'studio',episode:active?.number,selection:editor.current?.selectedText(),unsaved:vm.dirty?{title:vm.draft.title,body:vm.draft.body}:undefined})
  // 승인한 계획 저장(계획 수정·Content 계획 도구)은 계획 패널과 시작 양식이 다시 읽고, 회차 초안은 다시 읽지 않는다(#637).
  // 편집기 선택은 초점을 잃어도 실리므로 보내기 전에 채팅에 보인다(#636). 문구만 두어 글자 수가 바뀔 때만 다시 그린다.
  const [sendNote,setSendNote]=useState('')
  const chat=useWritingChatViewModel(id,chatBasis(vm.episodes,active?.number),vm.aiApplied,undefined,getPage,plans.reloadAfterAi)
  const stage=useSimulationStageViewModel(chat)
  // 집필 AI 제안(원고 반영 승인·계획 수정안)은 편집기 자리에 지금 초안과 나란히 연다(#909). 반영 회차가 열린 회차와 다르면 본문을 대신 비교하지 않는다.
  // 작가가 편집기에 쓰는 중이면 저절로 열지 않는다(편집기를 가리면 초점과 입력을 잃는다). 채팅의 링크로는 연다.
  const editorArea=useRef<HTMLDivElement>(null)
  const proposal=useProposalStageViewModel(chat,active?{number:active.number,body:vm.draft.body}:null,()=>!editorArea.current?.contains(document.activeElement))
  // 왼쪽 메뉴의 설정집 보기(#986): 연결된 세계관의 설정 카드를 읽기만 한다. 상세는 가운데 원고 자리를 차지하되 편집기는 숨기기만 한다. 소설의 마지막 회차는 지금 읽은 회차 목록에서 구한다.
  // 가운데에는 하나만 보인다: 무대 > 제안 화면 > 설정 상세 > 편집기 순으로 먼저 보이고, 사용자가 직접 열 때는 마지막에 연 쪽이 이긴다(카드를 열면 무대·제안 화면을 닫는다).
  const book=useStudioWorldBookViewModel({link:worldLink,episodeLimit:vm.ready?Math.max(0,...vm.episodes.map(e=>e.number)):undefined,onOpenCard:()=>{stage.hide();proposal.hide()}})
  const [setupVersion,setSetupVersion]=useState(0)
  const [stageVisited,setStageVisited]=useState(false)
  useEffect(()=>{if(stage.open)setStageVisited(true)},[stage.open])
  const planPanel=useRef<HTMLElement>(null)
  const [planFocus,setPlanFocus]=useState(0)
  useEffect(()=>{if(planFocus)planPanel.current?.focus()},[planFocus])
  const openPlans=()=>{setMode('advanced');setPlanFocus(n=>n+1)}
  const startBlocker=plans.startBlocker||(vm.dirty||vm.busy||vm.saving?'원고 저장이 끝난 뒤 시작해 주세요. 저장 실패가 있으면 원고를 먼저 저장해 주세요.':'')
  // 사용자가 무대를 열었을 때만 무대 제목으로 초점을 옮기고(저절로 열린 무대는 초점을 빼앗지 않는다), 닫으면 버튼으로 돌려준다.
  const stageButton=useRef<HTMLButtonElement>(null)
  const stageHeading=useRef<HTMLHeadingElement>(null)
  const [stageFocus,setStageFocus]=useState(0)
  useEffect(()=>{if(stageFocus)stageHeading.current?.focus()},[stageFocus])
  const openStage=(form=false)=>{book.closeCard();setSetupVersion(n=>n+1);proposal.hide();stage.show(form);setStageFocus(n=>n+1)}
  const closeStage=()=>{stage.hide();stageButton.current?.focus()}
  // 제안 화면도 사용자가 열 때만 제목으로 초점을 옮기고(저절로 열린 화면은 빼앗지 않는다), 닫으면 연 링크로 돌려준다(링크가 사라졌거나 저절로 열렸으면 본문 영역으로).
  // 무대가 열려 있으면 무대가 먼저다(채팅의 링크를 누르면 무대를 닫고 연다). 운영자 열람 모드는 채팅이 없어 승인할 수 없다.
  const proposalHeading=useRef<HTMLHeadingElement>(null)
  const proposalOpener=useRef<HTMLElement|null>(null)
  const [proposalFocus,setProposalFocus]=useState(0)
  useEffect(()=>{if(proposalFocus)proposalHeading.current?.focus()},[proposalFocus])
  const showProposal=proposal.open&&!stage.open&&!viewOnly
  const openProposal=(opener?:HTMLElement)=>{proposalOpener.current=opener??null;book.closeCard();stage.hide();proposal.show();setProposalFocus(n=>n+1)}
  const closeProposal=()=>{proposal.hide();const back=proposalOpener.current;(back?.isConnected?back:main.current)?.focus()}
  const historyLabel={
    versions:'원고 저장본 · 공개',
    compare:active?`${active.number}화 원고 버전 비교`:'원고 버전 비교',
    settings:'설정 버전 이력',
    publication:historyEpisode===null?'발행 이력':`${historyEpisode}화 발행 이력`,
    schedule:'예약 발행',
  }[historyView]
  const comparison=useVersionComparisonViewModel(active?.versions??[],versionsOpen&&active?`${id}:${active.number}`:'')
  const selected=active?.number===selection.episode?active.versions.find(v=>v.id===selection.id):undefined
  // 편집이 잠긴 회차의 그래프 노드는 기존 버전 시트를 열고 그 버전을 선택해 둔다(비교·복원·공개는 시트의 기존 기능).
  const openVersion=(versionId:string)=>{if(!active)return;setSelection({episode:active.number,id:versionId});setRights(false);setHistoryView('versions');setVersionsOpen(true)}
  // 그래프의 저장 버전 노드(#730): 편집할 수 있는 회차면 시트 없이 그 버전을 작업 초안에 불러온다(새 버전은 만들지 않고 자동 저장이 초안으로 저장한다, 남기려면 버전 저장).
  // 시트의 '복원' 버튼과 같은 잠금(원작 기준·AI 자율 연재·운영자 열람)에서는 본문을 바꾸지 않고 위 시트로 미리보기만 보인다. 요청 중에는 그래프 노드 자체가 잠겨(disabled) 이 함수가 불리지 않는다.
  const pickVersion=(versionId:string)=>{if(active?.inherited||noWrite||viewOnly)openVersion(versionId);else vm.loadVersion(versionId)}
  // 항목의 ⋮ 메뉴가 고른 회차를 먼저 선택한다(저장하지 않은 입력을 버리지 않으면 false). 이미 선택된 회차는 다시 고르지 않는다.
  const pick=(e:WritingEpisode)=>{if(active?.number===e.number)return Promise.resolve(true);return Promise.resolve(vm.select(e)).then(ok=>{if(!ok)return false;setSelection({episode:0,id:''});setRights(false);return true})}
  // 승인을 기다리는 장면·제안의 반영 회차(서버가 알려 준 값)가 열린 회차와 다르면 편집기를 그 회차로 연다. 새로 고친 뒤 주소의 ?ep=n이 다른 회차여도 승인 문구와 편집기가 같은 회차를 가리킨다.
  // 승인 회차가 새로 오거나 목록이 준비될 때만 맞추므로 그 뒤 작가가 고른 회차는 되돌리지 않는다. 장면 대기(#364)는 턴마다 요청 중(null)을 거쳐 같은 회차로 돌아오므로
  // 같은 대화의 같은 반영 회차는 한 번만 맞춘다(턴이 끝날 때마다 편집기가 끌려오지 않는다).
  const approvalEpisode=chat.approvalEpisode
  const aligned=useRef('')
  const openApproval=useEffectEvent((target:number)=>{const e=vm.episodes.find(x=>x.number===target);if(e)pick(e)})
  useEffect(()=>{
    const key=`${chat.threadId}:${approvalEpisode}`
    if(approvalEpisode&&vm.ready&&aligned.current!==key){aligned.current=key;openApproval(approvalEpisode)}
  },[approvalEpisode,vm.ready,chat.threadId])
  const deleteActive=async()=>settled(await vm.deleteEpisode())
  const openProposalEpisode=(target:number)=>{const e=vm.episodes.find(x=>x.number===target);if(e)pick(e)}
  // 다른 회차의 삭제는 그 회차가 활성 회차가 된 다음 렌더에서 시작한다(삭제는 렌더 시점의 활성 회차를 지운다).
  const [deleting,setDeleting]=useState(0)
  const deleteWhenSelected=useEffectEvent(()=>void deleteActive())
  useEffect(()=>{if(deleting&&active?.number===deleting){setDeleting(0);deleteWhenSelected()}},[deleting,active?.number])
  const canRetry=!!active&&!active.inherited&&vm.dirty
  const status=writingStatus({ready:vm.ready,busy:vm.busy,error:vm.error,dirty:vm.dirty,active:!!active,hasDraft:active?.hasDraft!==false,inherited:active?.inherited??false,saving:vm.saving,saveError:vm.saveError,savedAt:active?.updatedAt,version:active?.versions.length})
  const openVersions=()=>{setRights(false);setHistoryView('versions');setVersionsOpen(true)}
  const openSettingHistory=()=>{setHistoryView('settings');setVersionsOpen(true)}
  const openPublication=(episode:number|null=null)=>{setHistoryEpisode(episode);setHistoryView('publication');setVersionsOpen(true);void vm.loadPublicationHistory()}
  // 사용법 투어의 지금 패널: 시트가 열려 있으면 원고 저장본 · 공개 보기일 때만 시트 투어(설정 버전 이력·발행 이력 같은 다른 보기는 투어 없음, 시트 안에서 그 보기로 옮기면 그때 뜬다), 시트가 닫혀 있으면 열린 AI 채팅.
  const tourPanel=versionsOpen?(historyView==='versions'?'versions':undefined):chatOpen?'chat':undefined
  const events=vm.publicationHistory?.filter(ev=>historyEpisode===null||ev.episode===historyEpisode)
  const lengthReason=selected&&!active?.inherited?publishBlocker(selected.body):''
  return <div className="calm rd studio writing-studio">
    {/* 상단 바: 왼쪽은 어디서 무엇을 하는지(돌아가기·제목·저장 상태), 오른쪽은 자주 쓰는 네 가지(모드·버전 저장·버전 공개·더보기)와 사용법 버튼만 둔다. */}
    <header ref={bar} className="sbar">
      <div className="writing-bar">
        <button type="button" className="back rback" onClick={goBack}><BackChev />뒤로</button>
        <h1 className="t">집필실</h1>
        {/* 완료 안내는 늘 있는 이 줄에 이어 적는다: 알림 문단이 생기고 사라지며 아래 3단을 밀지 않고, 스크린리더도 저장 상태와 함께 한 번만 읽는다. */}
        <span ref={statusLine} tabIndex={-1} className="st" role="status" aria-live="polite">{status}{vm.notice&&<span className="writing-notice"> · {vm.notice}</span>}</span>
      </div>
      <div className="writing-bar writing-bar-end">
        {/* vm.error는 저장 실패·취소 문구에도 쓰여 ready에 넣지 않는다: 작업 중 버튼이 잠기고, 오류가 지워질 때 투어가 도중에 시작된다. 불러오기에 실패하면 대상이 없어 시작하지 않는다. */}
        <ScreenTour screen="studio" steps={tour} tabs={panelTours} tab={tourPanel} panel ready={vm.ready&&!viewOnly&&!settings.isLoading} className="tbtn"/>
        <div className="svw writing-mode" role="group" aria-label="집필 모드">
          <button type="button" className={mode==='basic'?'on':''} aria-pressed={mode==='basic'} onClick={()=>setMode('basic')}>기본</button>
          <button type="button" className={mode==='advanced'?'on':''} aria-pressed={mode==='advanced'} onClick={()=>setMode('advanced')}>고급</button>
        </div>
        {/* 인물 시뮬레이션 무대는 편집기를 대신해 중앙에 열린다. 누르면 요청 입력(시작 양식)이, 진행 중이거나 답을 기다리는 장면이 있으면 그 장면이 보인다(끝난 장면은 채팅의 '무대 열기'로 본다). */}
        <button ref={stageButton} type="button" className="tbtn" aria-pressed={stage.open} disabled={!vm.ready||!active||viewOnly} onClick={()=>stage.open?closeStage():openStage(true)}>시뮬레이션</button>
        <button className="tbtn" disabled={noWrite||!active||active.inherited||viewOnly} onClick={()=>void vm.save()}>버전 저장</button>
        <button className="tbtn pri" data-tour={writable?'studio-publish':undefined} disabled={vm.busy||!active} onClick={openVersions}>버전 · 공개</button>
        <PopMenu className="writing-more" label="더보기" icon={<MoreIcon />}>
          <button type="button" role="menuitem" onClick={openPlans}>플롯</button>
          {worldLink.isError
            ? <button type="button" role="menuitem" onClick={worldLink.retry}>세계관 조회 실패 · 다시 시도</button>
            : worldLink.data&&<Go to={`/worldstudio/${encodeURIComponent(worldLink.data)}`} role="menuitem">연결된 세계관 보기</Go>}
          {worldLink.isLoading&&<p id="writing-world-loading" role="status" className="pop-menu-note">연결된 세계관을 확인하고 있어요…</p>}
          <button type="button" role="menuitem" disabled={vm.busy} onClick={()=>void vm.reload()}>다시 불러오기</button>
          <button type="button" role="menuitem" disabled={vm.busy||!vm.ready} onClick={openSettingHistory}>설정 버전 이력</button>
          <button type="button" role="menuitem" disabled={vm.historyLoading} onClick={()=>openPublication()}>발행 이력</button>
          <hr />
          <button type="button" role="menuitem" onClick={toggleTheme}>{dark?'라이트 모드':'다크 모드'}</button>
          {dev&&<button type="button" role="menuitem" onClick={()=>dispatch(uiActions.toggleSid())}>화면 ID {showSid?'끄기':'켜기'}</button>}
        </PopMenu>
      </div>
    </header>
    {lockNote}
    <McpChangeBanner {...mcp} />
    {ownerNotice==='others'&&<div className="ep-alert" role="status">운영자 열람 모드 · 다른 작가의 작품이라 수정할 수 없어요.</div>}
    {ownerNotice==='failed'&&<div className="ep-alert" role="status">작품 소유자를 확인하지 못해 열람 모드로 열었어요.<button type="button" className="btn sm" onClick={retryOwner}>다시 시도</button></div>}
    {/* 다시 시도할 입력이 있으면 복사 안내 대신 재시도 버튼을 둔다. 재시도는 버전이 아니라 초안만 저장하므로 버튼 이름에 대상을 적는다. 버튼과 로그인 링크는 한 묶음이다. */}
    {vm.error&&<div className="ep-alert" role="alert">{vm.error} {active&&!canRetry&&'저장되지 않은 원고는 복사해 보관한 뒤 다시 불러올 수 있어요.'}{(canRetry||vm.expired)&&<span className="ep-alert-actions">{canRetry&&<button type="button" className="btn sm" disabled={vm.busy} onClick={()=>{vm.retrySave();statusLine.current?.focus()}}>초안 저장 다시 시도</button>}{vm.expired&&<Go to="/login" className="btn sm" onClick={requireLogin}>로그인</Go>}</span>}</div>}
    {settings.isError&&vm.ready&&!vm.error&&<div className="ep-alert" role="status">집필 방식을 불러오지 못했어요.<button type="button" className="btn sm" onClick={settings.retry}>다시 불러오기</button></div>}
    <main ref={main} id="main" tabIndex={-1} className="studio-workspace">{!vm.ready?<p className="writing-message">회차를 불러오고 있어요…</p>:vm.error&&!active&&!vm.episodes.length?null:<>
    <div className={`sgrid writing-grid${mode==='advanced'?' writing-with-plans':''}`}>
      <div className="writing-side">
      <StudioMenu book={book}/>
      <div className="writing-rail" data-tour="studio-episodes" hidden={book.view==='book'}>
        <div className="writing-rail-head">
          <h2>회차</h2>
          {/* 서버가 빈 제목을 거부하므로(UseCase·@NotBlank) 제목 없이 만들 때는 기본 제목을 넘긴다. 제목은 편집기 첫 줄에서 바꾼다. */}
          <button type="button" className="writing-icon-btn" aria-label="새 회차" title={newLocked?SERIAL_LOCK_NOTICE:'새 회차'} disabled={vm.busy||newLocked||viewOnly} onClick={async()=>{if(await vm.create('새 회차')){setRights(false);setSelection({episode:0,id:''})}}}><ComposeIcon /></button>
        </div>
        <StudioBookNote book={book} workId={id} viewOnly={viewOnly}/>
        <div className="writing-rail-split">
          <nav ref={list} id={listId} className="seps writing-episodes" aria-label="회차 목록" style={active?{flexBasis:`${split}%`}:undefined}>
            {vm.episodes.map(e=>{
              const on=active?.number===e.number
              const blocker=vm.deleteBlockerOf(e)
              const reason=`${menuId}-${e.number}`
              return <div className="writing-episode-row" key={e.number}>
                <button className={`writing-episode ${on?'on':''}`} aria-pressed={on} disabled={vm.busy} onClick={()=>void pick(e)}>
                  <strong>{e.number}화 · {e.draft.title}</strong><small>{e.inherited?'원작 기준 · 읽기 전용':e.publishedVersionId?'발행본 있음 · 초안 별도':e.publicationStatus==='suspended'?'공개 중단':'비공개 초안'}</small>
                </button>
                {/* 항목마다 그 회차를 대상으로 하는 메뉴. 회차를 먼저 고른 뒤 기존 시트·삭제 흐름을 그대로 쓴다. */}
                <PopMenu className="writing-episode-more" label={`${e.number}화 더보기`} icon={<MoreVerticalIcon />}>
                  <button type="button" role="menuitem" disabled={vm.busy} onClick={()=>{void pick(e).then(ok=>{if(ok)openSettings()})}}>회차 설정</button>
                  <button type="button" role="menuitem" disabled={vm.busy||!e.checkpoints.length} onClick={()=>{void pick(e).then(ok=>{if(ok)openVersions()})}}>체크포인트</button>
                  {/* 설정 수집 기능은 아직 없다: 가짜 동작 없이 준비 중으로 잠근다. */}
                  <button type="button" role="menuitem" disabled>설정 수집 <small>준비 중</small></button>
                  <button type="button" role="menuitem" disabled={vm.historyLoading} onClick={()=>openPublication(e.number)}>발행 이력</button>
                  <hr />
                  <button type="button" role="menuitem" className="danger" disabled={vm.busy||serialEpisodeLocked(serialOn,e.number)||!!blocker||viewOnly} aria-describedby={blocker?reason:undefined} onClick={()=>{if(on)void deleteActive();else void pick(e).then(ok=>{if(ok)setDeleting(e.number)})}}>회차 삭제</button>
                  {blocker&&<p id={reason} className="pop-menu-note">{blocker}</p>}
                </PopMenu>
              </div>
            })}
          </nav>
          {active&&<>
            <ResizeSeparator label="회차 목록과 버전 그래프 크기 조절" controls={listId} value={split} min={20} max={80} onChange={setSplit} />
            <section className="writing-graph" aria-label="버전 그래프">
              <h2>버전 그래프 · {active.number}화</h2>
              <VersionGraph rows={versionGraphRows(active,vm.dirty,vm.draft)} selectedId={selected?.id??''} disabled={vm.busy} onPick={pickVersion}/>
            </section>
          </>}
        </div>
      </div>
      {book.opened&&<StudioBookList book={book} hidden={book.view!=='book'}/>}
      </div>
      {/* 시뮬레이션 무대가 열려 있는 동안은 편집기 자리를 대신한다. 편집기는 숨기기만 해 입력·되돌리기 기록을 지킨다. */}
      {(stage.open||stageVisited)&&<SimulationStage hidden={!stage.open} plansVersion={plans.version+setupVersion} startBlocker={startBlocker} stage={stage} workId={id} episode={chat.basisEpisode??active?.number??1} planEpisode={active?.number??null}
        plotLink={<button type="button" className="btn sm" onClick={openPlans}>플롯 패널 열기</button>} headingRef={stageHeading} onClose={closeStage}/>}
      {/* 가운데는 원고만: 제목 · 본문 · 한 줄 하단 바. 나머지 기능은 '회차 설정' 시트에 있다. */}
      {showProposal&&<ProposalStage proposal={proposal} chat={chat} workId={id} unsaved={vm.dirty} canOpenEpisode={vm.episodes.some(e=>e.number===proposal.view?.openEpisode)} onOpenEpisode={openProposalEpisode} headingRef={proposalHeading} onClose={closeProposal}/>}
      {/* 설정집 상세(#986)도 편집기 자리를 대신하되 편집기는 숨기기만 한다(저장하지 않은 입력·자동 저장을 지킨다). 무대가 열려 있으면 무대가, 제안 화면이 열려 있으면 제안 화면이 먼저다(가운데에는 하나만 보인다). */}
      {!stage.open&&!showProposal&&<StudioBookDetail book={book}/>}
      <div ref={editorArea} className="editor writing-editor" data-tour={writable?'studio-editor':undefined} hidden={stage.open||showProposal||!!book.card}>
        {vm.opening!=null&&<p className="writing-message" role="status">{vm.opening}화 본문을 불러오고 있어요…</p>}
        {active?<>
          {active.hasDraft===false&&!viewOnly&&<p role="status" className="small muted writing-draftless">작업 초안이 없어요. 입력하면 새 초안으로 저장되며, 상단의 버전 · 공개에서 이전 버전을 복원할 수 있어요.</p>}
          <input className="et writing-title" aria-label="회차 제목" placeholder="제목" value={vm.draft.title} maxLength={120} readOnly={active.inherited||vm.editingLocked||frozen||viewOnly} onChange={e=>vm.edit({title:e.target.value})}/>
          {/* 원작 기준 회차는 편집기 없이 공용 렌더러로 읽기 전용 본문을 그린다(이름은 같고 읽기 전용임을 보조기기에 알린다).
              내 회차는 마크다운 편집기(Toast UI Editor, 늦게 불러온다): 저장 형식은 그대로 문자열(글자 + 서식 기호 + 이미지 표식)이고 이미지는 기존 업로드 경로(vm.addImage)로 올린다.
              사용자가 누른 요청이 끝날 때까지만 잠그고(editingLocked), 자동 저장은 잠그지 않는다. */}
          {active.inherited||viewOnly
            ?<div className="writing-body writing-readonly" role="textbox" aria-multiline="true" aria-readonly="true" aria-label="원고 본문" tabIndex={0}><ManuscriptBody workId={id} number={active.number} body={vm.draft.body}/></div>
            :<Suspense fallback={<div className="writing-body writing-loading" aria-live="polite">편집기를 불러오고 있어요.</div>}>
              <LazyManuscriptEditor ref={editor} value={vm.draft.body} editable={!vm.editingLocked&&!frozen} busy={vm.busy} workId={id} number={active.number} onChange={body=>vm.edit({body})} onImage={(file,start,end)=>vm.addImage(file,start,end)} onSelectionChange={text=>setSendNote(selectionNote(text))}/>
            </Suspense>}
          <footer className="writing-foot">
            <p className="small muted">{bodyLength(vm.draft.body).toLocaleString('ko-KR')} / {BODY_MAX.toLocaleString('ko-KR')}자 (공백 포함){!active.inherited&&` · ${publishHint(vm.draft.body)}`} · {active.inherited?'원작 기준 버전을 보존한 원고예요.':'입력을 멈추면 2초 후 초안만 저장해요. 버전 저장과 공개는 각각 선택하세요.'}</p>
            <div className="writing-foot-actions">
              {vm.busy&&<button type="button" className="btn sm" onClick={vm.cancel}>진행 중 요청 취소</button>}
              <button ref={settingsButton} type="button" className="btn sm" aria-haspopup="dialog" onClick={openSettings}>회차 설정</button>
            </div>
          </footer>
        </>:<p>{vm.episodes.length?'회차 목록에서 집필할 회차를 선택해 주세요.':'회차가 없어요. 회차 목록의 새 회차 버튼으로 첫 회차를 만들어 이야기를 시작해 보세요.'}</p>}
      </div>
      <aside ref={planPanel} tabIndex={-1} className="writing-plan-panel" aria-label="플롯과 장면 계획" hidden={mode!=='advanced'}>
        <StoryPlanPanel workId={id} vm={plans} episode={active?.number} episodes={vm.episodes.map(e=>({number:e.number,title:e.draft.title}))} />
      </aside>
    </div>
    {/* 집필실 안의 집필 AI 채팅(#331). 인물 시뮬레이션 장면은 채팅에 상태 한 줄만 보이고 무대 열기가 무대를 연다.
        Content 쓰기 승인은 원고 저장 여부로 잠그지 않는다(#687): 원고를 저장하면 작품 revision이 올라 work_update 제안이 낡아진다. */}
    {viewOnly?null:chatOpen?<aside className="studio-chat writing-chat" data-tour="studio-chat" aria-label="AI 채팅">
      <div className="studio-chat-head" {...keepFiles}><h2><span className="chat-brand" aria-hidden="true"><SparkIcon size={16} /></span>AI 채팅</h2><button ref={chatToggle} type="button" className="writing-icon-btn" aria-label="접기" title="접기" onClick={()=>setChatOpen(false)}><FoldIcon /></button></div>
      <WritingChat workId={id} chat={chat} emptyTitle="무엇을 함께 써볼까요?" emptyText="AI의 제안은 승인하기 전까지 원고에 반영되지 않아요." suggestions={chatSuggestions} onOpenStage={()=>openStage()} onOpenProposal={openProposal} onOpenSetup={vm.ready&&active?()=>openStage(true):undefined} sendNote={sendNote} worldMissing={worldMissing}/>
    </aside>:<button ref={chatToggle} type="button" className="studio-chat-toggle btn pri" data-tour="studio-chat" onClick={()=>setChatOpen(true)}>AI 채팅 열기</button>}
  </>}</main>
          {settingsOpen&&active&&<Sheet sid="U13" label="회차 설정" panelClass="sheet writing-settings-sheet" onClose={()=>setSettingsOpen(false)}>
            <div className="writing-settings">
              <div className="writing-settings-head"><h2>회차 설정 · {active.number}화</h2><button type="button" className="btn sm" onClick={()=>setSettingsOpen(false)}>닫기</button></div>
              {/* 시트가 화면 위쪽의 안내를 가리므로 잠긴 이유도 여기서 알린다. */}
              {lockNote}
              {/* 이 시트에서 보낸 요청(이미지 추가·공개 중단·삭제)의 결과는 시트 뒤 화면이 아니라 여기서도 알린다. */}
              {vm.error&&<p className="ep-alert" role="alert">{vm.error}</p>}
              {vm.notice&&<p role="status">{vm.notice}</p>}
              <div className="writing-group">
                <label className="field"><span className="writing-group-title">작가의 말</span><textarea className="ta" value={vm.draft.authorNote ?? ''} maxLength={2000} readOnly={active.inherited||vm.editingLocked||frozen||viewOnly} onChange={e=>vm.edit({authorNote:e.target.value})}/></label>
                <p className="small muted">선택 입력 · 최대 2,000자 · 저장 버전을 발행하면 본문 뒤에 공개돼요.</p>
              </div>
              <div className="writing-group">
                {!active.inherited&&!viewOnly&&<>
                  {/* 편집기의 커서 자리에 올린다. 편집기를 아직 불러오는 중이면(핸들 없음) 조용히 무시하지 않고 원고 끝에 올린다. */}
                  <label className="media-file"><span className="writing-group-title">본문 이미지 추가</span><input type="file" accept=".png,.jpg,.jpeg" disabled={noWrite} onChange={e=>{const file=e.target.files?.[0];e.target.value='';if(file)void (editor.current?editor.current.addImage(file,false):vm.addImage(file,vm.draft.body.length,vm.draft.body.length))}}/></label>
                  <p className="small muted">PNG·JPEG · 파일당 10 MiB 이하 · 회차당 업로드 최대 10개 · 커서 위치에 참조를 넣어요. 참조를 지워도 저장 버전은 유지돼요.</p>
                  <EpisodeImagePanel workId={id} episode={active.number} draft={vm.draft} unsaved={vm.dirty||vm.busy} onDraftSaved={vm.reload}/>
                </>}
                <details><summary>현재 원고 이미지 미리보기</summary><ManuscriptBody workId={id} number={active.number} body={vm.draft.body}/></details>
              </div>
              <div className="writing-group"><ManuscriptExportPanel workId={id} episode={active.number} inherited={active.inherited} disabled={vm.busy||vm.dirty}/></div>
              {!active.inherited&&!viewOnly&&import.meta.env.MODE!=='mockup'&&<div className="writing-group"><EpisodeWorldBasisControl key={active.number} workId={id} number={active.number}/></div>}
              <Group title="회차 관리">
                <div className="writing-actions">
                  {!active.inherited&&!viewOnly&&active.publishedVersionId&&<button className="btn sm" disabled={noWrite||vm.dirty} onClick={async()=>{if(await vm.changeVisibility(false,false))setRights(false)}}>회차 공개 중단</button>}
                  {!active.inherited&&!viewOnly&&active.publicationStatus==='suspended'&&<>
                    <label><input type="checkbox" checked={rights} onChange={e=>setRights(e.target.checked)}/> 중단했던 발행본을 다시 공개할 권리를 확인합니다.</label>
                    <button className="btn sm" disabled={noWrite||vm.dirty||!rights} onClick={async()=>{if(await vm.changeVisibility(true,rights))setRights(false)}}>회차 재공개</button>
                  </>}
                  {/* 발행 이력 시트가 닫힐 때 초점이 사라질 이 버튼 대신 항상 남아 있는 '회차 설정' 버튼으로 돌아오게, 시트를 바꾸기 전에 초점을 옮겨 둔다. */}
                  <button className="btn sm" disabled={vm.historyLoading} onClick={()=>{settingsButton.current?.focus();setSettingsOpen(false);openPublication()}}>발행 이력</button>
                  <button className="btn sm" disabled={vm.busy||looking} aria-busy={looking} onClick={()=>void vm.checkOrder()}>순서 변경 가능 범위 확인</button>
                  <div role="status" aria-live="polite" className="small writing-order-status">{orderLookup?.status==='loading'?'순서 변경 후보를 확인하고 있어요…':orderLookup?.status==='failed'?orderLookup.message:orderLookup?.status==='ready'&&<>
                    <p>검토 후보 위치 {orderLookup.scope.candidateNumbers.map(n=>`${n}화`).join(', ')||'없음'}</p>
                    <ul>{orderLookup.scope.reasons.map(reason=><li key={reason}>{reason}</li>)}</ul>
                  </>}</div>
                </div>
              </Group>
              {!viewOnly&&<Group title="위험 영역" className="writing-danger">
                <div className="writing-actions">
                  <button className="btn sm danger" disabled={noWrite||active.inherited||active.hasDraft===false} onClick={async()=>settled(await vm.deleteDraft())}>초안 삭제</button>
                  <button className="btn sm danger" disabled={noWrite||active.inherited||!!vm.deleteBlocker} aria-describedby={vm.deleteBlocker?'episode-delete-reason':undefined} onClick={async()=>settled(await vm.deleteEpisode())}>회차 삭제</button>
                </div>
                {vm.deleteBlocker&&<small id="episode-delete-reason" className="muted">{vm.deleteBlocker}</small>}
              </Group>}
            </div>
          </Sheet>}
          {versionsOpen&&<Sheet sid="U21" label={historyLabel} panelClass={`sheet writing-history-sheet${historyView==='compare'?' writing-history-wide':''}`} onClose={()=>setVersionsOpen(false)}><section className="writing-history">
            <button type="button" className="btn sm" onClick={()=>setVersionsOpen(false)}>닫기</button>
            <nav className="version-panel-nav" aria-label="버전 관리">
              <button type="button" className="btn sm" disabled={!active} aria-current={historyView==='versions'?'page':undefined} onClick={()=>setHistoryView('versions')}>원고 저장본 · 공개</button>
              <button type="button" className="btn sm" disabled={!active} aria-current={historyView==='compare'?'page':undefined} onClick={()=>setHistoryView('compare')}>원고 버전 비교</button>
              <button type="button" className="btn sm" aria-current={historyView==='settings'?'page':undefined} onClick={()=>setHistoryView('settings')}>설정 버전 이력</button>
              <button type="button" className="btn sm" disabled={vm.historyLoading} aria-current={historyView==='publication'?'page':undefined} onClick={()=>{setHistoryEpisode(null);setHistoryView('publication');void vm.loadPublicationHistory()}}>발행 이력</button>
              {active&&!active.inherited&&!viewOnly&&<button type="button" className="btn sm" aria-current={historyView==='schedule'?'page':undefined} onClick={()=>setHistoryView('schedule')}>예약 발행</button>}
            </nav>
            {historyView==='publication'?<>
              <h2>{historyLabel}</h2>
              {vm.historyError&&<p className="ep-alert" role="alert">{vm.historyError}</p>}
              {vm.historyLoading?<p role="status">발행 이력을 불러오고 있어요…</p>:events&&<>
                {!events.length&&<p>{historyEpisode===null?'아직 발행 이력이 없어요.':'이 회차의 발행 이력이 아직 없어요.'}</p>}
                <ol>{events.map((event,i)=><li key={i}>
                  {event.episode}화 · {publicationActionLabel[event.action]} · {new Date(event.publishedAt).toLocaleString('ko-KR')}<small> · {savedVersionLabel(vm.episodes.find(e=>e.number===event.episode)?.versions ?? [],event.versionId)}</small>
                </li>)}</ol>
              </>}
            </>:historyView==='settings'?<SettingHistoryPanel key={id} workId={id}/>:!active?<p>회차를 선택해 주세요.</p>:historyView==='schedule'?(active.inherited?<p>원작 기준 회차는 예약 발행할 수 없어요.</p>:
              <PublicationSchedulePanel key={`${id}:${active.number}`} workId={id} episode={active} locked={frozen}/>):historyView==='compare'?<>
              <h2>{historyLabel}</h2>
              <VersionComparison workId={id} number={active.number} versions={active.versions} model={comparison}/>
            </>:<>
            {vm.error&&<p className="ep-alert" role="alert">{vm.error}</p>}
            {vm.notice&&<p role="status">{vm.notice}</p>}
            {lockNote}
            <h2>{historyLabel}</h2>
            <CheckpointPanel key={`${id}:${active.number}`} workId={id} episode={active} disabled={noWrite||vm.dirty||active.inherited||viewOnly} onRevert={vm.revertCheckpoint}/>
            {!active.versions.length?<p>아직 저장한 버전이 없어요. 상단의 버전 저장을 눌러 원고를 남겨 주세요.</p>:<>
              <label className="field" data-tour="studio-versions-pick">검토할 저장 버전<select className="inp" value={selected?.id??''} onChange={e=>{setSelection({episode:active.number,id:e.target.value});setRights(false)}}>
                <option value="">버전 선택</option>{active.versions.map((v,i)=><option value={v.id} key={v.id}>버전 {i+1} · {v.title} · {new Date(v.savedAt).toLocaleString('ko-KR')}{active.publishedVersionId===v.id?' · 현재 발행본':''}</option>)}
              </select></label>
              {selected&&<><h3>{selected.title}</h3><div className="writing-preview" tabIndex={0} role="region" aria-label="선택한 저장 버전 원고"><ManuscriptBody workId={id} number={active.number} body={selected.body||'(빈 원고)'}/></div>
                {selected.authorNote&&<section className="author-note"><h3>작가의 말</h3><p>{selected.authorNote}</p></section>}
                <button className="btn" data-tour="studio-versions-restore" disabled={noWrite||active.inherited||viewOnly} onClick={()=>void vm.restore(selected.id)}>선택 버전을 새 버전으로 복원</button>
                <label className="writing-rights"><input type="checkbox" checked={rights} onChange={e=>setRights(e.target.checked)}/> 이 저장 원고를 공개할 권리가 있음을 확인합니다.</label>
                {/* 공개할 때만 본문 5,000자 이상이 필요하다(UC-10). 복원·저장은 분량과 무관하다. */}
                <button className="btn pri" data-tour="studio-versions-publish" disabled={noWrite||vm.dirty||!rights||active.inherited||viewOnly||!selected.body.trim()||!!lengthReason} aria-describedby={lengthReason?'publish-length-reason':undefined} onClick={async()=>{if(await vm.publish(selected.id,rights))setRights(false)}}>선택한 저장 버전 공개</button>
                {lengthReason&&<small id="publish-length-reason" className="muted writing-publish-reason">{lengthReason}</small>}
              </>}
            </>}
            <p className="small muted">원고와 허용된 설정을 버전 기준으로 보관해요. 인물·관계 저장소 동기화는 아직 지원하지 않아요.</p>
            </>}
          </section></Sheet>}
  </div>
}
