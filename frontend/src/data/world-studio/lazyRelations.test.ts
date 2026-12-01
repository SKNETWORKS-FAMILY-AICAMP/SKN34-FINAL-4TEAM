import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import '../../test/testLocks'
import { login } from '../api/auth'
import { HttpWorldStudioRepository } from './HttpWorldStudioRepository'
import { newSetting, type StudioSetting, type StudioWorld } from '../../domain/entities/studioWorld'

const id = crypto.randomUUID()
const a = { ...newSetting(), item: { ...newSetting().item, id: crypto.randomUUID(), kind: 'entity' as const, entityType: 'character', title: '가', text: '원문' } }
const b = { ...a, item: { ...a.item, id: crypto.randomUUID(), title: '나' } }
const relation: StudioSetting = { ...newSetting(), item: { ...newSetting().item, id: crypto.randomUUID(), kind: 'relation', title: '신뢰와 경계', text: '원문 관계', subjectId: a.item.id, targetId: b.item.id, predicate: 'custom_emotion', polarity: 'denied' } }

const cardWire = (row: StudioSetting) => ({ id: row.item.id, title: row.item.title, body: row.item.text, cardType: 'character', areaCode: row.item.category, classification: row.userCategory, aliases: [], tags: row.tags, semanticMetadata: { studio: row }, visibility: 'private', lifecycle: 'active' })
const relationWire = (row: StudioSetting) => ({ id: row.item.id, sourceCardId: row.item.subjectId, targetCardId: row.item.targetId, category: 'emotional', body: row.item.text, label: row.item.title, direction: 'directed', polarity: 'denied', semanticMetadata: { studio: row }, lifecycle: 'active' })
const draft = (version: number, relationships = [relationWire(relation)], extra: object = {}) => ({
  worldId: id, draftRevision: version, currentRevisionId: null, baseWorldRevisionId: null, name: '세계관', description: '설명',
  cards: [a, b].map(cardWire), relationships, relationshipVersion: 4, relationshipStatus: 'current', ...extra,
})

beforeEach(async () => {
  vi.stubGlobal('fetch', vi.fn(async (path: string) => path.endsWith('/csrf') ? Response.json({ csrfToken: 'studio-csrf' }) : Response.json({ accessToken: 'studio-bearer', user: { id: 'writer', email: 'writer@example.invalid', nickname: 'writer', operator: false } })))
  await login('writer@example.invalid', 'test-password')
})
afterEach(() => vi.unstubAllGlobals())

it('reads a summary draft with an empty relation list and relationshipCount', async () => {
  const fetcher = vi.fn()
  fetcher.mockImplementation(async () => Response.json(draft(2, [], { relationshipCount: 82020, relationshipEpisodes: {} })))
  const repo = new HttpWorldStudioRepository(fetcher)
  const summary = await repo.readSummary!(id, undefined, 4)
  expect(fetcher.mock.calls[0][0]).toBe(`/api/v1/world-studios/${id}?episode=4&view=summary`)
  expect(summary.relationshipCount).toBe(82020)
  expect(summary.relationshipDegrees).toBeNull()
  expect(summary.world.settings.map((s) => s.item.id)).toEqual([a.item.id, b.item.id])
  await repo.readSummary!(id)
  expect(fetcher.mock.calls[1][0]).toBe(`/api/v1/world-studios/${id}?view=summary`)
})

it('gives the large summary read the proxy deadline instead of the 20s default', async () => {
  const timeout = vi.spyOn(AbortSignal, 'timeout')
  const fetcher = vi.fn().mockImplementation(async () => Response.json(draft(2, [], { relationshipCount: 82020, relationshipEpisodes: {} })))
  await new HttpWorldStudioRepository(fetcher).readSummary!(id)
  expect(timeout).toHaveBeenCalledWith(85000)
  timeout.mockRestore()
})

