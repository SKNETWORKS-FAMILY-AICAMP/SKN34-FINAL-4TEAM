import { expect, it } from 'vitest'
import { newSetting } from '../../../../domain/entities/studioWorld'
import { buildSettingRelationshipMap, hideCardTypes } from './characterMap'
import { topRelationCards } from './topRelationCards'

const node = (id: string) => ({ id })

it('keeps the top N by degree and drops the next card at the boundary', () => {
  const nodes = [node('a'), node('b'), node('c')]
  const degrees = new Map([['a', 3], ['b', 2], ['c', 1]])
  expect(topRelationCards(nodes, degrees, 2, false).map((n) => n.id)).toEqual(['a', 'b'])
  expect(topRelationCards(nodes, degrees, 3, false).map((n) => n.id)).toEqual(['a', 'b', 'c'])
})

it('breaks degree ties by the existing order', () => {
  const nodes = [node('b'), node('a'), node('c')]
  const degrees = new Map([['a', 5], ['b', 5], ['c', 1]])
  expect(topRelationCards(nodes, degrees, 1, false).map((n) => n.id)).toEqual(['b'])
  expect(topRelationCards(nodes, degrees, 2, false).map((n) => n.id)).toEqual(['b', 'a'])
})

it('hides degree 0 cards unless asked, and then only in the leftover slots', () => {
  const nodes = [node('a'), node('o1'), node('b'), node('o2')]
  const degrees = new Map([['a', 2], ['b', 1]])
  expect(topRelationCards(nodes, degrees, 2, false).map((n) => n.id)).toEqual(['a', 'b'])
  expect(topRelationCards(nodes, degrees, 2, true).map((n) => n.id)).toEqual(['a', 'b'])
  expect(topRelationCards(nodes, degrees, 3, true).map((n) => n.id)).toEqual(['a', 'o1', 'b'])
  expect(topRelationCards(nodes, degrees, 4, true).map((n) => n.id)).toEqual(['a', 'o1', 'b', 'o2'])
})

it('ranks only the cards left after the type filter', () => {
  const place = newSetting('places'), hero = newSetting('people'), extra = newSetting('people')
  place.item.title = '성'
  hero.item.title = '주인공'
  extra.item.title = '조연'
  const graph = buildSettingRelationshipMap([place, hero, extra])
  const degrees = new Map([[place.item.id, 9], [hero.item.id, 2], [extra.item.id, 1]])
  const filtered = hideCardTypes(graph, new Set(['location']))
  expect(topRelationCards(filtered.nodes, degrees, 1, false).map((n) => n.id)).toEqual([hero.item.id])
  expect(topRelationCards(graph.nodes, degrees, 1, false).map((n) => n.id)).toEqual([place.item.id])
})
