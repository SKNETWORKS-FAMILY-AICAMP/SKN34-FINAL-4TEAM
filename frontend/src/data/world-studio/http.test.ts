import {afterEach,beforeEach,expect,it,vi} from 'vitest'
import '../../test/testLocks'
import {login} from '../api/auth'
import {HttpWorldStudioRepository} from './HttpWorldStudioRepository'
import {authorEdit,cardRevealEpisode,newSetting,RELATION_FROM_ERROR,type StudioWorld} from '../../domain/entities/studioWorld'
import {cardTypeOf} from '../../domain/entities/studioCards'
import {readFileSync} from 'node:fs'

const id=crypto.randomUUID()
const a={...newSetting(),item:{...newSetting().item,id:crypto.randomUUID(),kind:'entity' as const,entityType:'character',title:'가',text:'원문\n보존'}}
const b={...a,item:{...a.item,id:crypto.randomUUID(),title:'나'}}
const relation={...newSetting(),item:{...newSetting().item,id:crypto.randomUUID(),kind:'relation' as const,title:'신뢰와 경계',text:'원문 관계',subjectId:a.item.id,targetId:b.item.id,predicate:'custom_emotion',polarity:'denied' as const}}
const wire=(version=2)=>({worldId:id,draftRevision:version,currentRevisionId:null,baseWorldRevisionId:null,name:'세계관',description:'설명',cards:[a,b].map(row=>({id:row.item.id,title:row.item.title,body:row.item.text,cardType:'character',areaCode:row.item.category,classification:row.userCategory,aliases:[],tags:row.tags,semanticMetadata:{studio:row},visibility:'private',lifecycle:'active'})),relationships:[{id:relation.item.id,sourceCardId:a.item.id,targetCardId:b.item.id,category:'emotional',body:relation.item.text,label:relation.item.title,direction:'directed',polarity:'denied',semanticMetadata:{studio:relation},lifecycle:'active'}],relationshipVersion:4,relationshipStatus:'current'})
beforeEach(async()=>{
 vi.stubGlobal('fetch',vi.fn(async(path:string)=>path.endsWith('/csrf')?Response.json({csrfToken:'studio-csrf'}):Response.json({accessToken:'studio-bearer',user:{id:'writer',email:'writer@example.invalid',nickname:'writer',operator:false}})))
 await login('writer@example.invalid','test-password')
})
afterEach(()=>vi.unstubAllGlobals())
async function prepared(fetcher:typeof fetch,episode?:number,empty=false){
 let priming=true
 const repo=new HttpWorldStudioRepository((path,init)=>priming?Promise.resolve(Response.json(empty?{...wire(),cards:[],relationships:[]}:wire())):fetcher(path,init))
 await repo.read(id,undefined,episode);priming=false
 return repo
}
it('대형 세계관 변경은 같은 회차 기준의 변경 카드만 보낸다',async()=>{
 const base=wire(),cards=Array.from({length:1001},(_,i)=>({...base.cards[0],id:crypto.randomUUID(),title:`카드 ${i}`,semanticMetadata:{}}))
 const response={...base,cards,relationships:[]}
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json(response)).mockImplementationOnce(async(_path,init)=>{
  const body=JSON.parse(String(init.body)),updates=new Map(body.cards.map((c:{id:string})=>[c.id,c]))
  return Response.json({...response,draftRevision:3,cards:cards.map(c=>updates.get(c.id)??c)})
 })
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
 const changed={...loaded,settings:loaded.settings.map((s,i)=>i===0?{...s,item:{...s.item,title:'변경'}}:s)}
 const saved=await repo.saveStudio(changed)
 const raw=fetcher.mock.calls[1][1].body,body=JSON.parse(raw)
 expect(body.replace).toBe(false);expect(body.cards).toHaveLength(1);expect(body.cards[0]).toMatchObject({id:cards[0].id,title:'변경',lifecycle:'active'})
 expect(body.relationships).toEqual([]);expect(new TextEncoder().encode(raw).length).toBeLessThan(2_000_000)
 expect(saved.settings).toHaveLength(1001);expect(saved.settings[0].item.title).toBe('변경')
})
it('템플릿 형식의 카드 만 장과 관계 천 개 이상을 원문 그대로 읽는다',async()=>{
 const base=wire(), cards=Array.from({length:10000},(_,i)=>{
  const item={...a.item,id:crypto.randomUUID(),title:`설정 ${i}`,text:`# 원문 ${i}\n출처: 자료`}
  return {...base.cards[0],id:item.id,title:item.title,body:item.text,semanticMetadata:{studio:{...a,templateOrder:i,item}}}
 })
 const relationships=Array.from({length:1001},(_,i)=>{
  const item={...relation.item,id:crypto.randomUUID(),subjectId:cards[i].id,targetId:cards[i+1].id}
  return {...base.relationships[0],id:item.id,sourceCardId:item.subjectId,targetCardId:item.targetId,semanticMetadata:{studio:{...relation,item}}}
 })
 const loaded=await new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json({...base,cards,relationships}))).read(id)
 expect(loaded.settings).toHaveLength(11001)
 expect(loaded.settings[9999].item.text).toBe('# 원문 9999\n출처: 자료')
 expect(loaded.settings[11000].item.targetId).toBe(cards[1001].id)
}, 20000)
it('조회 기준이 없거나 revision 또는 회차가 다르면 저장하지 않는다',async()=>{
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(wire()))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id,undefined,2)
 await expect(repo.saveStudio({...loaded,version:3},undefined,2)).rejects.toThrow('기준')
 await expect(repo.saveStudio(loaded,undefined,3)).rejects.toThrow('기준')
 expect(fetcher).toHaveBeenCalledTimes(1)
})
it('변경 없음과 삭제는 전체 교체 없이 명시적으로 보낸다',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json(wire())).mockResolvedValueOnce(Response.json(wire(3)))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
 await repo.saveStudio({...loaded,settings:loaded.settings.filter(s=>s.item.id!==b.item.id&&s.item.id!==relation.item.id)})
 const body=JSON.parse(fetcher.mock.calls[1][1].body)
 expect(body.replace).toBe(false);expect(body.cards).toHaveLength(1);expect(body.cards[0]).toMatchObject({id:b.item.id,lifecycle:'removed'})
 expect(body.relationships).toHaveLength(1);expect(body.relationships[0]).toMatchObject({id:relation.item.id,lifecycle:'removed'})
})
it('요청 한도를 초과하는 변경은 전송 전에 거절한다',async()=>{
 const fetcher=vi.fn().mockResolvedValue(Response.json({...wire(),cards:[],relationships:[]}))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
 const settings=Array.from({length:1001},()=>newSetting())
 await expect(repo.saveStudio({...loaded,settings})).rejects.toThrow('한도')
 expect(fetcher).toHaveBeenCalledTimes(1)
})
it('변경 없는 저장과 관계 수정은 각 차분만 보낸다',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json(wire())).mockResolvedValueOnce(Response.json(wire(3))).mockResolvedValueOnce(Response.json(wire(4)))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
 const saved=await repo.saveStudio(loaded)
 expect(JSON.parse(fetcher.mock.calls[1][1].body)).toMatchObject({replace:false,cards:[],relationships:[]})
 await repo.saveStudio({...saved,settings:saved.settings.map(s=>s.item.id===relation.item.id?{...s,item:{...s.item,text:'새 관계'}}:s)})
 const body=JSON.parse(fetcher.mock.calls[2][1].body)
 expect(body.cards).toEqual([]);expect(body.relationships).toHaveLength(1);expect(body.relationships[0]).toMatchObject({id:relation.item.id,body:'새 관계',lifecycle:'active'})
})
it('2MB를 넘는 변경은 전송 전에 거절하고 후속 저장을 잠그지 않는다',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json(wire())).mockResolvedValueOnce(Response.json(wire(3)))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
 const oversized={...loaded,settings:loaded.settings.map((s,i)=>i===0?{...s,item:{...s.item,text:'가'.repeat(700000)}}:s)}
 await expect(repo.saveStudio(oversized)).rejects.toThrow('크기 한도')
 expect(fetcher).toHaveBeenCalledTimes(1)
 await repo.saveStudio(loaded)
 expect(fetcher).toHaveBeenCalledTimes(2)
})
it('요청 크기 계산은 숫자를 서로게이트로 취급하지 않는다',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json(wire())).mockResolvedValueOnce(Response.json(wire(3)))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
 const changed={...loaded,settings:loaded.settings.map((s,i)=>i===0?{...s,item:{...s.item,text:'0'.repeat(990000)}}:s)}
 await repo.saveStudio(changed)
 const body=fetcher.mock.calls[1][1].body
 expect(new TextEncoder().encode(body).length).toBeLessThan(1_999_000)
 expect(fetcher).toHaveBeenCalledTimes(2)
})
it('서로게이트는 서버 이스케이프를 고려해 요청 전에 크기를 검사한다',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json(wire()))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
 const changed={...loaded,settings:loaded.settings.map((s,i)=>i===0?{...s,item:{...s.item,text:'😀'.repeat(100000)}}:s)}
 await expect(repo.saveStudio(changed)).rejects.toThrow('크기 한도')
 expect(fetcher).toHaveBeenCalledTimes(1)
})
it('조회 없이 저장하지 않는다',async()=>{
 const fetcher=vi.fn(),repo=new HttpWorldStudioRepository(fetcher)
 await expect(repo.saveStudio({id,name:'세계관',description:'설명',version:2,settings:[],analysis:null})).rejects.toThrow('기준')
 expect(fetcher).not.toHaveBeenCalled()
})
it('응답 유실 후 새 revision을 읽어도 원래 차분과 key로 재시도한다',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json(wire())).mockRejectedValueOnce(new TypeError('network')).mockResolvedValueOnce(Response.json(wire(3))).mockResolvedValueOnce(Response.json(wire(3)))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
 const changed={...loaded,settings:loaded.settings.map((s,i)=>i===0?{...s,item:{...s.item,title:'수정'}}:s)}
 await expect(repo.saveStudio(changed)).rejects.toThrow('network')
 await repo.read(id)
 await expect(repo.saveStudio({...changed,name:'다른 입력'})).rejects.toThrow('같은 입력')
 await repo.saveStudio(changed)
 expect(fetcher.mock.calls[3][1].body).toBe(fetcher.mock.calls[1][1].body)
})
it('운영자가 추가한 카드 카테고리 코드의 카드는 entity 종류와 같은 코드로 읽고 저장 본문에도 그 코드를 싣는다',async()=>{
 const response=wire();response.cards[0].cardType='category-09';response.cards[0].semanticMetadata={} as typeof response.cards[0]['semanticMetadata']
 const fetcher=vi.fn().mockImplementation(async(_path:string,init:RequestInit)=>Response.json({...response,draftRevision:init.method==='GET'?2:3}))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
 expect(loaded.settings[0].item).toMatchObject({kind:'entity',entityType:'category-09'})
 expect(cardTypeOf(loaded.settings[0].item)).toBe('category-09')
 await repo.saveStudio({...loaded,settings:loaded.settings.map((s,i)=>i===0?{...s,item:{...s.item,title:'수정'}}:s)})
 expect(JSON.parse(fetcher.mock.calls[1][1].body).cards.find((c:{id:string})=>c.id===loaded.settings[0].item.id).cardType).toBe('category-09')
})
it('reads legacy canonical cards without studio metadata and keeps their text',async()=>{
 const response=wire();response.cards[0].semanticMetadata={} as typeof response.cards[0]['semanticMetadata']
 const repo=new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json(response)))
 const loaded=await repo.read(id)
 expect(loaded.settings[0].item.text).toBe(a.item.text)
 expect(loaded.settings[0].item.entityType).toBe('character')
 expect(loaded.settings[0].item.decision).toBe('approved')
})
it('orders template cards by their preserved template order rather than UUID',async()=>{
 const response=wire();response.relationships=[]
 const cards=response.cards.map((c,i)=>({...c,semanticMetadata:{studio:{...c.semanticMetadata.studio,templateOrder:10-i*8}}}))
 const fetcher=vi.fn().mockImplementation(async(_path:string,init:RequestInit)=>Response.json({...response,cards,draftRevision:init.method==='GET'?2:3}))
 const repo=new HttpWorldStudioRepository(fetcher)
 const loaded=await repo.read(id)
 expect(loaded.settings.map(s=>s.item.id)).toEqual([b.item.id,a.item.id])
 await repo.saveStudio(loaded)
 const body=JSON.parse(fetcher.mock.calls[1][1].body)
 expect(body.cards).toEqual([])
})
it('reads real template cards with GenreTemplateRepair payloads and soul metadata',async()=>{
 const templates: {worldId:string;name:string;description:string;cards:{id:string;title:string;body:string;cardType:string;soul?:string|null}[]}[]=JSON.parse(readFileSync(new URL('../../../../backend/content-service/src/main/resources/genre-templates.json',import.meta.url),'utf8'))
 for(const t of templates){
  const response={...wire(),worldId:t.worldId,name:t.name,description:t.description,relationships:[],cards:t.cards.map((c,index)=>{
   const entity=!['rule','event'].includes(c.cardType),areaCode=c.cardType==='event'?'history':'basic'
   const item={id:c.id,kind:entity?'entity':c.cardType,title:c.title,text:c.body,category:areaCode,topics:[],entityType:entity?c.cardType:null,
    subjectId:null,targetId:null,predicate:null,polarity:'asserted',relatedIds:[],condition:'',timeText:'',afterId:null,orderEvidence:[],evidence:[],origin:'author_input',authorText:c.body,decision:'approved'}
   return {id:c.id,title:c.title,body:c.body,cardType:c.cardType,areaCode,classification:'',aliases:[],tags:[],semanticMetadata:{studio:{userCategory:'',tags:[],aliases:[],templateOrder:index,item},...(c.cardType==='character'&&c.soul?{characterDocs:{soul:c.soul,goal:'',episodes:{}}}:{})},visibility:'public',lifecycle:'active'}
  })}
  const result=await new HttpWorldStudioRepository(vi.fn().mockImplementation(async()=>Response.json(response))).read(t.worldId)
  expect(result.settings.map(s=>s.item.text)).toEqual(t.cards.map(c=>c.body))
  expect(result.settings.map(s=>s.templateOrder)).toEqual(t.cards.map((_,i)=>i))
  expect(result.settings.map(s=>s.visibility)).toEqual(t.cards.map(()=> 'public'))
  for(let i=0;i<t.cards.length;i++)if(t.cards[i].cardType==='character'&&t.cards[i].soul)expect(result.settings[i].characterDocs?.soul).toBe(t.cards[i].soul)
 }
})
it('reads malformed studio from canonical fields',async()=>{
 const response=wire();response.cards[0].semanticMetadata={studio:{}} as typeof response.cards[0]['semanticMetadata']
 const loaded=await new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json(response))).read(id)
 expect(loaded.settings[0].item).toMatchObject({id:a.item.id,title:a.item.title,text:a.item.text,entityType:'character'})
})
it('canonical fields win while valid studio extras and allowed server metadata survive editing',async()=>{
 const response=wire()
 const card={...response.cards[0],title:'정본 제목',body:'정본 본문',classification:'분류',tags:['정본'],semanticMetadata:{studio:{...a,templateOrder:3,item:{...a.item,title:'옛 제목',text:'옛 본문',entityType:'location',timeText:'미래',relatedIds:[b.item.id]}},preprocessing:{source:'ai'},unknown:'비밀'}}
 const rel={...response.relationships[0],label:'정본 관계',body:'정본 설명',category:'structural',direction:'symmetric',semanticMetadata:{studio:{...relation,item:{...relation.item,predicate:'trusts',title:'옛 관계',text:'옛 설명'}},evidence:{source:'template'},unknown:'비밀'}}
 const data={...response,cards:[card,response.cards[1]],relationships:[rel]}
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json(data)).mockResolvedValueOnce(Response.json({...data,draftRevision:3}))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
 const c=loaded.settings.find(s=>s.item.id===a.item.id)!,r=loaded.settings.find(s=>s.item.id===relation.item.id)!
 expect(c).toMatchObject({userCategory:'분류',tags:['정본'],templateOrder:3,serverMetadata:{preprocessing:{source:'ai'}},item:{title:'정본 제목',text:'정본 본문',entityType:'character',timeText:'미래',relatedIds:[b.item.id]}})
 expect(r).toMatchObject({serverMetadata:{evidence:{source:'template'}},item:{title:'정본 관계',text:'정본 설명',predicate:'custom_relation',subjectId:a.item.id,targetId:b.item.id}})
 const changed={...loaded,settings:loaded.settings.map(s=>({...s,item:{...s.item,text:s.item.text+' 수정'}}))}
 await repo.saveStudio(changed)
 const body=JSON.parse(fetcher.mock.calls[1][1].body)
 expect(body.cards.find((x:{id:string})=>x.id===a.item.id).semanticMetadata).not.toHaveProperty('unknown')
 expect(body.relationships[0].semanticMetadata).toMatchObject({evidence:{source:'template'}})
 expect(body.relationships[0].semanticMetadata).not.toHaveProperty('unknown')
})
it('reads relation without studio and drops malformed metadata only',async()=>{
 const response=wire(),rel={...response.relationships[0],semanticMetadata:{evidence:{source:'template'},preprocessing:['x'],studio:'broken',unknown:'old'}}
 const loaded=await new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json({...response,relationships:[rel]}))).read(id)
 expect(loaded.settings[2]).toMatchObject({serverMetadata:{evidence:{source:'template'}},item:{id:relation.item.id,kind:'relation',predicate:'custom_emotion',subjectId:a.item.id,targetId:b.item.id}})
 expect(Object.keys(loaded.settings[2].serverMetadata??{})).toEqual(['evidence'])
})
it('reads a world MCP can save: unknown keys, no metadata and relations without direction, polarity or category',async()=>{
 const response=wire(),extra=crypto.randomUUID(),gone=crypto.randomUUID()
 const cards=[{...response.cards[0],semanticMetadata:{color:'red'}},{...response.cards[1],semanticMetadata:{studio:'red'}},
  {...response.cards[0],id:extra,title:'셋',semanticMetadata:{note:'red'}},{...response.cards[0],id:gone,title:'지운 카드',lifecycle:'removed',semanticMetadata:{color:'red'}}]
 const bare={...response.relationships[0],category:null,direction:null,polarity:null,semanticMetadata:{}}
 const loaded=await new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json({...response,cards,relationships:[bare]}))).read(id)
 expect(loaded.settings.map(s=>s.item.title)).toEqual([a.item.title,b.item.title,'셋',relation.item.title])
 expect(loaded.settings.some(s=>'serverMetadata' in s)).toBe(false)
 expect(loaded.settings[3]).toMatchObject({item:{kind:'relation',polarity:'asserted',predicate:'custom_relation_directed',subjectId:a.item.id,targetId:b.item.id}})
 expect(loaded.deletedTitles).toEqual({[gone]:'지운 카드'})
})
it('ignores a studio that belongs to another card or relation and keeps a relation kind that agrees with the server',async()=>{
 const response=wire(),studioOf=(predicate:string)=>({studio:{...relation,item:{...relation.item,predicate}}})
 const card={...response.cards[0],semanticMetadata:{studio:{...b,item:{...b.item,timeText:'남의 시간'}}}}
 const friend={...response.relationships[0],category:'structural',direction:'symmetric',polarity:'asserted',semanticMetadata:studioOf('friend_of')}
 const copied={...friend,id:crypto.randomUUID()}
 const loaded=await new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json({...response,cards:[card,response.cards[1]],relationships:[friend,copied]}))).read(id)
 expect(loaded.settings[0].item).toMatchObject({id:a.item.id,title:a.item.title,timeText:''})
 expect(loaded.settings[2].item.predicate).toBe('friend_of')
 expect(loaded.settings[3].item.predicate).toBe('custom_relation')
})
it('rebuilds the kind from the server card type when the studio disagrees and keeps the other studio values',async()=>{
 const response=wire()
 const card={...response.cards[0],semanticMetadata:{studio:{...a,item:{...a.item,kind:'note',entityType:null,semanticType:'fact',timeText:'미래'}}}}
 const loaded=await new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json({...response,cards:[card,response.cards[1]]}))).read(id)
 expect(loaded.settings[0].item).toMatchObject({kind:'entity',entityType:'character',timeText:'미래'})
 expect(loaded.settings[0].item).not.toHaveProperty('semanticType')
})
it('rebuilds a card from the canonical fields when its studio item says relation',async()=>{
 const response=wire()
 const card={...response.cards[1],cardType:'other',semanticMetadata:{studio:{...b,item:{...b.item,kind:'relation',entityType:null,semanticType:'fact'}}}}
 const loaded=await new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json({...response,cards:[response.cards[0],card]}))).read(id)
 expect(loaded.settings[1].item).toMatchObject({id:b.item.id,kind:'entity',entityType:'other'})
 expect(loaded.settings[1].item).not.toHaveProperty('semanticType')
})
it('loads only an authenticated coherent current graph with lossless relation metadata',async()=>{
 const fetcher=vi.fn().mockResolvedValue(Response.json(wire()))
 const controller=new AbortController()
 const loaded=await new HttpWorldStudioRepository(fetcher).read(id,controller.signal)
 expect(loaded.settings).toEqual([a,b,relation])
 expect(fetcher).toHaveBeenCalledWith(`/api/v1/world-studios/${id}`,expect.objectContaining({credentials:'same-origin',headers:expect.objectContaining({Authorization:'Bearer studio-bearer'})}))
 controller.abort();expect(fetcher.mock.calls[0][1].signal.aborted).toBe(true)
})
it('saves new cards and relations separately with CSRF and upsert',async()=>{
 const fetcher=vi.fn().mockResolvedValue(Response.json(wire(3)))
 const world:StudioWorld={id,name:'세계관',description:'설명',version:2,settings:[a,b,relation],analysis:null}
 const repo=await prepared(fetcher,undefined,true),saved=await repo.saveStudio(world)
 const [url,init]=fetcher.mock.calls[0],body=JSON.parse(init.body)
 expect(url).toBe(`/api/v1/world-studios/${id}/draft`)
 expect(init.headers).toEqual(expect.objectContaining({Authorization:'Bearer studio-bearer','X-CSRF-TOKEN':'studio-csrf'}))
 expect(body).toMatchObject({expectedDraftRevision:2,replace:false,cards:expect.any(Array),relationships:[expect.objectContaining({id:relation.item.id,body:'원문 관계',direction:'directed',polarity:'denied'})]})
 expect(body.cards).toHaveLength(2);expect(body.cards.some((c:{id:string})=>c.id===relation.item.id)).toBe(false)
 expect(saved.version).toBe(3)
})
it('retries the exact key and body after ambiguous failure and will not replace a pending input',async()=>{
 const fetcher=vi.fn().mockRejectedValueOnce(new TypeError('network')).mockResolvedValueOnce(Response.json(wire(3)))
 const repo=await prepared(fetcher),world:StudioWorld={id,name:'세계관',description:'설명',version:2,settings:[a,b,relation],analysis:null}
 await expect(repo.saveStudio(world)).rejects.toThrow()
 await expect(repo.saveStudio({...world,name:'different'})).rejects.toThrow('같은 입력')
 await repo.saveStudio(world)
 expect(fetcher).toHaveBeenCalledTimes(2);expect(fetcher.mock.calls[1][1].body).toBe(fetcher.mock.calls[0][1].body)
})
it('allows corrected input after a definite validation rejection, but not after an ambiguous write',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json({code:'WORLD_INPUT_INVALID',detail:'입력 검증 실패'},{status:422})).mockResolvedValueOnce(Response.json({...wire(3),name:'수정'}))
 const repo=await prepared(fetcher),world:StudioWorld={id,name:'세계관',description:'설명',version:2,settings:[a,b,relation],analysis:null}
 await expect(repo.saveStudio(world)).rejects.toThrow('입력 검증 실패')
 expect((await repo.saveStudio({...world,name:'수정'})).name).toBe('수정')
 expect(JSON.parse(fetcher.mock.calls[1][1].body).key).not.toBe(JSON.parse(fetcher.mock.calls[0][1].body).key)
})
it('allows rereading and saving a fresh revision after an explicit no-write conflict',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json({code:'WORLD_WRITE_REJECTED',detail:'저장되지 않았습니다. 최신 상태를 다시 조회하세요.'},{status:409})).mockResolvedValueOnce(Response.json(wire(3))).mockResolvedValueOnce(Response.json({...wire(4),name:'수정'}))
 const repo=await prepared(fetcher),world:StudioWorld={id,name:'세계관',description:'설명',version:2,settings:[a,b,relation],analysis:null}
 await expect(repo.saveStudio(world)).rejects.toThrow('최신 상태')
 const fresh=await repo.read(id)
 expect((await repo.saveStudio({...fresh,name:'수정'})).version).toBe(4)
 const first=JSON.parse(fetcher.mock.calls[0][1].body),next=JSON.parse(fetcher.mock.calls[2][1].body)
 expect(next.expectedDraftRevision).toBe(3);expect(next.key).not.toBe(first.key)
})
it.each([
 [409,'WORLD_CONFLICT'],[409,'RELATIONSHIP_VERSION_MISMATCH'],[503,'RELATIONSHIP_WRITE_INCOMPLETE'],
 [503,'WORLD_WRITE_UNCONFIRMED'],[409,undefined],[503,'WORLD_WRITE_REJECTED'],
])('preserves the exact pending body for an ambiguous %s %s',async(status,code)=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json({code,detail:'저장 미확인'},{status})).mockResolvedValueOnce(Response.json(wire(3)))
 const repo=await prepared(fetcher),world:StudioWorld={id,name:'세계관',description:'설명',version:2,settings:[a,b,relation],analysis:null}
 await expect(repo.saveStudio(world)).rejects.toThrow('저장 미확인')
 await expect(repo.saveStudio({...world,version:3,name:'다른 입력'})).rejects.toThrow('같은 입력')
 await repo.saveStudio(world)
 expect(fetcher).toHaveBeenCalledTimes(2);expect(fetcher.mock.calls[1][1].body).toBe(fetcher.mock.calls[0][1].body)
})
it('propagates the caller cancellation signal to a mutation',async()=>{
 const fetcher=vi.fn().mockResolvedValue(Response.json(wire(3))),controller=new AbortController()
 const world:StudioWorld={id,name:'세계관',description:'설명',version:2,settings:[a,b,relation],analysis:null}
 await (await prepared(fetcher)).saveStudio(world,controller.signal)
 controller.abort();expect(fetcher.mock.calls[0][1].signal.aborted).toBe(true)
})
it('reuses the world UUID after a lost create response',async()=>{
 const fetcher=vi.fn().mockRejectedValueOnce(new TypeError('network')).mockImplementationOnce(async(_url:string,init:RequestInit)=>Response.json({...wire(0),worldId:JSON.parse(String(init.body)).id,cards:[],relationships:[],relationshipVersion:0}))
 const repo=new HttpWorldStudioRepository(fetcher)
 await expect(repo.create('세계관','설명')).rejects.toThrow()
 const created=await repo.create('세계관','설명')
 expect(created.id).toBe(JSON.parse(fetcher.mock.calls[0][1].body).id)
 expect(fetcher.mock.calls[1][1].body).toBe(fetcher.mock.calls[0][1].body)
})
it.each(['migration_required','not_recorded'])('does not render %s as an empty successful graph',async status=>{
 const repo=new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json({...wire(),relationships:[],relationshipStatus:status})))
 await expect(repo.read(id)).rejects.toThrow('응답')
})
it('미완료 관계 저장은 빈 관계를 거절하지 않고 incomplete로 읽는다',async()=>{
 const repo=new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json({...wire(),relationships:[],relationshipEpisodes:{},relationshipStatus:'incomplete',relationshipVersion:-1})))
 const loaded=await repo.read(id)
 expect(loaded.relationshipStatus).toBe('incomplete')
 expect(loaded.settings.filter(s=>s.item.kind==='relation')).toEqual([])
 expect(loaded.settings.map(s=>s.item.title)).toEqual(['가','나'])
 expect(loaded.name).toBe('세계관')
})
it('rejects another world and invalid relation endpoints instead of installing stale success',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json({...wire(),worldId:crypto.randomUUID()})).mockResolvedValueOnce(Response.json({...wire(),relationships:[{...wire().relationships[0],targetCardId:crypto.randomUUID()}]}))
 const repo=new HttpWorldStudioRepository(fetcher)
 await expect(repo.read(id)).rejects.toThrow();await expect(repo.read(id)).rejects.toThrow()
})
it.each([401,403,409,503])('preserves explicit server errors (%s), never falls back to memory',async status=>{
 const repo=new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json({detail:'미완료: 같은 입력을 보존하세요.'},{status})))
 await expect(repo.read(id)).rejects.toThrow()
})