it('returns card degrees from a summary read and the updated degrees from a summary save', async () => {
  const degrees = { [a.item.id]: 4, [b.item.id]: 1 }
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(draft(2, [], { relationshipCount: 82020, relationshipDegrees: degrees, relationshipEpisodes: {} })))
    .mockResolvedValueOnce(Response.json(draft(3, [], { relationshipCount: 82020, relationshipDegrees: { [a.item.id]: 5 }, relationshipEpisodes: {} })))
  const repo = new HttpWorldStudioRepository(fetcher)
  const summary = await repo.readSummary!(id)
  expect(summary.relationshipDegrees).toEqual(degrees)
  const saved = await repo.saveStudioSummary!({ ...summary.world, description: '고침' })
  expect(saved.relationshipDegrees).toEqual({ [a.item.id]: 5 })
  expect(saved.version).toBe(3)
})

it('reads one card\'s relations and keeps the episode on the row', async () => {
  const fetcher = vi.fn().mockResolvedValue(Response.json({ relationships: [relationWire(relation)], relationshipEpisodes: { [relation.item.id]: 3 } }))
  const rows = await new HttpWorldStudioRepository(fetcher).readCardRelations!(id, a.item.id, 3)
  expect(fetcher.mock.calls[0][0]).toBe(`/api/v1/world-studios/${id}/cards/${a.item.id}/relationships?episode=3`)
  expect(rows).toHaveLength(1)
  expect(rows[0].item).toMatchObject({ id: relation.item.id, subjectId: a.item.id, targetId: b.item.id, fromEpisode: 3 })
})

it('queries visible-card relations with the body, csrf, and truncated flag', async () => {
  const fetcher = vi.fn().mockResolvedValue(Response.json({ relationships: [relationWire(relation)], relationshipEpisodes: {}, truncated: true }))
  const result = await new HttpWorldStudioRepository(fetcher).queryRelations!(id, [b.item.id, a.item.id])
  const [url, init] = fetcher.mock.calls[0]
  expect(url).toBe(`/api/v1/world-studios/${id}/relationships/query`)
  expect(init.method).toBe('POST')
  expect(init.headers).toEqual(expect.objectContaining({ 'X-CSRF-TOKEN': 'studio-csrf' }))
  expect(JSON.parse(init.body)).toEqual({ episode: null, cardIds: [b.item.id, a.item.id] })
  expect(result.truncated).toBe(true)
  expect(result.relationships[0].item.id).toBe(relation.item.id)
})

it('saves with the same merge body and asks for a summary response', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(draft(2, [], { relationshipCount: 10, relationshipEpisodes: {} })))
    .mockResolvedValueOnce(Response.json(draft(3, [], { relationshipCount: 10, relationshipEpisodes: {} })))
  const repo = new HttpWorldStudioRepository(fetcher)
  const loaded = (await repo.readSummary!(id)).world
  const edited: StudioWorld = { ...loaded, settings: loaded.settings.map((s, i) => i === 0 ? { ...s, item: { ...s.item, title: '변경' } } : s) }
  const saved = await repo.saveStudioSummary!(edited)
  const [url, init] = fetcher.mock.calls[1]
  const body = JSON.parse(init.body)
  expect(url).toBe(`/api/v1/world-studios/${id}/draft?view=summary`)
  expect(body.replace).toBe(false)
  expect(body.cards).toHaveLength(1)
  expect(body.cards[0]).toMatchObject({ id: a.item.id, title: '변경', lifecycle: 'active' })
  expect(body.relationships).toEqual([])
  expect(saved.settings.some((s) => s.item.kind === 'relation')).toBe(false)
  expect(saved.version).toBe(3)
})

it('refuses a summary save that would remove every relation loaded in the baseline', async () => {
  const fetcher = vi.fn().mockResolvedValue(Response.json(draft(2)))
  const repo = new HttpWorldStudioRepository(fetcher)
  const loaded = await repo.read(id)
  const cardsOnly = { ...loaded, settings: loaded.settings.filter((s) => s.item.kind !== 'relation') }
  await expect(repo.saveStudioSummary!(cardsOnly)).rejects.toThrow('대규모 세계관에서는 아직 지원하지 않아요')
  expect(fetcher).toHaveBeenCalledTimes(1)
})

