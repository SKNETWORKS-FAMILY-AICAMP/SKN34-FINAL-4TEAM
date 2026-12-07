import type {StudioSetting,StudioWorld,WorldPublication,WorldPublicationInput,WorldRevision,WorldRevisionSummary} from '../entities/studioWorld'
export interface WorldStudioRepository {
 revisions?(id:string,signal?:AbortSignal):Promise<WorldRevisionSummary[]>
 revision?(id:string,revisionId:string,signal?:AbortSignal):Promise<WorldRevision>
 confirm?(id:string,expected:number,signal?:AbortSignal):Promise<WorldRevision>
 /** 확정 버전의 카드로 초안의 카드만 되돌리고 되돌린 초안을 돌려준다(관계·이름·새 확정 버전은 그대로). `expected`는 화면이 본 초안 revision이다. 서버 저장소만 구현하고 데모는 없다. */
 restoreRevision?(id:string,revisionId:string,expected:number,signal?:AbortSignal):Promise<StudioWorld>
 /** 세계관을 지운다(서버는 소프트 삭제라 목록·공개에서만 사라지고, 연결된 소설이 있으면 거절한다). */
 deleteStudio?(id:string,signal?:AbortSignal):Promise<void>
 /** 끝나지 않은 관계 저장을 마지막으로 완료된 상태로 되돌린다. 서버 저장소만 구현하고 데모는 없다. */
 resetIncomplete?(id:string,signal?:AbortSignal):Promise<StudioWorld>
 pendingConfirmation?(id:string):{expectedDraftRevision:number;key:string}|null
 acknowledgeConfirmation?(id:string):void
 /** 관계를 회차 시점으로 읽고 쓰는지(DEC-51). 서버 저장소만 true이고 메모리 데모는 없다(회차를 받지 않는다). */
 readonly relationEpisodes?:true
 listStudio(signal?:AbortSignal):Promise<StudioWorld[]>
 /** `episode`는 관계의 회차 시점(연결된 소설의 회차 순번, 1 이상)이고 생략하면 최신 회차다. 카드는 회차와 무관하게 현재 초안이다. */
 read(id:string,signal?:AbortSignal,episode?:number):Promise<StudioWorld>
 /** 관계 없는 초안. `relationshipCount`가 3000을 넘으면 대규모 모드다. 없는 저장소는 지금처럼 `read`만 쓴다. 관계 행은 `StudioSetting`(회차는 `fromEpisode`). */
 readSummary?(id:string,signal?:AbortSignal,episode?:number):Promise<{world:StudioWorld,relationshipCount:number|null,relationshipDegrees:Record<string,number>|null}>
 /** 카드 하나의 관계. 회차는 각 행의 `fromEpisode`에 실린다. */
 readCardRelations?(id:string,cardId:string,episode?:number,signal?:AbortSignal):Promise<StudioSetting[]>
 /** 카드 하나 전체(본문·인물 문서·studio.item). summary의 가벼운 카드를 열 때 쓴다. */
 readCard?(id:string,cardId:string,episode?:number,signal?:AbortSignal):Promise<StudioSetting>
 /** 보이는 카드끼리의 관계. */
 queryRelations?(id:string,cardIds:string[],episode?:number,signal?:AbortSignal):Promise<{relationships:StudioSetting[],truncated:boolean}>
 create(name:string,description:string,signal?:AbortSignal):Promise<StudioWorld>
 /** 받은 관계 전체를 `episode`(생략하면 최신 회차) 시점 값으로 기록한다. 카드 변경은 회차와 무관하게 그대로 저장된다. */
 saveStudio(world:StudioWorld,signal?:AbortSignal,episode?:number):Promise<StudioWorld>
 /** 저장 본문·hash는 `saveStudio`와 같고 응답만 관계 없는 초안이다. */
 saveStudioSummary?(world:StudioWorld,signal?:AbortSignal,episode?:number):Promise<StudioWorld & {relationshipDegrees:Record<string,number>|null}>
 /** 세계관 단위 공개 범위·장르. 초안 저장(saveStudio)과 별개로 바로 적용된다. */
 setPublication(id:string,publication:WorldPublicationInput,signal?:AbortSignal):Promise<WorldPublication>
 /** 세계관 표지(소유자). 업로드는 교체를 겸한다. 서버 저장소가 없는 데모는 구현하지 않는다. */
 setCover?(id:string,file:File,signal?:AbortSignal):Promise<void>
 removeCover?(id:string,signal?:AbortSignal):Promise<void>
 readCover?(id:string,signal?:AbortSignal,thumb?:boolean):Promise<Blob>
 /** 설정 카드 대표 이미지(소유자): 올리고 새 이미지 id를 돌려준다. 카드에 붙이는 일은 초안 저장이 한다(카드의 `imageId`). 서버 저장소가 없는 데모는 구현하지 않는다. */
 uploadCardImage?(id:string,file:File,signal?:AbortSignal):Promise<string>
 readCardImage?(id:string,imageId:string,signal?:AbortSignal):Promise<Blob>
}