it('원고 정체 후보와 첫 등장 회차를 공개 설정 없이 다시 저장한다',async()=>{
 const server=wire(), row=server.cards[0]
 const preprocessing={firstEpisode:1,identityCandidates:[{fromCardId:row.id,toCardId:server.cards[1].id,episode:3,quote:'가면의 정체가 드러났다.'}]}
 const cards=[{...row,semanticMetadata:{...row.semanticMetadata,preprocessing}},server.cards[1]]
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json({...server,cards})).mockResolvedValueOnce(Response.json({...server,cards,draftRevision:3}))
 const repo=new HttpWorldStudioRepository(fetcher), loaded=await repo.read(id)
 await repo.saveStudio({...loaded,settings:loaded.settings.map(s=>s.item.id===row.id?{...s,item:{...s.item,text:'수정'}}:s)})
 const saved=JSON.parse(fetcher.mock.calls[1][1].body).cards[0]
 expect(saved.semanticMetadata.preprocessing).toEqual(preprocessing)
 expect(saved.semanticMetadata.revealFromEpisode).toBeUndefined()
})

it.each(['directed','symmetric'] as const)('preserves 6-B partial metadata when editing %s relations',async direction=>{
 const generated=crypto.randomUUID(),analysisId=crypto.randomUUID(),candidateId=crypto.randomUUID()
 const preprocessing={semanticType:'goal',provenance:'ai_extraction',analysisId,candidateId,decisionSequence:2,basisDraftRevision:1,evidence:[{sourceId:'description',start:0,end:2,quote:'원문',quoteHash:'a'.repeat(64)}],condition:'조건',timeText:'미래',polarity:'asserted'}
 const server={...wire(),cards:[...wire().cards,{id:generated,title:'홍길동의 목표',body:'새 나라를 세우려 한다',cardType:'other',areaCode:'basic',classification:'',aliases:[],tags:[],semanticMetadata:{preprocessing,studio:{item:{id:generated,kind:'note',subjectId:a.item.id,relatedIds:[b.item.id]}}},visibility:'private',lifecycle:'active'}],relationships:[{...wire().relationships[0],direction,semanticMetadata:{preprocessing:{...preprocessing,semanticType:'relation'},studio:{item:{id:relation.item.id,kind:'note',subjectId:null,relatedIds:[]}}}}]}
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json(server)).mockResolvedValueOnce(Response.json({...server,draftRevision:3}))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
 expect(loaded.settings[2].item).toMatchObject({kind:'fact',subjectId:a.item.id,relatedIds:[b.item.id]})
 expect(loaded.settings[3].item).toMatchObject({kind:'relation',predicate:direction==='directed'?'custom_emotion':'preserved_emotion_symmetric',subjectId:a.item.id,targetId:b.item.id,polarity:'denied'})
 const changed={...loaded,settings:loaded.settings.map((row,i)=>i>=2?{...row,item:{...row.item,text:row.item.text+' 수정'}}:row)}
 const saved=await repo.saveStudio(changed),body=JSON.parse(fetcher.mock.calls[1][1].body)
 expect(body.cards).toHaveLength(1);expect(body.cards[0].semanticMetadata.preprocessing).toEqual(preprocessing)
 expect(body.relationships).toHaveLength(1);expect(body.relationships[0]).toMatchObject({category:'emotional',direction,polarity:'denied',body:'원문 관계 수정'})
 expect(body.relationships[0].semanticMetadata.preprocessing).toEqual({...preprocessing,semanticType:'relation'})
 expect(saved.settings[2].item.kind).toBe('fact')
 expect(saved.settings.slice(0,2)).toEqual([a,b])
})

