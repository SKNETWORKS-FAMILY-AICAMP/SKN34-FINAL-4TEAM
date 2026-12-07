import type { PublicationSchedule, PublicationScheduleInput, PublicationScheduleRevision } from '../entities/publicationSchedule'
import type { StorageUsage } from '../entities/storageUsage'
import type {WorkRegistration,WorkTaxonomy,WritingEpisode,Draft,Work,Proposal,History,World,SettingInput,StoryContext,WorldCheckpoint,WorldCheckpointSummary,InheritedWorld} from '../entities/content'
import type { EpisodeWorldBasis, EpisodeWorldBasisChoice, WorldBasisCard, WorldBasisVersion } from '../entities/episodeWorldBasis'
import type { WorkSettings, WritingMode } from '../entities/operatingSettings'

export interface EpisodeRepository {
  orderScope(id:string,number:number,signal?:AbortSignal):Promise<import('../entities/content').EpisodeOrderScope>
  deleteDraft(id:string,number:number,revision:number,signal?:AbortSignal):Promise<void>
  deleteEpisode(id:string,number:number,revision:number,signal?:AbortSignal):Promise<void>
  writingList(id:string,signal?:AbortSignal,view?:'summary'):Promise<WritingEpisode[]>
  writingEpisode(id:string,number:number,signal?:AbortSignal):Promise<WritingEpisode>
  createEpisode(id:string,title:string,signal?:AbortSignal):Promise<WritingEpisode>
  writeEpisode(id:string,number:number,draft:Draft,version:boolean,signal?:AbortSignal):Promise<WritingEpisode>
  restoreEpisode(id:string,number:number,revision:number,versionId:string,signal?:AbortSignal):Promise<WritingEpisode>
  publishEpisode(id:string,number:number,revision:number,versionId:string,rights:boolean,signal?:AbortSignal):Promise<WritingEpisode>
  publicationSchedules(id: string, number: number, signal?: AbortSignal): Promise<PublicationSchedule[]>
  savePublicationSchedule(id: string, number: number, input: PublicationScheduleInput, target?: PublicationScheduleRevision, signal?: AbortSignal): Promise<PublicationSchedule>
  cancelPublicationSchedule(id: string, number: number, target: PublicationScheduleRevision, signal?: AbortSignal): Promise<void>
  publicList(signal?: AbortSignal): Promise<Work[]>
  list(signal?: AbortSignal): Promise<Work[]>
  /** 소유 작품 하나. `summary`면 회차 본문이 비고 `episodesLite`가 true다. */
  read(id: string, signal?: AbortSignal, view?: 'summary'): Promise<Work>
  storageUsage(signal?: AbortSignal): Promise<StorageUsage>
  create(title: string, summary: string, signal?: AbortSignal, registration?: WorkRegistration): Promise<Work>
  updateWork(id: string, title: string, summary: string, revision: number, signal?: AbortSignal, taxonomy?: WorkTaxonomy): Promise<Work>
  workSettings(id: string, signal?: AbortSignal): Promise<WorkSettings>
  updateWorkSettings(id: string, revision: number, writingMode: WritingMode, signal?: AbortSignal): Promise<WorkSettings>
  stopForkPublication(id: string, signal?: AbortSignal): Promise<void>
  deleteWork(id: string, signal?: AbortSignal): Promise<void>
  /** 작품과 내 세계관의 1:1 연결(DEC-46). worldId가 null이면 해제한다. */
  linkWorldStudio(workId: string, worldId: string | null, signal?: AbortSignal): Promise<{ workId: string; worldId: string | null }>
  /** Fork가 자기 세계관 없이 이어받는 원작 세계관(읽기 전용, #365). 상한은 Fork 기준 회차이며 `upto`가 더 작으면 그 회차까지다. 이어받는 것이 없으면 null이다. */
  inheritedWorld(workId: string, upto?: number, signal?: AbortSignal): Promise<InheritedWorld | null>
  /** 이어받는 원작 세계관의 카드·관계를 Fork 작가 소유의 새 세계관으로 복사해 연결한다(독립, #583). 새 세계관 id를 돌려주고, 거절(이어받을 것 없음 409·관계 상태 불명 503)은 서버 문구로 던진다. */
  detachInheritedWorld(workId: string): Promise<{ workId: string; worldId: string }>
  save(id: string, draft: Draft): Promise<Draft>
  publish(id: string, revision: number, rightsConfirmed: boolean, allowFork: boolean, allowForkPublication?: boolean, versionId?: string): Promise<Work>
  /** `summary`면 저장 버전 본문을 비운다(개요 대시보드용). */
  history(id: string, signal?: AbortSignal, view?: 'summary'): Promise<History>
  setPublicationVisibility(id:string,number:number,revision:number,visible:boolean,rightsConfirmed:boolean,signal?:AbortSignal):Promise<WritingEpisode>
  policy(id: string, revision: number, allowFork: boolean, allowForkPublication: boolean): Promise<Work>
  fork(id: string, episode: number, title: string, direction: string): Promise<Work>
  propose(id: string, revision: number, prompt: string, consent: boolean, signal?: AbortSignal, episode?:number, character?:string): Promise<Proposal>
  accept(id: string, pid: string, revision: number): Promise<Draft>
  world(id:string,signal?:AbortSignal):Promise<World>
  createWorldCheckpoint(id: string, signal?: AbortSignal): Promise<WorldCheckpoint>
  worldCheckpoints(id: string, signal?: AbortSignal): Promise<WorldCheckpointSummary[]>
  worldCheckpoint(id: string, checkpointId: string, signal?: AbortSignal): Promise<WorldCheckpoint>
  saveSetting(id:string,sid:string,revision:number,setting:SettingInput,sourceToken:string):Promise<World>
  commitSetting(id:string,sid:string,revision:number):Promise<World>
  revertSetting(id:string,sid:string,revision:number,versionId:string,signal?:AbortSignal):Promise<World>
  decideChange(id:string,revision:number,changeId:string,decision:'apply'|'reject'):Promise<World>
  context(id:string,episode:number,query:string,character:string,publicView:boolean):Promise<StoryContext>
  episodeWorldBasis(id: string, number: number, signal?: AbortSignal): Promise<EpisodeWorldBasis>
  chooseEpisodeWorldBasis(id: string, number: number, choice: EpisodeWorldBasisChoice, signal?: AbortSignal): Promise<EpisodeWorldBasis>
  worldBasisVersions(worldId: string, signal?: AbortSignal): Promise<WorldBasisVersion[]>
  worldBasisCards(worldId: string, revisionId: string, signal?: AbortSignal): Promise<WorldBasisCard[]>
  confirmWorldBasisVersion(worldId: string, expectedDraftRevision: number, key: string, signal?: AbortSignal): Promise<string>
}
