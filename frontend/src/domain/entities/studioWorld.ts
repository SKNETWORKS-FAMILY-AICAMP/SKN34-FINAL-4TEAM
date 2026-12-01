import { sectionFields, type StudioSection } from './studioSections'
export type SettingItem = {
 semanticType?:'fact'|'relation'|'rule'|'event'|'conjecture'|'goal'|'plan'
 id: string; kind: 'entity'|'fact'|'rule'|'constraint'|'claim'|'relation'|'undetermined'|'event'|'note'; title: string; text: string
 category: 'basic'|'space'|'history'|'society'|'culture'|'special'|'conflict'; topics: string[]
 entityType: string|null; subjectId: string|null; targetId: string|null; predicate: string|null
 polarity: 'asserted'|'denied'; relatedIds: string[]; condition: string; timeText: string; afterId: string|null
 orderEvidence: {sourceId:string;quote:string}[]; evidence: {sourceId:string;quote:string}[]
 origin: 'extraction'|'correction'|'author_addition'|'author_input'; authorText: string|null; decision: 'pending'|'approved'|'rejected'|'held'
 /** 관계 행의 'N화부터'(DEC-54 2단계): 이 관계의 내용이 보이기 시작하는 회차(연결된 소설의 회차 순번, 1 이상의 정수). 서버가 준 그 관계의 시작 회차(응답의 `relationshipEpisodes`)를 읽어 두고, 작가가 고치면 바뀐 행만 저장 요청의 `relationshipEpisodes`로 보낸다. 서버에 저장하는 관계 본문에는 넣지 않는다. 관계가 아닌 행과, 시작 회차를 아직 모르는 새 관계(소설을 연결하지 않은 세계관은 1화)에는 없다. */
 fromEpisode?: number
 /** 서버가 준 그 관계의 기록된 시작 회차를 읽은 그대로 둔 값(`fromEpisode`와 같이 채우고 화면은 고치지 않는다). `fromEpisode`를 이보다 늦추면 서버는 그 회차 연결만 새로 쓰고 기존 연결은 남아(DEC-51) 독자에게는 이 회차부터 보인다. 서버에 아직 없는 새 관계에는 없다. 서버에 저장하는 관계 본문에는 넣지 않는다. */
 recordedFrom?: number
}
/** 설정 카드 단위 공개(DEC-46). 세계관 단위 공개([WorldVisibility])와 다르다. */
export type CardVisibility = 'private'|'public'
/** 다른 세계관에서 가져온 카드의 출처 스냅샷(DEC-46). 가져온 뒤 원본의 변경·비공개 전환·삭제는 반영하지 않는다. */
export type ImportedFrom = {worldId:string;worldName:string;authorNickname:string;revisionNo:number;cardId:string}
/**
 * 인물 카드의 작가용 문서. 인물 카드는 문서 네 종류로 쓴다: `IDENTITY.md`는 카드 본문(`item.text`)이고, 여기에는 나머지인
 * `SOUL.md`(soul)·`GOAL.md`(goal)·회차별 기억 `memory/NN회차.md`(episodes, 키는 0 이상의 정수인 회차 번호, `00회차`는 이야기 시작 전부터 아는 것)를 둔다.
 * 공개 세계관·독자 설정 위키에는 본문만 나가고 이 문서들은 나가지 않는다. 규칙은 `characterDocs.ts`에 있다.
 * DEC-47로 `MEMORY.md`(옛 `memory`)는 없어졌다: 읽을 때 `00회차` 앞에 이어 붙여 옮기므로(`migrateCharacterDocs`) 이 타입에는 없다.
 */