const revisionId=crypto.randomUUID()
const confirmed=()=>({worldId:id,revisionId,revisionNo:1,name:'확정 이름',description:'확정 원문',parentRevisionId:null,restoredFromRevisionId:null,cards:wire().cards.map(card=>({versionId:crypto.randomUUID(),versionNo:1,restoredFromVersionId:null,card})),relationships:null,relationshipStatus:'not_recorded'})
it('reads immutable revision cards separately and refuses current relations in history',async()=>{
 const snapshot=confirmed(),fetcher=vi.fn().mockResolvedValueOnce(Response.json([{worldId:id,revisionId,revisionNo:1,name:'확정 이름',createdAt:'2026-11-11T00:00:00Z'}])).mockResolvedValueOnce(Response.json(snapshot)).mockResolvedValueOnce(Response.json({...snapshot,relationships:wire().relationships}))
 const repo=new HttpWorldStudioRepository(fetcher)
 expect(await repo.revisions(id)).toHaveLength(1)
 expect((await repo.revision(id,revisionId)).description).toBe('확정 원문')
 await expect(repo.revision(id,revisionId)).rejects.toThrow()
})
it('retains the exact confirmation key across response loss and repository recreation until acknowledged',async()=>{
 const values=new Map<string,string>();vi.stubGlobal('localStorage',{getItem:(k:string)=>values.get(k)??null,setItem:(k:string,v:string)=>values.set(k,v),removeItem:(k:string)=>values.delete(k)})
 const fetcher=vi.fn().mockRejectedValueOnce(new Error('response lost')).mockResolvedValueOnce(Response.json(confirmed()))
 let repo=new HttpWorldStudioRepository(fetcher)
 await expect(repo.confirm(id,2)).rejects.toThrow()
 repo=new HttpWorldStudioRepository(fetcher)
 await expect(repo.confirm(id,3)).rejects.toThrow('같은 입력')
 expect((await repo.confirm(id,2)).revisionId).toBe(revisionId)
 expect(fetcher.mock.calls[0][1].body).toBe(fetcher.mock.calls[1][1].body)
 expect(repo.pendingConfirmation(id)).toEqual({expectedDraftRevision:2,key:expect.any(String)})
 repo.acknowledgeConfirmation(id);expect(repo.pendingConfirmation(id)).toBeNull()
})

it('releases only a definitely rejected stale confirmation, allowing a deliberate new request on refreshed draft',async()=>{
 const values=new Map<string,string>();vi.stubGlobal('localStorage',{getItem:(k:string)=>values.get(k)??null,setItem:(k:string,v:string)=>values.set(k,v),removeItem:(k:string)=>values.delete(k)})
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json({code:'WORLD_CONFLICT',detail:'초안이 변경되었습니다.'},{status:409})).mockResolvedValueOnce(Response.json(confirmed()))
 const repo=new HttpWorldStudioRepository(fetcher)
 await expect(repo.confirm(id,2)).rejects.toThrow('변경');expect(repo.pendingConfirmation(id)).toBeNull()
 await repo.confirm(id,3);expect(JSON.parse(fetcher.mock.calls[1][1].body).key).not.toBe(JSON.parse(fetcher.mock.calls[0][1].body).key)
})

it('acknowledges only the current owner/world and creates a fresh key only on a later explicit confirmation',async()=>{
 const otherWorld=`storyfork:confirmation:writer:${crypto.randomUUID()}`
 const otherOwner=`storyfork:confirmation:other:${id}`
 const values=new Map([[otherWorld,'other-world-request'],[otherOwner,'other-owner-request']])
 vi.stubGlobal('localStorage',{getItem:(k:string)=>values.get(k)??null,setItem:(k:string,v:string)=>values.set(k,v),removeItem:(k:string)=>values.delete(k)})
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(confirmed()))
 const repo=new HttpWorldStudioRepository(fetcher)
 await repo.confirm(id,2)
 const original=repo.pendingConfirmation(id)
 repo.acknowledgeConfirmation(id)
 expect(values.get(otherWorld)).toBe('other-world-request');expect(values.get(otherOwner)).toBe('other-owner-request')
 expect(fetcher).toHaveBeenCalledTimes(1);expect(repo.pendingConfirmation(id)).toBeNull()
 await repo.confirm(id,4)
 expect(repo.pendingConfirmation(id)?.expectedDraftRevision).toBe(4)
 expect(repo.pendingConfirmation(id)?.key).not.toBe(original?.key)
})