it('marks summary cards lite and keeps the summary line when cardsLite is true', async () => {
  const imageId = crypto.randomUUID()
  const lite = { ...cardWire(a), body: '서버가 남긴 본문', summary: '원문 앞부분', aliases: ['별'], semanticMetadata: { revealFromEpisode: 3, imageId, studio: { userCategory: '분류', tags: ['태그'], aliases: ['별'], item: { ...a.item, text: '복제 본문' } }, characterDocs: { soul: '비밀', goal: '', episodes: {} } } }
  const other = { ...cardWire(b), body: '다른 본문', summary: '다른 요약' }
  const fetcher = vi.fn(async () => Response.json(draft(2, [], { relationshipCount: 82020, relationshipEpisodes: {}, cardsLite: true, cards: [lite, other] })))
  const summary = await new HttpWorldStudioRepository(fetcher).readSummary!(id)
  const row = summary.world.settings.find((s) => s.item.id === a.item.id)!
  expect(row.lite).toBe(true)
  expect(row.item.text).toBe('')
  expect(row.summary).toBe('원문 앞부분')
  expect(row.characterDocs).toBeUndefined()
  expect(row.revealFromEpisode).toBe(3)
  expect(row.imageId).toBe(imageId)
  expect(row.aliases).toEqual(['별'])
  expect(summary.world.settings.find((s) => s.item.id === b.item.id)).toMatchObject({ lite: true, summary: '다른 요약', item: { text: '' } })
})

it('leaves card bodies in place when a summary response has no cardsLite flag', async () => {
  const fetcher = vi.fn(async () => Response.json(draft(2, [], { relationshipCount: 1, relationshipEpisodes: {} })))
  const summary = await new HttpWorldStudioRepository(fetcher).readSummary!(id)
  expect(summary.world.settings.find((s) => s.item.id === a.item.id)?.item.text).toBe('원문')
  expect(summary.world.settings.every((s) => s.lite !== true)).toBe(true)
})

it('reads one full card on the card path', async () => {
  const full = { ...cardWire(a), body: '전체 본문', semanticMetadata: { studio: { ...a, item: { ...a.item, text: '전체 본문' } }, characterDocs: { soul: '말투', goal: '', episodes: { '1': '기억' } } } }
  const fetcher = vi.fn()
  fetcher.mockImplementation(async () => Response.json({ card: full }))
  const row = await new HttpWorldStudioRepository(fetcher).readCard!(id, a.item.id, 4)
  expect(fetcher.mock.calls[0][0]).toBe(`/api/v1/world-studios/${id}/cards/${a.item.id}?episode=4`)
  expect(row.item.text).toBe('전체 본문')
  expect(row.lite).toBeUndefined()
  expect(row.characterDocs).toMatchObject({ soul: '말투' })
})

it('does not send a summary save when a changed card is still lite', async () => {
  const lite = { ...cardWire(a), body: '', summary: '앞' }
  const fetcher = vi.fn(async () => Response.json(draft(2, [], { relationshipCount: 10, relationshipEpisodes: {}, cardsLite: true, cards: [lite, { ...cardWire(b), body: '', summary: '뒤' }] })))
  const repo = new HttpWorldStudioRepository(fetcher)
  const loaded = (await repo.readSummary!(id)).world
  const edited: StudioWorld = { ...loaded, settings: loaded.settings.map((s) => s.item.id === a.item.id ? { ...s, item: { ...s.item, title: '변경' } } : s) }
  await expect(repo.saveStudioSummary!(edited)).rejects.toThrow('대규모 세계관에서는 아직 지원하지 않아요')
  expect(fetcher).toHaveBeenCalledTimes(1)
})