export type CharacterDocs = {soul:string;goal:string;episodes:Record<number,string>}
export type StudioSetting = {serverMetadata?:Record<string,unknown>;item:SettingItem;userCategory:string;tags:string[];aliases?:string[]
 /** 옛 공개 값이다(DEC-53). 새 화면은 `revealFromEpisode`만 정하고 이 값은 회차가 있으면 public, 없으면 지워 맞춰 둔다. 없으면 비공개다. 관계 행에는 쓰지 않는다. */
 visibility?:CardVisibility
 /** 공개 시작 회차('N화부터 공개', 연결된 소설 기준, 1 이상 정수). 없고 `visibility`도 공개가 아니면 작가 전용이다. */
 revealFromEpisode?:number
 /** 다른 세계관에서 가져온 카드의 출처. 직접 만든 카드에는 없다. */
 importedFrom?:ImportedFrom
 /** 인물 문서(SOUL.md·GOAL.md·회차별 기억). 인물 카드에만 쓰고, 없으면 본문(IDENTITY.md)만 있는 인물이다. */
 characterDocs?:CharacterDocs
 /** 카드 대표 이미지 id(#401): 이 세계관에 올린 이미지(`uploadCardImage`)의 id다. 올린 이미지는 바뀌지 않아 교체는 새 id로 바꾸는 것이고, 없으면 이미지 없는 카드다. 관계 행에는 쓰지 않는다. */
 imageId?:string
 /** 장르 템플릿 카드의 읽기 순서(서버 `semanticMetadata.studio.templateOrder`). 없으면 뒤로 간다. */
 templateOrder?:number
 /** 원고로 세계관을 만들거나 업데이트할 때 이름이 같은 카드가 둘 이상이라 작가 확인을 남긴 카드다(서버 `semanticMetadata.manuscriptBuild.needsReview`, initial-build-storage-contract). true일 때만 있고 읽기 전용 표시값이라 저장 때 `studio`에 쓰지 않는다(서버 메타데이터가 그대로 돌아간다). */
 needsReview?:boolean
 /** summary 응답의 가벼운 카드. 본문·인물 문서·`studio.item`을 아직 받지 않았다. 저장 변경에 넣으면 빈 본문으로 덮인다. */
 lite?: true
 /** 게시판 요약. body 앞 80자(줄바꿈은 공백). lite일 때만 있다. */
 summary?: string}
/**
 * 카드의 유효 공개 회차(DEC-53)다: `revealFromEpisode`가 있으면 그 값, 없고 `visibility`가 공개면 1(옛 공개 카드), 그 밖은 작가 전용(undefined).
 * 서버 `shownCardEpisode`와 같은 규칙이되, 서버 값이 잘못된 경우(키는 있는데 JSON null·문자열·0·소수 등)는 서버가 작가 전용으로 닫으므로 읽는 어댑터(`HttpWorldStudioRepository`)가
 * 그 카드의 `visibility`를 가져오지 않아 이 함수에 오지 않는다. 입력 중인 0 같은 값은 그대로 돌려주고 `invalidReveal`이 저장을 막는다. 화면은 이 값을 보여 줄 뿐 카드를 거르지 않는다(DEC-46).
 */
export const cardRevealEpisode=({revealFromEpisode:n,visibility}:Pick<StudioSetting,'revealFromEpisode'|'visibility'>)=>n??(visibility==='public'?1:undefined)
/** 독자 공개 회차가 잘못됐는지: 값이 있는데 1 이상의 정수가 아니다. 저장 전 확인([worldWritingIssues])과 저장 검증(WorldStudioUseCase.save)이 같은 규칙·문구를 쓴다. */
export const REVEAL_EPISODE_ERROR='독자 공개 회차는 1 이상의 정수로 입력해 주세요.'
export const invalidReveal=({revealFromEpisode:n}:Pick<StudioSetting,'revealFromEpisode'>)=>n!==undefined&&!(Number.isInteger(n)&&n>=1)
/**
 * 연결된 소설에 아직 없는 회차인지(결정 5): 소설의 마지막 회차([limit], 초안·이어받은 원작 회차 포함)를 읽었을 때만 판단한다. 읽는 중·실패(limit 없음)는 판단하지 않고 기존처럼 둔다.
 * 저장된 값이 소설보다 커도 자동으로 고치지 않고(보이는 글만 `작가 전용 · N화는 아직 없어요`), 새로 정한 값은 저장 전 확인([worldWritingIssues])이 막는다.
 */
export const beyondNovel=(episode:number|undefined,limit:number|undefined)=>episode!==undefined&&limit!==undefined&&episode>limit
export const missingEpisodeNote=(episode:number)=>`${episode}화는 아직 없어요`
export const revealBeyondNovelError=(limit:number)=>limit>0?`이 소설은 ${limit}화까지 있어요.`:'이 소설에는 아직 회차가 없어요.'
/**
 * 관계의 N화부터(`fromEpisode`)가 잘못됐는지: 값이 있는데 1 이상의 정수가 아니다. 값이 없는 것은 여기서 거르지 않는다(소설을 연결하지 않은 세계관은 1화이고,
 * 연결한 세계관의 새로 쓰거나 바꾼 관계만 값이 필요해 `lacksRelationFrom`을 저장 전 확인([worldWritingIssues])·관계 편집 패널·저장소가 따로 본다). 입력 칸·저장 전 확인·저장 검증이 같은 문구를 쓴다.
 */