// ── 세계관 단위 공개 설정(공개 범위·장르) ──────────────────────────────────────
const published=(over={})=>({worldId:id,visibility:'public',genre:'genre-01',publishedAt:'2026-11-12T01:02:03Z',listed:true,...over})
it('puts the publication change with CSRF and maps the 200 result',async()=>{
 const fetcher=vi.fn().mockResolvedValue(Response.json(published()))
 const controller=new AbortController()
 const result=await new HttpWorldStudioRepository(fetcher).setPublication(id,{visibility:'public',genre:'genre-01'},controller.signal)
 const [url,init]=fetcher.mock.calls[0]
 expect(url).toBe(`/api/v1/world-studios/${id}/publication`)
 expect(init.method).toBe('PUT')
 expect(init.headers).toEqual(expect.objectContaining({Authorization:'Bearer studio-bearer','X-CSRF-TOKEN':'studio-csrf'}))
 expect(JSON.parse(init.body)).toEqual({visibility:'public',genre:'genre-01'})
 expect(result).toEqual(published())
 controller.abort();expect(init.signal.aborted).toBe(true)
})
it('sends an unset genre as null and maps a private or unlisted result',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json(published({genre:null,listed:false}))).mockResolvedValueOnce(Response.json(published({visibility:'private',genre:null,publishedAt:null,listed:false})))
 const repo=new HttpWorldStudioRepository(fetcher)
 expect(await repo.setPublication(id,{visibility:'public',genre:null})).toMatchObject({visibility:'public',genre:null,listed:false})
 expect(JSON.parse(fetcher.mock.calls[0][1].body)).toEqual({visibility:'public',genre:null})
 expect(await repo.setPublication(id,{visibility:'private',genre:null})).toEqual(published({visibility:'private',genre:null,publishedAt:null,listed:false}))
})
it.each([
 [404,'WORLD_NOT_FOUND','세계관을 찾을 수 없습니다.'],[422,'WORLD_INPUT_INVALID','세계관 장르를 확인하세요.'],
])('reports the server detail when the publication change is rejected (%s)',async(status,code,detail)=>{
 const repo=new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json({code,detail},{status})))
 await expect(repo.setPublication(id,{visibility:'public',genre:'genre-14'})).rejects.toThrow(detail)
})
it('does not report success for a malformed publication result or another world',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json(published({visibility:'hidden'}))).mockResolvedValueOnce(Response.json(published({genre:7}))).mockResolvedValueOnce(Response.json(published({worldId:crypto.randomUUID()})))
 const repo=new HttpWorldStudioRepository(fetcher)
 for(let i=0;i<3;i++)await expect(repo.setPublication(id,{visibility:'public',genre:null})).rejects.toThrow('응답')
})
it('reads the world visibility and genre, and treats a response without them as private with no genre',async()=>{
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(wire()))
 const repo=new HttpWorldStudioRepository(fetcher)
 expect(await repo.read(id)).toMatchObject({visibility:'private',genre:null})
 fetcher.mockImplementation(async()=>Response.json({...wire(),visibility:'public',genre:'genre-14'}))
 expect(await repo.read(id)).toMatchObject({visibility:'public',genre:'genre-14'})
 fetcher.mockImplementation(async()=>Response.json({...wire(),visibility:'public',genre:7}))
 await expect(repo.read(id)).rejects.toThrow('응답')
})
it('maps the publication of each summary in the list and defaults an older summary to private',async()=>{
 const other=crypto.randomUUID()
 const row=(worldId:string,extra={})=>({worldId,name:'세계관',description:'',draftRevision:1,relationshipStatus:'current',...extra})
 const repo=new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json([row(id,{visibility:'public',genre:'genre-06'}),row(other)])))
 expect((await repo.listStudio()).map(w=>[w.id,w.visibility,w.genre])).toEqual([[id,'public','genre-06'],[other,'private',null]])
})
it('never sends the world publication with a draft save and keeps the one the server returns',async()=>{
 const fetcher=vi.fn().mockResolvedValue(Response.json({...wire(3),visibility:'public',genre:'genre-18'}))
 const world:StudioWorld={id,name:'세계관',description:'설명',version:2,settings:[a,b,relation],analysis:null,visibility:'private',genre:null}
 const saved=await (await prepared(fetcher)).saveStudio(world)
 const body=JSON.parse(fetcher.mock.calls[0][1].body)
 expect(body).not.toHaveProperty('visibility');expect(body).not.toHaveProperty('genre')
 expect(saved).toMatchObject({visibility:'public',genre:'genre-18'})
})

// ── 세계관 표지(소유자 업로드·교체·삭제·읽기, 계약: PUT·DELETE·GET /api/v1/world-studios/{id}/cover) ───
const png=()=>new File(['png-bytes'],'cover.png',{type:'image/png'})
it('reads hasCover of the world and of each summary, defaulting an older response to no cover',async()=>{
 const other=crypto.randomUUID()
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(wire()))
 const repo=new HttpWorldStudioRepository(fetcher)
 expect((await repo.read(id)).hasCover).toBe(false)
 fetcher.mockImplementation(async()=>Response.json({...wire(),hasCover:true}))
 expect((await repo.read(id)).hasCover).toBe(true)
 const row=(worldId:string,extra={})=>({worldId,name:'세계관',description:'',draftRevision:1,relationshipStatus:'current',...extra})
 fetcher.mockImplementation(async()=>Response.json([row(id,{hasCover:true}),row(other)]))
 expect((await repo.listStudio()).map(w=>[w.id,w.hasCover])).toEqual([[id,true],[other,false]])
 fetcher.mockImplementation(async()=>Response.json([row(id,{cardCount:4}),row(other)]))
 expect((await repo.listStudio()).map(w=>[w.id,w.cardCount])).toEqual([[id,4],[other,0]])
 fetcher.mockImplementation(async()=>Response.json({...wire(),hasCover:'yes'}))
 await expect(repo.read(id)).rejects.toThrow('응답')
})
it('uploads or replaces the cover as multipart file with Bearer and CSRF but no JSON content type',async()=>{
 const fetcher=vi.fn().mockResolvedValue(Response.json({worldId:id,hasCover:true}))
 const controller=new AbortController()
 await new HttpWorldStudioRepository(fetcher).setCover(id,png(),controller.signal)
 const [url,init]=fetcher.mock.calls[0]
 expect(url).toBe(`/api/v1/world-studios/${id}/cover`)
 expect(init.method).toBe('PUT')
 expect(init.headers).toEqual(expect.objectContaining({Authorization:'Bearer studio-bearer','X-CSRF-TOKEN':'studio-csrf'}))
 expect(init.headers).not.toHaveProperty('Content-Type') // multipart 경계는 브라우저가 붙인다
 expect(init.body).toBeInstanceOf(FormData)
 expect((init.body as FormData).get('file')).toMatchObject({name:'cover.png',type:'image/png'})
 controller.abort();expect(init.signal.aborted).toBe(true)
})
it('does not report an upload success for a malformed result or another world, and reports the server detail on rejection',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json({worldId:id,hasCover:false})).mockResolvedValueOnce(Response.json({worldId:crypto.randomUUID(),hasCover:true}))
  .mockResolvedValueOnce(Response.json({detail:'PNG·JPEG·WebP 이미지만 올릴 수 있어요.'},{status:422})).mockResolvedValueOnce(Response.json({detail:'세계관을 찾을 수 없습니다.'},{status:404}))
 const repo=new HttpWorldStudioRepository(fetcher)
 for(let i=0;i<2;i++)await expect(repo.setCover(id,png())).rejects.toThrow('응답')
 await expect(repo.setCover(id,png())).rejects.toThrow('PNG·JPEG·WebP 이미지만 올릴 수 있어요.')
 await expect(repo.setCover(id,png())).rejects.toThrow('세계관을 찾을 수 없습니다.')
})
it('deletes the cover with CSRF and accepts the 204 without a body',async()=>{
 const fetcher=vi.fn().mockResolvedValue(new Response(null,{status:204}))
 await expect(new HttpWorldStudioRepository(fetcher).removeCover(id)).resolves.toBeUndefined()
 const [url,init]=fetcher.mock.calls[0]
 expect([url,init.method]).toEqual([`/api/v1/world-studios/${id}/cover`,'DELETE'])
 expect(init.headers).toEqual(expect.objectContaining({Authorization:'Bearer studio-bearer','X-CSRF-TOKEN':'studio-csrf'}))
 const failing=new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json({detail:'세계관을 찾을 수 없습니다.'},{status:404})))
 await expect(failing.removeCover(id)).rejects.toThrow('세계관을 찾을 수 없습니다.')
})
it('reads the owner cover bytes with Bearer, and reports a missing or empty cover instead of an empty image',async()=>{
 const bytes=new Blob(['png-bytes'],{type:'image/png'})
 const fetcher=vi.fn().mockResolvedValueOnce(new Response(bytes,{status:200,headers:{'Content-Type':'image/png'}})).mockResolvedValueOnce(new Response(null,{status:404})).mockResolvedValueOnce(new Response(new Blob([]),{status:200}))
 const repo=new HttpWorldStudioRepository(fetcher)
 const blob=await repo.readCover(id)
 expect([blob.size,blob.type]).toEqual([9,'image/png'])
 const [url,init]=fetcher.mock.calls[0]
 expect([url,init.method]).toEqual([`/api/v1/world-studios/${id}/cover`,'GET'])
 expect(init.headers).toEqual(expect.objectContaining({Authorization:'Bearer studio-bearer'}))
 await expect(repo.readCover(id)).rejects.toThrow('표지를 찾을 수 없어요.')
 await expect(repo.readCover(id)).rejects.toThrow('확인할 수 없어요')
})
it('reads owner cover thumbnails with the size parameter',async()=>{
 const fetcher=vi.fn().mockResolvedValue(new Response(new Blob(['jpeg'],{type:'image/jpeg'}),{status:200}))
 const repo=new HttpWorldStudioRepository(fetcher)
 await repo.readCover(id,undefined,true)
 expect(fetcher.mock.calls[0][0]).toBe(`/api/v1/world-studios/${id}/cover?size=thumb`)
})
it('rejects a cover request for an id that is not a UUID before sending anything',async()=>{
 const fetcher=vi.fn()
 const repo=new HttpWorldStudioRepository(fetcher)
 await expect(repo.setCover('not-a-uuid',png())).rejects.toThrow()
 await expect(repo.removeCover('not-a-uuid')).rejects.toThrow()
 await expect(repo.readCover('not-a-uuid')).rejects.toThrow()
 expect(fetcher).not.toHaveBeenCalled()
})