it('keeps a loaded card body in the baseline so a later summary save does not send that card empty', async () => {
  const lite = (row: StudioSetting, summary: string) => ({ ...cardWire(row), body: '', summary })
  const full = { ...cardWire(a), body: '전체 본문', semanticMetadata: { studio: a } }
  const fetcher = vi.fn()
    .mockResolvedValueOnce(Response.json(draft(2, [], { relationshipCount: 10, relationshipEpisodes: {}, cardsLite: true, cards: [lite(a, '앞'), lite(b, '뒤')] })))
    .mockResolvedValueOnce(Response.json({ card: full }))
    .mockResolvedValueOnce(Response.json(draft(3, [], { relationshipCount: 10, relationshipEpisodes: {}, cardsLite: true, cards: [lite(a, '앞'), lite(b, '뒤')] })))
  const repo = new HttpWorldStudioRepository(fetcher)
  const loaded = (await repo.readSummary!(id)).world
  const opened = await repo.readCard!(id, a.item.id)
  const edited: StudioWorld = { ...loaded, description: '고침', settings: loaded.settings.map((s) => s.item.id === opened.item.id ? opened : s) }
  const saved = await repo.saveStudioSummary!(edited)
  const body = JSON.parse(fetcher.mock.calls[2][1].body)
  expect(body.cards).toEqual([])
  expect(saved.settings.find((s) => s.item.id === a.item.id)?.item.text).toBe('전체 본문')
  expect(saved.settings.find((s) => s.item.id === a.item.id)?.lite).toBeUndefined()
})

it('does not put a late card body into a baseline saved while that read was in flight', async () => {
  const lite = (row: StudioSetting, summary: string) => ({ ...cardWire(row), body: '', summary })
  const full = (body: string) => ({ ...cardWire(a), body, semanticMetadata: { studio: { ...a, item: { ...a.item, text: body } } } })
  const summary = (version: number) => Response.json(draft(version, [], { relationshipCount: 10, relationshipEpisodes: {}, cardsLite: true, cards: [lite(a, '앞'), lite(b, '뒤')] }))
  let release!: (value: Response) => void
  const fetcher = vi.fn()
    .mockResolvedValueOnce(summary(2))
    .mockImplementationOnce(() => new Promise<Response>((resolve) => { release = resolve }))
    .mockResolvedValueOnce(summary(3))
    .mockResolvedValueOnce(summary(4))
  const repo = new HttpWorldStudioRepository(fetcher)
  const loaded = (await repo.readSummary!(id)).world
  const pending = repo.readCard!(id, a.item.id)
  const opened = { ...loaded.settings[0], lite: undefined, item: { ...loaded.settings[0].item, text: '새 본문' } }
  const edited: StudioWorld = { ...loaded, description: '고침', settings: loaded.settings.map((s) => s.item.id === a.item.id ? opened : s) }
  const saved = await repo.saveStudioSummary!(edited)
  release(Response.json({ card: full('옛 본문') }))
  await pending
  await repo.saveStudioSummary!({ ...saved, description: '다시' })
  expect(JSON.parse(fetcher.mock.calls.at(-1)![1].body).cards).toEqual([])
})

it('refuses a summary save that removes one relation while another relation is saved in the same request', async () => {
  const other: StudioSetting = { ...relation, item: { ...relation.item, id: crypto.randomUUID(), title: '다른 관계', text: '남김' } }
  const fetcher = vi.fn().mockResolvedValue(Response.json(draft(2, [relationWire(relation), relationWire(other)])))
  const repo = new HttpWorldStudioRepository(fetcher)
  const loaded = await repo.read(id)
  const edited: StudioWorld = {
    ...loaded,
    settings: loaded.settings.flatMap((row) => {
      if (row.item.id === relation.item.id) return []
      if (row.item.id === other.item.id) return [{ ...row, item: { ...row.item, text: '고친 설명' } }]
      return [row]
    }),
  }
  await expect(repo.saveStudioSummary!(edited)).rejects.toThrow('대규모 세계관에서는 아직 지원하지 않아요')
  expect(fetcher).toHaveBeenCalledTimes(1)
})