export const RELATION_FROM_ERROR='관계가 몇 화부터인지 1 이상의 정수로 입력해 주세요.'
export const invalidRelationFrom=({fromEpisode:n}:Pick<SettingItem,'fromEpisode'>)=>n!==undefined&&!(Number.isInteger(n)&&n>=1)
/** 관계의 N화부터가 비었거나 잘못됐는지(소설을 연결한 세계관에서 새로 쓰거나 바꾼 관계에 필요한 값이 없다). */
export const lacksRelationFrom=(item:Pick<SettingItem,'fromEpisode'>)=>item.fromEpisode===undefined||invalidRelationFrom(item)
/** 이미 기록된 시작 회차(`recordedFrom`)보다 늦춘 N화부터면 그 기록된 회차, 아니면 undefined다. 늦춰도 기존 연결이 남아 독자에게는 기록된 회차부터 보이므로 입력 칸이 알리고 공개 순서 경고는 둘 중 이른 회차로 계산한다. */
export const delayedRelationFrom=({fromEpisode:n,recordedFrom:m}:Pick<SettingItem,'fromEpisode'|'recordedFrom'>)=>n!==undefined&&m!==undefined&&n>m?m:undefined
export const relationFromDelayedNote=(recorded:number)=>`이미 ${recorded}화부터 기록돼 있어 독자에게는 ${recorded}화부터 보여요(늦추려면 관계를 끝내고 다시 만드세요)`
/** 관계 기준 회차(DEC-51, 연결된 소설의 회차 순번): 값이 있으면 1 이상의 정수여야 하고, 없으면(`null`) 최신 회차다. 조회·저장 검증(`invalidRelationEpisode`)과 입력 칸(`relationEpisodeInput`)이 같은 규칙·문구를 쓴다. */
export const RELATION_EPISODE_ERROR='관계 기준 회차는 1 이상의 정수로 입력해 주세요.'
export const invalidRelationEpisode=(n:number)=>!(Number.isInteger(n)&&n>=1)
/** `관계 기준 회차` 입력 글자를 값으로: 비어 있으면 최신(`null`), 1 이상의 정수 글자(앞의 0은 무시)면 그 회차, 그 밖은 이유다. */
export function relationEpisodeInput(text:string):{episode:number|null}|{error:string}{
 const trimmed=text.trim()
 if(!trimmed)return {episode:null}
 return /^0*[1-9]\d*$/.test(trimmed)?{episode:Number(trimmed)}:{error:RELATION_EPISODE_ERROR}
}
/** 세계관 단위 공개 설정(설정 카드 단위 공개와 다르다). 값이 없으면 비공개·장르 미지정이다(서버가 이 필드를 주기 전 응답과 메모리 데모). */
export type WorldVisibility = 'private'|'public'
/** `genre`는 장르 코드(`genre-01` …, 목록은 `GET /public/genres`)이고 미지정은 null이다. */
export type WorldPublicationInput = {visibility:WorldVisibility;genre:string|null}
/** `listed`는 지금 공개 목록·상세에 실제로 나오는지다. 공개로 설정해도 확정 버전이 없으면 false이고, `publishedAt`은 비공개이면 null이다. */
export type WorldPublication = WorldPublicationInput & {worldId:string;publishedAt:string|null;listed:boolean}
export type StudioWorld = {currentRevisionId?:string|null;id:string;name:string;description:string;version:number;visibility?:WorldVisibility;genre?:string|null;/** 올린 표지가 있는지(없으면 기본 표지). 값이 없으면 없다. */hasCover?:boolean;/** 이 세계관에 연결된 내 소설 id(DEC-46 1:1 연결). 없으면 미연결이다. */linkedWorkId?:string|null;/** 목록 요약에만 있는 초안의 활성 카드 수(요약은 settings를 싣지 않는다). */cardCount?:number;settings:StudioSetting[];/** 지난 회차 관계의 끝점이 될 수 있는, 그 뒤에 삭제한 설정의 이름(카드 id → 이름). 서버 저장소가 채우고(삭제된 카드가 없으면 빈 객체) 메모리 데모에는 없다. */deletedTitles?:Record<string,string>;relationshipStatus?:'current'|'incomplete'|'migration_required';analysis:{id:string;status:string;candidates:SettingItem[];issues:string[]}|null}
/** 관계 저장이 끝나지 않아 초안·공개·표지 저장을 막을 때의 이유(#1017). */
export const WORLD_WRITE_LOCK = '관계 저장이 끝나지 않아 저장할 수 없어요.'
/** 미완료 세계관 작업실 맨 위 안내. */
export const WORLD_INCOMPLETE_NOTICE = '관계 저장이 끝나지 않았어요. 관계도는 최신이 아니고 저장할 수 없어요.'
/** 관계도·시간선이 빈 관계와 다를 때. */
export const RELATIONS_UNAVAILABLE = '관계를 불러올 수 없어요.'
export function worldWriteLock(world: { relationshipStatus?: StudioWorld['relationshipStatus'] } | null | undefined): string | null {
  return world?.relationshipStatus === 'incomplete' ? WORLD_WRITE_LOCK : null
}
/** 카드 편집 잠금(#1024). 저장 중이면 문서 탭 이동까지 막고, 관계 미완료면 입력·편집기만 막는다. */
export function cardEditLock(busy: boolean, writeLocked: boolean): { navigation: boolean; inputs: boolean } {
  return { navigation: busy, inputs: busy || writeLocked }
}
/** 관계·연결 수를 화면에 쓸 값. 미완료면 수를 모르므로 null이고 화면은 `—`다(#1024). */
export const RELATION_COUNT_UNKNOWN = '불러올 수 없음'
export function visibleRelationCount(status: StudioWorld['relationshipStatus'] | undefined, count: number): number | null {
  return status === 'incomplete' ? null : count
}
export const newSetting = (section:StudioSection='basic'):StudioSetting => ({userCategory:'설정',tags:[],item:{id:crypto.randomUUID(),title:'',text:'',topics:[],subjectId:null,targetId:null,predicate:null,polarity:'asserted',relatedIds:[],condition:'',timeText:'',afterId:null,orderEvidence:[],evidence:[],origin:'author_addition',authorText:'',decision:'approved',...sectionFields(section)}})
export function authorEdit(setting:StudioSetting,patch:Partial<SettingItem>):StudioSetting {
 const item={...setting.item,...patch,origin:'author_addition' as const,decision:'approved' as const,evidence:[],orderEvidence:[]}
 return {...setting,item:{...item,authorText:item.text}}
}