// ── 설정 카드 대표 이미지(#401, 계약: POST·GET /api/v1/world-studios/{id}/card-images, 카드 semanticMetadata의 최상위 키 imageId) ───
const cardImageId=crypto.randomUUID()
it('uploads a card image as multipart file with Bearer and CSRF but no JSON content type and returns the new image id',async()=>{
 const fetcher=vi.fn().mockResolvedValue(Response.json({imageId:cardImageId,contentType:'image/png'},{status:201}))
 const controller=new AbortController()
 await expect(new HttpWorldStudioRepository(fetcher).uploadCardImage(id,png(),controller.signal)).resolves.toBe(cardImageId)
 const [url,init]=fetcher.mock.calls[0]
 expect(url).toBe(`/api/v1/world-studios/${id}/card-images`)
 expect(init.method).toBe('POST')
 expect(init.headers).toEqual(expect.objectContaining({Authorization:'Bearer studio-bearer','X-CSRF-TOKEN':'studio-csrf'}))
 expect(init.headers).not.toHaveProperty('Content-Type') // multipart 경계는 브라우저가 붙인다
 expect(init.body).toBeInstanceOf(FormData)
 expect((init.body as FormData).get('file')).toMatchObject({name:'cover.png',type:'image/png'})
 controller.abort();expect(init.signal.aborted).toBe(true)
})
it('does not report a card image upload for a malformed result and reports the server detail on rejection',async()=>{
 const fetcher=vi.fn()
  .mockResolvedValueOnce(Response.json({imageId:'not-a-uuid',contentType:'image/png'},{status:201}))
  .mockResolvedValueOnce(Response.json({contentType:'image/png'},{status:201}))
  .mockResolvedValueOnce(Response.json({code:'WORLD_INPUT_INVALID',detail:'PNG·JPEG·WebP 이미지만 올릴 수 있어요.'},{status:422}))
  .mockResolvedValueOnce(Response.json({detail:'세계관을 찾을 수 없습니다.'},{status:404}))
 const repo=new HttpWorldStudioRepository(fetcher)
 for(let i=0;i<2;i++)await expect(repo.uploadCardImage(id,png())).rejects.toThrow('응답')
 await expect(repo.uploadCardImage(id,png())).rejects.toThrow('PNG·JPEG·WebP 이미지만 올릴 수 있어요.')
 await expect(repo.uploadCardImage(id,png())).rejects.toThrow('세계관을 찾을 수 없습니다.')
})
it('reads the owner card image bytes with Bearer, and reports a missing, failed or empty image instead of an empty one',async()=>{
 const bytes=new Blob(['png-bytes'],{type:'image/png'})
 const fetcher=vi.fn().mockResolvedValueOnce(new Response(bytes,{status:200,headers:{'Content-Type':'image/png'}})).mockResolvedValueOnce(new Response(null,{status:404})).mockResolvedValueOnce(new Response(null,{status:500})).mockResolvedValueOnce(new Response(new Blob([]),{status:200}))
 const repo=new HttpWorldStudioRepository(fetcher)
 const blob=await repo.readCardImage(id,cardImageId)
 expect([blob.size,blob.type]).toEqual([9,'image/png'])
 const [url,init]=fetcher.mock.calls[0]
 expect([url,init.method]).toEqual([`/api/v1/world-studios/${id}/card-images/${cardImageId}`,'GET'])
 expect(init.headers).toEqual(expect.objectContaining({Authorization:'Bearer studio-bearer'}))
 await expect(repo.readCardImage(id,cardImageId)).rejects.toThrow('이미지를 찾을 수 없어요.')
 await expect(repo.readCardImage(id,cardImageId)).rejects.toThrow('이미지를 불러오지 못했어요.')
 await expect(repo.readCardImage(id,cardImageId)).rejects.toThrow('확인할 수 없어요')
})
it('rejects a card image request for a world or image id that is not a UUID before sending anything',async()=>{
 const fetcher=vi.fn()
 const repo=new HttpWorldStudioRepository(fetcher)
 await expect(repo.uploadCardImage('not-a-uuid',png())).rejects.toThrow()
 await expect(repo.readCardImage('not-a-uuid',cardImageId)).rejects.toThrow()
 await expect(repo.readCardImage(id,'not-a-uuid')).rejects.toThrow()
 expect(fetcher).not.toHaveBeenCalled()
})
/** 첫 카드의 semanticMetadata에 최상위 imageId가 실린 응답(서버는 초안 저장이 보낸 값을 그대로 보존한다). */
const withCardImage=(value:unknown=cardImageId)=>{const w=wire();return {...w,cards:w.cards.map((c,i)=>i?c:{...c,semanticMetadata:{...c.semanticMetadata,imageId:value}})}}
it('reads the top-level imageId of a card into the row and writes it back to the same top-level key only for that card',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json(withCardImage())).mockResolvedValueOnce(Response.json(wire(3)))
 const repo=new HttpWorldStudioRepository(fetcher)
 const loaded=await repo.read(id)
 expect(loaded.settings).toEqual([{...a,imageId:cardImageId},b,relation])
 expect(loaded.settings[0]).not.toHaveProperty('serverMetadata') // 행 필드가 정본이라 서버 메타데이터에 남기지 않는다
 await repo.saveStudio({...loaded,settings:loaded.settings.map((s,i)=>i===0?{...s,item:{...s.item,text:'고침'}}:s)})
 const body=JSON.parse(fetcher.mock.calls[1][1].body)
 expect(body.cards[0].semanticMetadata).toMatchObject({imageId:cardImageId})
 expect(body.cards[0].semanticMetadata.studio).not.toHaveProperty('imageId') // studio 안이 아니라 최상위 키
 expect(body.cards).toHaveLength(1)
})
it('does not resurrect a removed image: a row without imageId is written without the key even though the server had sent one',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json(withCardImage())).mockResolvedValueOnce(Response.json(wire(3)))
 const repo=new HttpWorldStudioRepository(fetcher)
 const loaded=await repo.read(id)
 await repo.saveStudio({...loaded,settings:loaded.settings.map(({imageId:_removed,...row})=>row)})
 expect(JSON.parse(fetcher.mock.calls[1][1].body).cards[0].semanticMetadata).not.toHaveProperty('imageId')
})
it('drops a malformed imageId instead of failing the whole read, so the next save does not send it back',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json(withCardImage('not-a-uuid'))).mockResolvedValueOnce(Response.json(wire(3)))
 const repo=new HttpWorldStudioRepository(fetcher)
 const loaded=await repo.read(id)
 expect(loaded.settings[0]).not.toHaveProperty('imageId')
 await repo.saveStudio(loaded)
 expect(JSON.parse(fetcher.mock.calls[1][1].body).cards).toEqual([])
})

// ── 세계관에 연결된 소설(DEC-46 1:1 연결, 서버 응답의 linkedWorkId) ───
it('reads linkedWorkId of the world, of a draft save response and of each summary, defaulting an older response to null',async()=>{
 const other=crypto.randomUUID()
 const fetcher=vi.fn().mockImplementation(async()=>Response.json({...wire(),linkedWorkId:'work-1'}))
 const repo=new HttpWorldStudioRepository(fetcher)
 expect((await repo.read(id)).linkedWorkId).toBe('work-1')
 fetcher.mockImplementation(async()=>Response.json(wire()))
 expect((await repo.read(id)).linkedWorkId).toBeNull()
 fetcher.mockImplementation(async()=>Response.json({...wire(3),linkedWorkId:'work-1'}))
 const world:StudioWorld={id,name:'세계관',description:'설명',version:2,settings:[a,b,relation],analysis:null}
 expect((await repo.saveStudio(world)).linkedWorkId).toBe('work-1')
 const row=(worldId:string,extra={})=>({worldId,name:'세계관',description:'',draftRevision:1,relationshipStatus:'current',...extra})
 fetcher.mockImplementation(async()=>Response.json([row(id,{linkedWorkId:'work-1'}),row(other,{linkedWorkId:null}),row(crypto.randomUUID())]))
 expect((await repo.listStudio()).map(w=>w.linkedWorkId)).toEqual(['work-1',null,null])
 fetcher.mockImplementation(async()=>Response.json({...wire(),linkedWorkId:7}))
 await expect(repo.read(id)).rejects.toThrow('응답')
})

// ── 카드 단위 공개·독자 공개 회차·가져온 출처(DEC-46): 카드 visibility 필드와 semanticMetadata 최상위 키 ───
const from={worldId:crypto.randomUUID(),worldName:'원본 세계',authorNickname:'원작자',revisionNo:3,cardId:crypto.randomUUID()}
/** 서버 카드 한 장을 덮어쓴 응답. 첫 카드(가)만 바꾼다. */
const wireWith=(card:Record<string,unknown>,version=2)=>{const value=wire(version);return {...value,cards:[{...value.cards[0],...card},value.cards[1]]}}
const savedBody=async(settings:StudioWorld['settings'])=>{
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(wire(3)))
 await (await prepared(fetcher,undefined,true)).saveStudio({id,name:'세계관',description:'설명',version:2,settings,analysis:null})
 return JSON.parse(fetcher.mock.calls[0][1].body) as {cards:{body:string;cardType:string;visibility:string;semanticMetadata:Record<string,unknown>&{studio:Record<string,unknown>}}[]}
}
it('saves each card visibility from its row and keeps the reader reveal episode and import source as top-level metadata, never inside studio',async()=>{
 const body=await savedBody([{...a,visibility:'public',revealFromEpisode:3,importedFrom:from},b,relation])
 expect(body.cards.map(c=>c.visibility)).toEqual(['public','private']) // 값이 없는 카드는 비공개다
 expect(body.cards[0].semanticMetadata).toMatchObject({revealFromEpisode:3,importedFrom:from})
 expect(Object.keys(body.cards[0].semanticMetadata.studio).sort()).toEqual(['item','tags','userCategory'])
 expect(Object.keys(body.cards[1].semanticMetadata)).toEqual(['studio']) // 값이 없으면 키를 넣지 않는다
})
it('reads a public card, its reader reveal episode and import source into row fields and leaves a private card without them',async()=>{
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(wireWith({visibility:'public',semanticMetadata:{studio:a,revealFromEpisode:3,importedFrom:from}})))
 const loaded=await new HttpWorldStudioRepository(fetcher).read(id)
 expect(loaded.settings[0]).toEqual({...a,visibility:'public',revealFromEpisode:3,importedFrom:from})
 expect(Object.keys(loaded.settings[0])).not.toContain('serverMetadata') // 두 키는 행 필드가 정본이라 서버 메타데이터로 남기지 않는다
 expect(Object.keys(loaded.settings[1]).sort()).toEqual(['item','tags','userCategory'])
})
it.each([['3'],[0],[-1],[1.5],[null]])('drops a malformed reader reveal episode (%j) and a malformed import source without failing the load',async(revealFromEpisode)=>{
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(wireWith({semanticMetadata:{studio:a,revealFromEpisode,importedFrom:{...from,revisionNo:'3'}}})))
 expect((await new HttpWorldStudioRepository(fetcher).read(id)).settings).toEqual([a,b,relation])
})
it('treats the row as the source of truth: a cleared reveal episode or import source is not revived from other server metadata on the next save',async()=>{
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(wireWith({visibility:'public',semanticMetadata:{studio:a,kept:'서버 값',revealFromEpisode:3,importedFrom:from}})))
 const [row]=(await new HttpWorldStudioRepository(fetcher).read(id)).settings
 expect(row).toMatchObject({visibility:'public',revealFromEpisode:3,importedFrom:from})
 expect(row.serverMetadata).toBeUndefined()
 const kept=(await savedBody([row,b,relation])).cards[0]
 expect([kept.visibility,kept.semanticMetadata.kept,kept.semanticMetadata.revealFromEpisode,kept.semanticMetadata.importedFrom]).toEqual(['public',undefined,3,from]) // 그대로 저장하면 그대로 보낸다
 const {visibility:_visibility,revealFromEpisode:_reveal,importedFrom:_from,...cleared}=row
 const sent=(await savedBody([cleared,b,relation])).cards[0]
 expect(sent.visibility).toBe('private')
 expect(Object.keys(sent.semanticMetadata).sort()).toEqual(['studio'])
 expect((await savedBody([{...row,revealFromEpisode:5},b,relation])).cards[0].semanticMetadata.revealFromEpisode).toBe(5)
})
it('sends old reveal/visibility combinations back exactly as read (DEC-53 computes them on read), never rewriting a card the author did not touch',async()=>{
  // 옛 공개 카드(공개 + 회차 없음)는 읽을 때 1화로 계산하므로 회차 값을 만들어 쓰지 않고 그대로 다시 보낸다.
  const oldPublic=vi.fn().mockImplementation(async()=>Response.json(wireWith({visibility:'public',semanticMetadata:{studio:a}})))
  const [legacy]=(await new HttpWorldStudioRepository(oldPublic).read(id)).settings
  expect(legacy).toEqual({...a,visibility:'public'})
  const sentPublic=(await savedBody([legacy,b,relation])).cards[0]
  expect([sentPublic.visibility,Object.keys(sentPublic.semanticMetadata)]).toEqual(['public',['studio']])
  // 비공개 + 회차 N도 읽은 그대로다: 회차 값만 행에 올라오고 visibility는 새 화면이 만지기 전에는 맞춰 쓰지 않는다.
  const revealOnly=vi.fn().mockImplementation(async()=>Response.json(wireWith({visibility:'private',semanticMetadata:{studio:a,revealFromEpisode:3}})))
  const [numbered]=(await new HttpWorldStudioRepository(revealOnly).read(id)).settings
  expect(numbered).toEqual({...a,revealFromEpisode:3})
  const sentNumbered=(await savedBody([numbered,b,relation])).cards[0]
  expect([sentNumbered.visibility,sentNumbered.semanticMetadata.revealFromEpisode]).toEqual(['private',3])
})
it.each([['3'],[0],[-1],[1.5],[2147483648],[null]])('reads a public card whose reveal value (%j) is unusable as author-only like the server, so one save never opens it from episode 1',async(revealFromEpisode)=>{
  // 서버는 키가 있는데(JSON null 포함) 값이 잘못되면 작가 전용으로 닫는다(visibility로 열지 않는다). 화면도 같게 읽고, 저장하면 비공개로 맞춘다.
  const fetcher=vi.fn().mockImplementation(async()=>Response.json(wireWith({visibility:'public',semanticMetadata:{studio:a,revealFromEpisode}})))
  const [row]=(await new HttpWorldStudioRepository(fetcher).read(id)).settings
  expect(Object.keys(row)).not.toContain('visibility')
  expect(Object.keys(row)).not.toContain('revealFromEpisode')
  expect(cardRevealEpisode(row)).toBeUndefined()
  const sent=(await savedBody([row,b,relation])).cards[0]
  expect([sent.visibility,sent.semanticMetadata.revealFromEpisode]).toEqual(['private',undefined])
})

