import {characterDocIssues} from './characterDocs'
import {cardTypeOf,type CardType} from './studioCards'
import {beyondNovel,invalidReveal,lacksRelationFrom,RELATION_FROM_ERROR,REVEAL_EPISODE_ERROR,revealBeyondNovelError,type StudioSetting,type StudioWorld} from './studioWorld'
export function cardLibraryRows(settings:StudioSetting[],type:CardType|'all',query:string,scope:'full'|'summary'='full'):StudioSetting[]{
 const search=query.trim().toLocaleLowerCase()
 return settings.filter(s=>{
  const kind=cardTypeOf(s.item)
  const hay=scope==='summary'?[s.item.title,s.summary??'',...(s.aliases??[]),...s.tags]:[s.item.title,s.item.text,s.userCategory,...s.tags,...(s.aliases??[])]
  return kind!=='relation'&&kind!=='review'&&kind!=='note'&&(type==='all'||kind===type)&&hay.join(' ').toLocaleLowerCase().includes(search)
 })
}
export function selectCardForFilter(settings:StudioSetting[],selected:string,type:CardType|'all',query:string):string {
 const rows=cardLibraryRows(settings,type,query)
 return rows.some(row=>row.item.id===selected)?selected:rows[0]?.item.id??''
}
export type WritingIssue={step:'info'|'cards'|'relations';id?:string;message:string}
/**
 * 연결된 소설의 마지막 회차([limit])를 넘는 공개 회차를 **새로 정했는지**(결정 5)를 카드마다 알려 주는 검사기를 만든다. 소설을 연결한 세계관([saved] 기준)에서 저장한 값과 달라진 값이 상한을 넘으면 그 안내, 아니면 빈 글이다.
 * 저장해 둔 값은 소설보다 커도 거르지 않는다(자동으로 고치지 않고 보이는 글만 바꾼다). 소설의 마지막 회차를 모르거나(읽는 중·실패) 1 이상의 정수가 아닌 값(그건 `invalidReveal`이 가린다)이어도 빈 글이다.
 * 저장 전 확인(`worldWritingIssues`)과 카드 편집 화면의 오류 표시가 같은 규칙을 쓴다. 저장한 초안의 공개 회차는 상한을 넘는 카드가 처음 나올 때 한 번만 센다(카드가 수천 장이어도 입력마다 제곱으로 늘지 않는다).
 */
export function newRevealBeyondNovel(saved:StudioWorld|undefined,limit:number|undefined){
 let before:Map<string,number|undefined>|undefined
 return (setting:StudioSetting):string=>{
  if(limit===undefined||!saved?.linkedWorkId||invalidReveal(setting)||!beyondNovel(setting.revealFromEpisode,limit))return ''
  before??=new Map(saved.settings.map(row=>[row.item.id,row.revealFromEpisode]))
  return before.get(setting.item.id)===setting.revealFromEpisode?'':revealBeyondNovelError(limit)
 }
}
/**
 * 저장 전에 확인할 문제. 소설을 연결한 세계관은 새로 쓰거나 바꾼 관계마다 N화부터(`fromEpisode`)가 있어야 저장된다(DEC-54 2단계): 저장한 초안(`saved`)과 달라진 관계 가운데 값이 없거나
 * 잘못된 것은 그 관계로 돌아가 고치게 한다. 저장한 초안을 모르는 점검(확정 버전)은 이 사유를 보지 않는다.
 * 소설을 연결한 세계관은 소설의 마지막 회차([limit], 읽었을 때만)를 넘는 공개 회차도 새로 정한 것이면 막는다(결정 5, `newRevealBeyondNovel`): 저장한 값과 같은 값은 소설보다 커도 막지 않는다.
 */
export function worldWritingIssues(world:StudioWorld,saved?:StudioWorld,limit?:number):WritingIssue[]{
 const issues:WritingIssue[]=[]
 const beyond=newRevealBeyondNovel(saved,limit)
 if(!world.name.trim())issues.push({step:'info',message:'세계관 이름을 입력해 주세요.'})
 for(const setting of world.settings){
  const {item}=setting
  if(!item.title.trim())issues.push({step:'cards',id:item.id,message:'카드 이름을 입력해 주세요.'})
  // 본문을 아직 받지 않은 가벼운 카드(대규모 세계관, #1038)는 설명·인물 문서가 비어 보이기만 한다. 저장 요청에도 들어가지 않으므로 검사하지 않는다.
  if(!setting.lite&&item.kind!=='entity'&&!item.text.trim())issues.push({step:'cards',id:item.id,message:'이 설정의 설명을 입력해 주세요.'})
  if(invalidReveal(setting))issues.push({step:'cards',id:item.id,message:REVEAL_EPISODE_ERROR})
  const late=beyond(setting)
  if(late)issues.push({step:'cards',id:item.id,message:late})
  if(!setting.lite)for(const message of characterDocIssues(setting))issues.push({step:'cards',id:item.id,message})
 }
 if(saved&&world.linkedWorkId){
  const lacking=world.settings.filter(s=>s.item.kind==='relation'&&lacksRelationFrom(s.item))
  const before=lacking.length?new Map(saved.settings.map(s=>[s.item.id,s])):undefined
  for(const s of lacking)if(JSON.stringify(before?.get(s.item.id))!==JSON.stringify(s))issues.push({step:'relations',id:s.item.id,message:RELATION_FROM_ERROR})
 }
 return issues
}
/** 사유를 화면에 보일 글. 어느 설정의 문제인지 이름을 앞에 붙여, 저장이 막혔을 때 고칠 설정을 찾아다니지 않게 한다(이름이 빈 설정은 '이름 없는 설정', 세계관 자체의 문제는 사유 그대로). */
export function writingIssueLabel(world:StudioWorld,issue:WritingIssue):string{
 if(!issue.id)return issue.message
 const title=world.settings.find(s=>s.item.id===issue.id)?.item.title.trim()
 return `${title?`‘${title}’`:'이름 없는 설정'}: ${issue.message}`
}
/** `독자 공개 N화부터` 입력을 값으로: 숫자만 남겨 정수로 바꾸고 숫자가 없으면 값이 없다(독자에게 숨김). 0처럼 숫자지만 쓸 수 없는 값은 `invalidReveal`이 가린다. */
export function revealEpisodeInput(text:string):number|undefined{
 const digits=text.replace(/\D/g,'')
 return digits?Number(digits):undefined
}
/** 확정 버전은 서버가 모든 카드의 이름과 설명을 요구한다(초안 저장은 인물 설명을 비워도 된다). 저장된 세계관 기준으로 막을 이유를 알려 준다. 인물 카드의 설명은 IDENTITY.md 문서라 그 이름으로 부른다. */
export function worldSealIssues(world:StudioWorld):WritingIssue[]{
 // ponytail: lite는 본문을 아직 몰라 빈 설명으로 보지 않는다. 서버가 확정 때 실제 본문을 거절한다. 확정 전에 카드마다 상세를 받으면 대규모에서 전체를 다시 읽는다.
 return [...worldWritingIssues(world),...world.settings.filter(setting=>!setting.lite&&setting.item.kind==='entity'&&setting.item.title.trim()&&!setting.item.text.trim())
  .map(({item})=>({step:'cards' as const,id:item.id,message:`‘${item.title.trim()}’의 ${cardTypeOf(item)==='character'?'IDENTITY.md를':'설명을'} 입력해야 확정 버전으로 남길 수 있어요.`}))]
}