/** 세계관 표지로 올릴 수 있는 형식과 크기(서버가 실제 바이트로 다시 검사한다). */
export const WORLD_COVER_TYPES = ['image/png', 'image/jpeg', 'image/webp'] as const
export const WORLD_COVER_MAX_BYTES = 5 * 1024 * 1024
/** 표지 파일을 보내기 전에 거른다: 빈 파일, PNG·JPEG·WebP가 아닌 형식, 5 MiB 초과. 문제가 없으면 null이다. */
export function worldCoverError(file: Pick<File, 'type' | 'size'>): string | null {
 if (!file.size) return '빈 파일은 표지로 쓸 수 없어요.'
 if (!(WORLD_COVER_TYPES as readonly string[]).includes(file.type)) return 'PNG·JPEG·WebP 이미지만 표지로 쓸 수 있어요.'
 if (file.size > WORLD_COVER_MAX_BYTES) return '표지는 5 MiB 이하여야 해요.'
 return null
}

/** 설정 카드 대표 이미지도 세계관 표지와 같은 형식·크기만 올린다(서버가 실제 바이트로 다시 검사한다). 문제가 없으면 null이다. */
export function cardImageError(file: Pick<File, 'type' | 'size'>): string | null {
 if (!file.size) return '빈 파일은 이미지로 쓸 수 없어요.'
 if (!(WORLD_COVER_TYPES as readonly string[]).includes(file.type)) return 'PNG·JPEG·WebP 이미지만 올릴 수 있어요.'
 if (file.size > WORLD_COVER_MAX_BYTES) return '이미지는 5 MiB 이하여야 해요.'
 return null
}

export function studioLabelCleanup(values?:string[]):string[]|undefined {
 if(!values?.some(value=>!value||value!==value.trim()))return
 return values.map(value=>value.trim()).filter(Boolean)
}

export type WorldRevisionSummary={worldId:string;revisionId:string;revisionNo:number;name:string;createdAt:string}
export type WorldRevision={worldId:string;revisionId:string;revisionNo:number;name:string;description:string;parentRevisionId:string|null;restoredFromRevisionId:string|null;relationshipStatus:'not_recorded';relationships:null;cards:{versionId:string;versionNo:number;restoredFromVersionId:string|null;card:{id:string;title:string;body:string;cardType:string;areaCode:string;classification:string;aliases:string[];tags:string[];semanticMetadata:Record<string,unknown>;visibility:'private'|'public';lifecycle:'active'|'removed'}}[]}