// ── 인물 문서(SOUL.md·GOAL.md·회차별 기억): 인물 카드 semanticMetadata의 최상위 키 characterDocs. IDENTITY.md는 카드 본문(body)이다 ───
const docs={soul:'말수가 적다',goal:'스승의 원수를 찾는다',episodes:{0:'프롤로그의 기억',3:'스승을 잃었다'}}
const noDocs={soul:'',goal:'',episodes:{}}
/** 가를 장소 카드로 바꾼 행(인물이 아닌 카드). 관계의 양 끝은 그대로라 저장·읽기 검사를 지난다. */
const place={...a,item:{...a.item,entityType:'location'}}
it('saves the character documents of a character card as top-level metadata, never inside studio, and omits the key when every document is empty',async()=>{
 const body=await savedBody([{...a,characterDocs:docs},{...b,characterDocs:noDocs},relation])
 expect(body.cards[0].semanticMetadata.characterDocs).toEqual(docs)
 expect(body.cards[0].body).toBe('원문\n보존') // IDENTITY.md는 카드 본문 그대로다
 expect(Object.keys(body.cards[0].semanticMetadata.studio).sort()).toEqual(['item','tags','userCategory'])
 expect(Object.keys(body.cards[1].semanticMetadata)).toEqual(['studio']) // 전부 비어 있으면 키를 넣지 않는다
})
it('keeps an empty episode memory the author created, and does not save character documents for a card that is not a character',async()=>{
 const created=(await savedBody([{...a,characterDocs:{...noDocs,episodes:{3:''}}},b,relation])).cards[0]
 expect(created.semanticMetadata.characterDocs).toEqual({...noDocs,episodes:{3:''}})
 const other=(await savedBody([{...place,characterDocs:docs},b,relation])).cards[0]
 expect(other.cardType).toBe('location')
 expect(Object.keys(other.semanticMetadata)).toEqual(['studio'])
})
it('reads the character documents of a character card into the row field and leaves other cards without it',async()=>{
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(wireWith({semanticMetadata:{studio:a,characterDocs:docs}})))
 const loaded=await new HttpWorldStudioRepository(fetcher).read(id)
 expect(loaded.settings[0]).toEqual({...a,characterDocs:docs})
 expect(Object.keys(loaded.settings[0])).not.toContain('serverMetadata') // 행 필드가 정본이라 서버 메타데이터로 남기지 않는다
 expect(Object.keys(loaded.settings[1]).sort()).toEqual(['item','tags','userCategory'])
})
it.each([
 ['글'],[{soul:1,goal:'',episodes:{}}],[{soul:'',goal:''}],[{soul:'',goal:'',episodes:['기억']}],[{soul:'',goal:'',episodes:{'-1':'기억'}}],
 [{soul:'',goal:'',episodes:{'1.5':'기억'}}],[{soul:'',goal:'',episodes:{'03':'기억'}}],[{soul:'',goal:'',episodes:{3:7}}],[null],
 [{soul:'',goal:7,episodes:{}}],[{soul:'',memory:7,episodes:{}}],
])('drops malformed character documents (%j) without failing the load',async(characterDocs)=>{
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(wireWith({semanticMetadata:{studio:a,characterDocs}})))
 expect((await new HttpWorldStudioRepository(fetcher).read(id)).settings).toEqual([a,b,relation])
})
it('ignores character documents stored on a card that is not a character',async()=>{
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(wireWith({cardType:'location',semanticMetadata:{studio:place,characterDocs:docs}})))
 const [row]=(await new HttpWorldStudioRepository(fetcher).read(id)).settings
 expect(row).toEqual(place)
 expect(Object.keys(row).sort()).toEqual(['item','tags','userCategory'])
})
it('treats the row as the source of truth for character documents: a deleted episode memory or cleared documents are not revived from server metadata on the next save',async()=>{
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(wireWith({semanticMetadata:{studio:a,kept:'서버 값',characterDocs:docs}})))
 const [row]=(await new HttpWorldStudioRepository(fetcher).read(id)).settings
 expect(row).toMatchObject({characterDocs:docs})
 expect(row.serverMetadata).toBeUndefined()
 const kept=(await savedBody([row,b,relation])).cards[0].semanticMetadata
 expect([kept.kept,kept.characterDocs]).toEqual([undefined,docs]) // 그대로 저장하면 그대로 보낸다
 const fewer={...docs,episodes:{0:'프롤로그의 기억'}}
 expect((await savedBody([{...row,characterDocs:fewer},b,relation])).cards[0].semanticMetadata.characterDocs).toEqual(fewer) // 지운 3회차 기억은 돌아오지 않는다
 const cleared=(await savedBody([{...row,characterDocs:noDocs},b,relation])).cards[0].semanticMetadata
 expect(Object.keys(cleared).sort()).toEqual(['studio'])
})

// ── DEC-47 이전에 저장한 문서(memory): 읽을 때 00회차 앞에 이어 붙이고, 다음 저장부터는 memory 키 없이 goal을 보낸다 ───
const readDocs=async(characterDocs:unknown)=>{
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(wireWith({semanticMetadata:{studio:a,characterDocs}})))
 return (await new HttpWorldStudioRepository(fetcher).read(id)).settings
}
it('reads documents saved before GOAL.md: memory is prepended to 00회차 with one blank line, goal is empty, soul and the other episodes are kept',async()=>{
 const [row]=await readDocs({soul:'말수가 적다',memory:'스승의 유언',episodes:{0:'프롤로그의 기억',3:'스승을 잃었다'}})
 expect(row.characterDocs).toEqual({soul:'말수가 적다',goal:'',episodes:{0:'스승의 유언\n\n프롤로그의 기억',3:'스승을 잃었다'}})
 expect(row.characterDocs).not.toHaveProperty('memory')
})
it('moves memory into 00회차 as it is when the card has none, and does not drop a document that only has memory',async()=>{
 const [row]=await readDocs({soul:'',memory:'스승의 유언',episodes:{3:'스승을 잃었다'}})
 expect(row.characterDocs).toEqual({soul:'',goal:'',episodes:{0:'스승의 유언',3:'스승을 잃었다'}})
 const [only]=await readDocs({soul:'',memory:'유언',episodes:{}})
 expect(only.characterDocs).toEqual({soul:'',goal:'',episodes:{0:'유언'}})
 expect((await savedBody([only,b,relation])).cards[0].semanticMetadata.characterDocs).toEqual({soul:'',goal:'',episodes:{0:'유언'}}) // 다음 저장에서 사라지지 않는다
})
it('saves a migrated document again without the memory key and with goal, so the old memory text is not lost',async()=>{
 const [row]=await readDocs({soul:'말수가 적다',memory:'스승의 유언',episodes:{0:'프롤로그의 기억',3:'스승을 잃었다'}})
 const sent=(await savedBody([row,b,relation])).cards[0].semanticMetadata
 expect(sent.characterDocs).toEqual({soul:'말수가 적다',goal:'',episodes:{0:'스승의 유언\n\n프롤로그의 기억',3:'스승을 잃었다'}})
 expect(sent.characterDocs).not.toHaveProperty('memory')
 expect(sent).not.toHaveProperty('memory')
})
it('merges memory into 00회차 even when the document already carries goal',async()=>{
 const [both]=await readDocs({soul:'',goal:'목표',memory:'유언',episodes:{}})
 expect(both.characterDocs).toEqual({soul:'',goal:'목표',episodes:{0:'유언'}})
})

// ── 관계 기준 회차(DEC-51): 조회 쿼리 `?episode=`, 저장 본문 `episode`, 지난 회차 관계의 삭제된 카드 끝점 ───
const goneCard=crypto.randomUUID()
const goneRelation={...relation,item:{...relation.item,id:crypto.randomUUID(),title:'지운 설정과의 관계',targetId:goneCard}}
/** 지난 회차 시점 응답: 그 뒤에 삭제한 카드(lifecycle removed)를 끝점으로 하는 관계가 함께 온다. */
const wireWithGone=(version=2)=>{
 const value=wire(version)
 return {...value,
  cards:[...value.cards,{...value.cards[0],id:goneCard,title:'지운 설정',lifecycle:'removed',semanticMetadata:{studio:{...a,item:{...a.item,id:goneCard,title:'지운 설정'}}}}],
  relationships:[...value.relationships,{...value.relationships[0],id:goneRelation.item.id,targetCardId:goneCard,label:goneRelation.item.title,semanticMetadata:{studio:goneRelation}}]}
}
const episodeWorld:StudioWorld={id,name:'세계관',description:'설명',version:2,settings:[a,b,relation],analysis:null}
it('declares that it reads and saves relations per episode',()=>{
 expect(new HttpWorldStudioRepository(vi.fn()).relationEpisodes).toBe(true)
})
it('reads the relations of the given episode with ?episode= and keeps the plain path without one',async()=>{
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(wire()))
 const repo=new HttpWorldStudioRepository(fetcher)
 await repo.read(id);await repo.read(id,undefined,3)
 expect(fetcher.mock.calls.map(call=>call[0])).toEqual([`/api/v1/world-studios/${id}`,`/api/v1/world-studios/${id}?episode=3`])
})
it('sends the chosen episode in the draft save body and omits it for the latest episode',async()=>{
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(wire(3)))
 const chosenRepo=await prepared(fetcher,2),latestRepo=await prepared(fetcher)
 await chosenRepo.saveStudio(episodeWorld,undefined,2);await latestRepo.saveStudio(episodeWorld)
 const [chosen,latest]=fetcher.mock.calls.map(call=>JSON.parse(call[1].body))
 expect(chosen).toMatchObject({episode:2,replace:false,expectedDraftRevision:2})
 expect(latest).not.toHaveProperty('episode')
})
it('retries an ambiguous save with the exact episode and refuses to change the episode while it is pending',async()=>{
 const fetcher=vi.fn().mockRejectedValueOnce(new TypeError('network')).mockResolvedValueOnce(Response.json(wire(3)))
 const repo=await prepared(fetcher,2)
 await expect(repo.saveStudio(episodeWorld,undefined,2)).rejects.toThrow()
 await expect(repo.saveStudio(episodeWorld,undefined,3)).rejects.toThrow('같은 입력')
 await expect(repo.saveStudio(episodeWorld)).rejects.toThrow('같은 입력')
 await repo.saveStudio(episodeWorld,undefined,2)
 expect(fetcher).toHaveBeenCalledTimes(2);expect(fetcher.mock.calls[1][1].body).toBe(fetcher.mock.calls[0][1].body)
})
it('reads a relation whose endpoint is a card deleted later, and leaves it unchanged on save',async()=>{
 const fetcher=vi.fn().mockImplementation(async()=>Response.json(wireWithGone()))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id,undefined,2)
 expect(loaded.settings.map(s=>s.item.id)).toEqual([a.item.id,b.item.id,relation.item.id,goneRelation.item.id]) // 삭제된 카드는 설정으로 읽지 않는다
 expect(loaded.settings[3].item).toMatchObject({subjectId:a.item.id,targetId:goneCard})
 fetcher.mockImplementation(async()=>Response.json(wireWithGone(3)))
 await repo.saveStudio(loaded,undefined,2)
 const body=JSON.parse(fetcher.mock.calls[1][1].body)
 expect(body.cards).toEqual([])
 expect(body.relationships).toEqual([])
})
it('keeps the titles of the deleted cards to name them in a past episode, and has none when nothing was deleted',async()=>{
 const gone=await new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json(wireWithGone()))).read(id,undefined,2)
 expect(gone.deletedTitles).toEqual({[goneCard]:'지운 설정'})
 const plain=await new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json(wire()))).read(id)
 expect(plain.deletedTitles).toEqual({})
})
it('still rejects a relation whose endpoint is neither an active nor a deleted card of the world',async()=>{
 const value=wireWithGone()
 const fetcher=vi.fn().mockResolvedValue(Response.json({...value,relationships:value.relationships.map(r=>r.id===goneRelation.item.id?{...r,targetCardId:crypto.randomUUID()}:r)}))
 await expect(new HttpWorldStudioRepository(fetcher).read(id,undefined,2)).rejects.toThrow('응답')
})
it('실제 원고 적재 응답의 별칭 문서 근거와 회차 관계를 편집 저장 재조회한다',async()=>{
 const response=JSON.parse(readFileSync(new URL('../../../../backend/content-service/src/test/resources/initial-build/manuscript-draft.json',import.meta.url),'utf8'))
 let current=response
 const fetcher=vi.fn(async(_path:unknown,init?:RequestInit)=>{
  if(init?.method==='PUT'){
   const body=JSON.parse(String(init.body))
   current={...current,draftRevision:current.draftRevision+1,cards:current.cards.map((c:{id:string})=>body.cards.find((r:{id:string})=>r.id===c.id)??c)}
  }
  return Response.json(current)
 })
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(response.worldId,undefined,1)
 const hero=loaded.settings.find(s=>s.item.title==='길동')!
 expect(hero.aliases).toContain('홍길동')
 const {authorEdit}=await import('../../domain/entities/studioWorld')
 const saved=await repo.saveStudio({...loaded,settings:loaded.settings.map(s=>s.item.id===hero.item.id?authorEdit(s,{text:s.item.text+'\n작가 수정'}):s)},undefined,1)
 const roundtrip=await repo.read(response.worldId,undefined,1)
 expect(roundtrip.settings).toEqual(saved.settings)
 const original=response.cards.find((c:{id:string})=>c.id===hero.item.id),card=current.cards.find((c:{id:string})=>c.id===hero.item.id)
 expect(card.semanticMetadata.manuscriptBuild).toEqual(original.semanticMetadata.manuscriptBuild)
 expect(card.semanticMetadata.characterDocs).toEqual(original.semanticMetadata.characterDocs)
 expect(card.semanticMetadata.studio.item.origin).toBe('author_addition')
 expect(card.semanticMetadata.studio.item.evidence).toEqual([])
 expect(card.visibility).toBe('private')
 expect(card.semanticMetadata).not.toHaveProperty('revealFromEpisode')
 expect(current.relationships).toEqual(response.relationships)
})

