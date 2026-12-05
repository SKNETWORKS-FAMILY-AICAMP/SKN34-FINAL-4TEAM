import { z } from 'zod'
import { HttpEpisodeRepository } from './HttpEpisodeRepository'

const api = new HttpEpisodeRepository()
const inbox = z.object({
  total: z.number().int().nonnegative(),
  pending: z.number().int().nonnegative(),
  failed: z.number().int().nonnegative(),
  items: z.array(z.object({ id: z.string(), episodeNumber: z.number().int().positive(), body: z.string() })),
})

export function commentFeedback(work: string, episode: number | null, offset: number, size: number, signal?: AbortSignal) {
  const query = new URLSearchParams({ offset: String(offset), size: String(size) })
  if (episode !== null) query.set('episode', String(episode))
  return api.request(`/works/${encodeURIComponent(work)}/comment-feedback?${query}`, inbox, 'GET', undefined, signal)
}

const multiInbox = inbox.extend({
  completed: z.number().int().nonnegative(), feedback: z.number().int().nonnegative(),
  legacy: z.number().int().nonnegative(), unclassified: z.number().int().nonnegative(),
  counts: z.array(z.object({ aspect: z.string(), positive: z.number().int().nonnegative(),
    negative: z.number().int().nonnegative(), uncertain: z.number().int().nonnegative() })),
})

export function multiCommentFeedback(work: string, episode: number | null, aspect: string | null,
  direction: string | null, offset: number, signal?: AbortSignal) {
  const query = new URLSearchParams({ offset: String(offset), size: '20' })
  if (episode !== null) query.set('episode', String(episode))
  if (aspect && direction) { query.set('aspect', aspect); query.set('direction', direction) }
  return api.request(`/works/${encodeURIComponent(work)}/comment-feedback/multi?${query}`, multiInbox, 'GET', undefined, signal)
}