it('puts the draft cards back to a confirmed version with the draft revision it saw and installs the draft the server answers',async()=>{
 const fetcher=vi.fn().mockResolvedValue(Response.json({...wire(5),baseWorldRevisionId:revisionId}))
 const restored=await new HttpWorldStudioRepository(fetcher).restoreRevision(id,revisionId,4)
 const [url,init]=fetcher.mock.calls[0]
 expect([url,init.method]).toEqual([`/api/v1/world-studios/${id}/revisions/${revisionId}/restore`,'POST'])
 expect(JSON.parse(init.body)).toEqual({expectedDraftRevision:4})
 expect(init.headers).toEqual(expect.objectContaining({Authorization:'Bearer studio-bearer','X-CSRF-TOKEN':'studio-csrf'}))
 expect([restored.version,restored.settings.map(s=>s.item.title)]).toEqual([5,['가','나','신뢰와 경계']])
})
it('reports the server reason when a restore is refused and reports no restore for another world or a malformed answer',async()=>{
 const blocked={code:'WORLD_RESTORE_BLOCKED',detail:'이 버전으로 되돌리면 사라지는 설정에 이어진 관계가 있어요: 나. 관계를 먼저 지운 뒤 다시 시도하세요.'}
 await expect(new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json(blocked,{status:409}))).restoreRevision(id,revisionId,4)).rejects.toThrow('관계를 먼저 지운 뒤 다시 시도하세요.')
 await expect(new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json({...wire(5),worldId:crypto.randomUUID()}))).restoreRevision(id,revisionId,4)).rejects.toThrow('응답')
 await expect(new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json({ok:true}))).restoreRevision(id,revisionId,4)).rejects.toThrow('응답')
})
it('resets an incomplete relationship with an empty post and uses the answer as the next save baseline',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json({...wire(5),relationshipStatus:'current'})).mockResolvedValueOnce(Response.json(wire(6)))
 const repo=new HttpWorldStudioRepository(fetcher)
 const loaded=await repo.resetIncomplete(id)
 const [url,init]=fetcher.mock.calls[0]
 expect([url,init.method,init.body]).toEqual([`/api/v1/world-studios/${id}/relationship-state/reset`,'POST',undefined])
 expect(init.headers).toEqual(expect.objectContaining({Authorization:'Bearer studio-bearer','X-CSRF-TOKEN':'studio-csrf'}))
 expect([loaded.relationshipStatus,loaded.version]).toEqual(['current',5])
 await expect(repo.saveStudio(loaded)).resolves.toMatchObject({version:6})
})
it('reports the server reason when a relationship reset is refused',async()=>{
 const refused={code:'RELATIONSHIP_ALREADY_APPLIED',detail:'관계는 이미 반영돼 되돌릴 수 없어요. 미완료 저장이 관계를 바꿔 이전 연결이 없어 정리로 되돌리지 않습니다.'}
 await expect(new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json(refused,{status:409}))).resetIncomplete(id)).rejects.toThrow('되돌릴 수 없어요')
 await expect(new HttpWorldStudioRepository(vi.fn()).resetIncomplete('x')).rejects.toThrow()
})
it('deletes the world with CSRF and accepts the 204 without a body',async()=>{
 const fetcher=vi.fn().mockResolvedValue(new Response(null,{status:204}))
 await expect(new HttpWorldStudioRepository(fetcher).deleteStudio(id)).resolves.toBeUndefined()
 const [url,init]=fetcher.mock.calls[0]
 expect([url,init.method]).toEqual([`/api/v1/world-studios/${id}`,'DELETE'])
 expect(init.headers).toEqual(expect.objectContaining({Authorization:'Bearer studio-bearer','X-CSRF-TOKEN':'studio-csrf'}))
})
it('reports the server reason when a delete is refused instead of reporting a deletion',async()=>{
 const linked={code:'WORLD_LINKED',detail:'연결된 소설이 있어 세계관을 삭제할 수 없어요. 작품 관리에서 연결을 해제한 뒤 삭제하세요.'}
 await expect(new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json(linked,{status:409}))).deleteStudio(id)).rejects.toThrow('작품 관리에서 연결을 해제한 뒤 삭제하세요.')
 await expect(new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json({code:'WORLD_NOT_FOUND',detail:'세계관을 찾을 수 없습니다.'},{status:404}))).deleteStudio(id)).rejects.toThrow('세계관을 찾을 수 없습니다.')
})
it('rejects a restore or a delete for an id that is not a UUID before sending anything',async()=>{
 const fetcher=vi.fn(),repo=new HttpWorldStudioRepository(fetcher)
 await expect(repo.restoreRevision('x',revisionId,1)).rejects.toThrow()
 await expect(repo.restoreRevision(id,'x',1)).rejects.toThrow()
 await expect(repo.deleteStudio('x')).rejects.toThrow()
 expect(fetcher).not.toHaveBeenCalled()
})

const identityRow=()=>({...relation,item:{...relation.item,id:crypto.randomUUID(),title:'가 · 동일 인물 · 나',text:'가 · 동일 인물 · 나',predicate:'identity_of',polarity:'asserted' as const}})
const identityWire=(row=identityRow())=>({id:row.item.id,sourceCardId:a.item.id,targetCardId:b.item.id,category:'identity',body:row.item.text,label:row.item.title,direction:'directed',polarity:'asserted',semanticMetadata:{studio:row},lifecycle:'active'})
it('「동일 인물」 관계를 identity_of로 읽고 category identity·방향 있는 관계로 회차와 함께 다시 보낸다',async()=>{
  const row=identityRow(),server={...wire(),relationships:[identityWire(row)]}
  const fetcher=vi.fn().mockResolvedValueOnce(Response.json(server)).mockResolvedValueOnce(Response.json({...server,draftRevision:3}))
  const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id,undefined,4)
  expect(loaded.settings[2].item).toMatchObject({kind:'relation',predicate:'identity_of',subjectId:a.item.id,targetId:b.item.id,polarity:'asserted'})
  const changed={...loaded,settings:loaded.settings.map((r,i)=>i===2?{...r,item:{...r.item,text:r.item.text+' 수정',title:r.item.title}}:r)}
  await repo.saveStudio(changed,undefined,4)
  const body=JSON.parse(fetcher.mock.calls[1][1].body)
  expect(body.episode).toBe(4)
  expect(body.relationships).toHaveLength(1);expect(body.relationships[0]).toMatchObject({category:'identity',direction:'directed',polarity:'asserted',sourceCardId:a.item.id,targetCardId:b.item.id})
})
it('소설을 연결하지 않은 세계관의 「동일 인물」 저장은 1화로 보내고, 연결된 세계관은 회차 없이는 보내지 않는다',async()=>{
  const fetcher=vi.fn().mockResolvedValueOnce(Response.json(wire())).mockResolvedValue(Response.json({...wire(),draftRevision:3}))
  const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
  await repo.saveStudio({...loaded,settings:[...loaded.settings,identityRow()]})
  expect(JSON.parse(fetcher.mock.calls[1][1].body).episode).toBe(1)
  const linked=vi.fn().mockResolvedValueOnce(Response.json({...wire(),linkedWorkId:'work-1'}))
  const second=new HttpWorldStudioRepository(linked),loadedLinked=await second.read(id)
  await expect(second.saveStudio({...loadedLinked,settings:[...loadedLinked.settings,identityRow()]})).rejects.toThrow(RELATION_FROM_ERROR)
  expect(linked).toHaveBeenCalledTimes(1) // 읽기뿐이다: 저장 요청은 나가지 않았다
})
it('「동일 인물」을 끝내는 저장도 회차가 필요하다: 미연결은 1화로, 연결된 세계관은 회차를 정한 뒤에만 보낸다',async()=>{
  const link=identityWire(),withLink={...wire(),relationships:[link]}
  const ends=(loaded:StudioWorld)=>({...loaded,settings:loaded.settings.filter(r=>r.item.kind!=='relation')})
  const unlinked=vi.fn().mockResolvedValueOnce(Response.json(withLink)).mockResolvedValue(Response.json({...withLink,draftRevision:3,relationships:[]}))
  const first=new HttpWorldStudioRepository(unlinked)
  await first.saveStudio(ends(await first.read(id)))
  expect(JSON.parse(unlinked.mock.calls[1][1].body)).toMatchObject({episode:1,relationships:[{category:'identity',lifecycle:'removed'}]})
  const linked=vi.fn().mockResolvedValueOnce(Response.json({...withLink,linkedWorkId:'work-1'}))
  const second=new HttpWorldStudioRepository(linked)
  await expect(second.saveStudio(ends(await second.read(id)))).rejects.toThrow('회차')
  expect(linked).toHaveBeenCalledTimes(1)
})
const c={...a,item:{...a.item,id:crypto.randomUUID(),title:'다'}}
const wireOf=(rows:typeof a[],relationships:object[],extra:object={})=>({...wire(),cards:rows.map(row=>({id:row.item.id,title:row.item.title,body:row.item.text,cardType:'character',areaCode:row.item.category,classification:row.userCategory,aliases:[],tags:row.tags,semanticMetadata:{studio:row},visibility:'private',lifecycle:'active'})),relationships,...extra})
it('「동일 인물」을 새로 쓰거나 바꾸거나 끝내는 저장은 설정 삭제와 함께 보내지 않고 나눠 저장하라고 알린다(관계와 상관없는 설정이어도, 미연결·연결 모두)',async()=>{
  const without=(world:StudioWorld,gone:string)=>({...world,settings:world.settings.filter(r=>r.item.id!==gone)})
  // 미연결: identity를 끝내며 그 설정을 지운다.
  const ended=vi.fn().mockResolvedValueOnce(Response.json(wireOf([a,b],[identityWire()])))
  const first=new HttpWorldStudioRepository(ended),withLink=await first.read(id)
  await expect(first.saveStudio({...withLink,settings:withLink.settings.filter(r=>r.item.id!==a.item.id&&r.item.kind!=='relation')})).rejects.toThrow('함께 보낼 수 없어요')
  // 미연결: identity를 새로 쓰며 상관없는 설정(다)을 지운다. identity가 episode 1을 강제하니 서버가 삭제를 422로 거절할 조합이다.
  const added=vi.fn().mockResolvedValueOnce(Response.json(wireOf([a,b,c],[])))
  const second=new HttpWorldStudioRepository(added),loaded=await second.read(id)
  await expect(second.saveStudio({...without(loaded,c.item.id),settings:[...without(loaded,c.item.id).settings,identityRow()]})).rejects.toThrow('함께 보낼 수 없어요')
  // 연결 + 회차를 고른 저장: 설정을 지우는 저장은 회차를 지정할 수 없다.
  const linked=vi.fn().mockResolvedValueOnce(Response.json(wireOf([a,b,c],[],{linkedWorkId:'work-1'})))
  const third=new HttpWorldStudioRepository(linked),atFour=await third.read(id,undefined,4)
  await expect(third.saveStudio({...without(atFour,c.item.id),settings:[...without(atFour,c.item.id).settings,identityRow()]},undefined,4)).rejects.toThrow('함께 보낼 수 없어요')
  expect([ended,added,linked].map(f=>f.mock.calls.length)).toEqual([1,1,1]) // 읽기뿐이다: 저장 요청은 나가지 않았다
})
it('「동일 인물」과 상관없는 설정 삭제는 회차 없이 그대로 보낸다',async()=>{
  const fetcher=vi.fn().mockResolvedValueOnce(Response.json(wireOf([a,b,c],[]))).mockResolvedValue(Response.json({...wireOf([a,b],[]),draftRevision:3}))
  const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
  await repo.saveStudio({...loaded,settings:loaded.settings.filter(r=>r.item.id!==c.item.id)})
  const body=JSON.parse(fetcher.mock.calls[1][1].body)
  expect(body.episode).toBeUndefined();expect(body.cards).toMatchObject([{id:c.item.id,lifecycle:'removed'}])
})

// ── 관계마다의 N화부터(DEC-54 2단계): 응답 relationshipEpisodes → 행의 fromEpisode, 바뀐 관계만 저장 요청의 relationshipEpisodes ───
const reply=(version:number,episodes:Record<string,number>,extra:object={})=>Response.json({...wire(version),relationshipEpisodes:episodes,...extra})
const sent=(fetcher:ReturnType<typeof vi.fn>,call=1)=>JSON.parse(fetcher.mock.calls[call][1].body)
/** 그 관계 행(relation)의 내용·N화부터를 바꾼 세계관. */
const edited=(world:StudioWorld,patch:object)=>({...world,settings:world.settings.map(s=>s.item.id===relation.item.id?{...s,item:{...s.item,...patch}}:s)})
const LINKED={linkedWorkId:'work-1'}
it('reads the start episode of each relation into its row and rejects an unusable one',async()=>{
 const loaded=await new HttpWorldStudioRepository(vi.fn().mockResolvedValue(reply(2,{[relation.item.id]:3}))).read(id)
 expect(loaded.settings.map(s=>s.item.fromEpisode)).toEqual([undefined,undefined,3])
 expect(loaded.settings.map(s=>s.item.recordedFrom)).toEqual([undefined,undefined,3]) // 읽은 그대로의 기록된 시작 회차: 작가가 fromEpisode를 고쳐도 남는다
 for(const bad of [{[relation.item.id]:0},{[relation.item.id]:1.5},{'not-a-uuid':2}])
  await expect(new HttpWorldStudioRepository(vi.fn().mockResolvedValue(reply(2,bad))).read(id)).rejects.toThrow('응답')
})
it('sends the N화부터 of a changed relation as relationshipEpisodes and nothing for an unchanged or removed one',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(reply(2,{[relation.item.id]:3},LINKED)).mockResolvedValueOnce(reply(3,{[relation.item.id]:3},LINKED))
  .mockResolvedValueOnce(reply(4,{[relation.item.id]:3},LINKED)).mockResolvedValueOnce(reply(5,{[relation.item.id]:6},LINKED)).mockResolvedValueOnce(reply(6,{},LINKED))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
 const first=await repo.saveStudio(loaded)
 expect(sent(fetcher)).not.toHaveProperty('relationshipEpisodes') // 바뀐 관계가 없으면 보내지 않는다
 const second=await repo.saveStudio(edited(first,{text:'고친 글'}))
 expect(sent(fetcher,2).relationshipEpisodes).toEqual({[relation.item.id]:3}) // 회차를 건드리지 않은 수정은 그 관계의 시작 회차 기록을 고친다
 const third=await repo.saveStudio(edited(second,{text:'6화에 바뀐 글',fromEpisode:6}))
 expect(sent(fetcher,3).relationshipEpisodes).toEqual({[relation.item.id]:6})
 await repo.saveStudio({...third,settings:third.settings.filter(s=>s.item.id!==relation.item.id)})
 expect(sent(fetcher,4).relationships).toMatchObject([{id:relation.item.id,lifecycle:'removed'}])
 expect(sent(fetcher,4)).not.toHaveProperty('relationshipEpisodes') // 끝내는 관계의 회차는 요청의 회차가 정한다
})
it('keeps the N화부터 out of the relation payload the server stores',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(reply(2,{[relation.item.id]:3},LINKED)).mockResolvedValueOnce(reply(3,{[relation.item.id]:5},LINKED))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
 await repo.saveStudio(edited(loaded,{text:'고친 글',fromEpisode:5}))
 const [sentRelation]=sent(fetcher).relationships
 expect(sentRelation.semanticMetadata.studio.item).not.toHaveProperty('fromEpisode')
 expect(sentRelation.semanticMetadata.studio.item).not.toHaveProperty('recordedFrom')
 expect(sentRelation.semanticMetadata.studio.item).toMatchObject({id:relation.item.id,text:'고친 글'})
})
it('sends a later N화부터 as typed even when only the episode moved, and the saved answer becomes the new recorded start',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(reply(2,{[relation.item.id]:3},LINKED)).mockResolvedValueOnce(reply(3,{[relation.item.id]:5},LINKED))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
 const saved=await repo.saveStudio(edited(loaded,{fromEpisode:5}))
 expect(sent(fetcher).relationshipEpisodes).toEqual({[relation.item.id]:5})
 expect(saved.settings.find(s=>s.item.id===relation.item.id)?.item).toMatchObject({fromEpisode:5,recordedFrom:5}) // 서버가 가장 최근 연결의 회차를 돌려준다
})
it('refuses a new or changed relation without N화부터 in a linked world before sending, and writes one in an unlinked world at 1화',async()=>{
 const added={...relation,item:{...relation.item,id:crypto.randomUUID(),title:'새 관계',text:'새 관계 글'}}
 const linked=vi.fn().mockResolvedValueOnce(reply(2,{[relation.item.id]:3},LINKED))
 const first=new HttpWorldStudioRepository(linked),loadedLinked=await first.read(id)
 await expect(first.saveStudio({...loadedLinked,settings:[...loadedLinked.settings,added]})).rejects.toThrow(RELATION_FROM_ERROR)
 await expect(first.saveStudio(edited(loadedLinked,{fromEpisode:undefined,text:'고친 글'}))).rejects.toThrow(RELATION_FROM_ERROR)
 expect(linked).toHaveBeenCalledTimes(1) // 읽기뿐이다: 저장 요청은 나가지 않았다
 const unlinked=vi.fn().mockResolvedValueOnce(reply(2,{[relation.item.id]:3})).mockResolvedValueOnce(reply(3,{[relation.item.id]:3}))
 const second=new HttpWorldStudioRepository(unlinked),loaded=await second.read(id)
 await second.saveStudio({...edited(loaded,{text:'고친 글'}),settings:[...edited(loaded,{text:'고친 글'}).settings,added]})
 expect(sent(unlinked).relationshipEpisodes).toEqual({[relation.item.id]:3,[added.item.id]:1}) // 소설이 없는 세계관은 1화 하나뿐이고 이미 있는 관계는 자기 시작 회차를 지킨다
})
it('keeps the viewed episode as the request episode while each relation carries its own N화부터',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(reply(2,{[relation.item.id]:3},LINKED)).mockResolvedValueOnce(reply(3,{[relation.item.id]:4},LINKED))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id,undefined,4)
 await repo.saveStudio(edited(loaded,{text:'4화에 바뀐 글',fromEpisode:4}),undefined,4)
 expect(sent(fetcher)).toMatchObject({episode:4,relationshipEpisodes:{[relation.item.id]:4}})
})
it('writes a 「동일 인물」 with its own N화부터 in a linked world without asking for a viewed episode, but ending one still needs it',async()=>{
 const row={...identityRow(),item:{...identityRow().item,fromEpisode:4}}
 const fetcher=vi.fn().mockResolvedValueOnce(Response.json({...wire(),...LINKED})).mockResolvedValueOnce(Response.json({...wire(3),...LINKED,relationships:[identityWire(row)],relationshipEpisodes:{[row.item.id]:4}}))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
 const saved=await repo.saveStudio({...loaded,settings:[...loaded.settings,row]})
 const body=sent(fetcher)
 expect(body).not.toHaveProperty('episode')
 expect(body).toMatchObject({relationshipEpisodes:{[row.item.id]:4},relationships:[{category:'identity',lifecycle:'active'}]})
 expect(saved.settings.find(s=>s.item.id===row.item.id)?.item.fromEpisode).toBe(4)
 await expect(repo.saveStudio({...saved,settings:saved.settings.filter(s=>s.item.id!==row.item.id&&s.item.id!==relation.item.id)})).rejects.toThrow('회차')
})
it('retries an ambiguous save with the exact relationshipEpisodes and refuses to change the N화부터 while it is pending',async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce(reply(2,{[relation.item.id]:3},LINKED)).mockRejectedValueOnce(new TypeError('network')).mockResolvedValueOnce(reply(3,{[relation.item.id]:5},LINKED))
 const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id),world=edited(loaded,{text:'고친 글',fromEpisode:5})
 await expect(repo.saveStudio(world)).rejects.toThrow('network')
 await expect(repo.saveStudio(edited(loaded,{text:'고친 글',fromEpisode:6}))).rejects.toThrow('같은 입력')
 await repo.saveStudio(world)
 expect(fetcher.mock.calls[2][1].body).toBe(fetcher.mock.calls[1][1].body)
 expect(sent(fetcher,2).relationshipEpisodes).toEqual({[relation.item.id]:5})
})

// ── 원고 구축·업데이트가 남기는 '확인 필요': semanticMetadata.manuscriptBuild.needsReview(true만 표시) ──
const buildWire=(manuscriptBuild:unknown)=>{const base=wire();return {...base,cards:base.cards.map((c,i)=>i===0?{...c,semanticMetadata:{...c.semanticMetadata,manuscriptBuild}}:c)}}
const build=(extra:object)=>({key:'entity-1',jobId:crypto.randomUUID(),provenance:'manuscript_extraction',firstAppearanceEpisode:2,evidence:[],...extra})
it.each([[true,true],[false,undefined],['true',undefined],[1,undefined],[null,undefined],[undefined,undefined]])('manuscriptBuild.needsReview가 %j이면 카드의 needsReview는 %j다',async(flag,expected)=>{
  const loaded=await new HttpWorldStudioRepository(vi.fn().mockResolvedValue(Response.json(buildWire(build({needsReview:flag}))))).read(id)
  expect(loaded.settings.find(s=>s.item.id===a.item.id)?.needsReview).toBe(expected)
  expect(loaded.settings.find(s=>s.item.id===b.item.id)?.needsReview).toBeUndefined()
})
it('확인 필요 카드를 고쳐 저장해도 manuscriptBuild 메타데이터(needsReview 포함)를 잃지 않고 studio에 되쓰지 않으며 다시 읽으면 그대로 확인 필요다',async()=>{
  const stored=build({needsReview:true}),original=buildWire(stored)
  let current=original
  const fetcher=vi.fn(async(_path:unknown,init?:RequestInit)=>{
    if(init?.method==='PUT'){
      const body=JSON.parse(String(init.body))
      current={...current,draftRevision:current.draftRevision+1,cards:current.cards.map(c=>body.cards.find((r:{id:string})=>r.id===c.id)??c)}
    }
    return Response.json(current)
  })
  const repo=new HttpWorldStudioRepository(fetcher),loaded=await repo.read(id)
  const target=loaded.settings.find(s=>s.item.id===a.item.id)!
  expect(target.needsReview).toBe(true)
  const saved=await repo.saveStudio({...loaded,settings:loaded.settings.map(s=>s.item.id===target.item.id?authorEdit(s,{text:'작가가 고친 글'}):s)})
  const card=current.cards.find(c=>c.id===a.item.id)!,sentMetadata=card.semanticMetadata as Record<string,unknown>
  expect(sentMetadata.manuscriptBuild).toEqual(stored)
  expect(sentMetadata.studio).not.toHaveProperty('needsReview')
  expect(sentMetadata).not.toHaveProperty('needsReview')
  expect(card.body).toBe('작가가 고친 글')
  expect(saved.settings.find(s=>s.item.id===a.item.id)?.needsReview).toBe(true)
  const roundtrip=await repo.read(id)
  expect(roundtrip.settings).toEqual(saved.settings)
})
