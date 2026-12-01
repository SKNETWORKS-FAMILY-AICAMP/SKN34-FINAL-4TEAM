import { z } from 'zod'
import { HttpEpisodeRepository } from './HttpEpisodeRepository'

const api = new HttpEpisodeRepository()
const countRows = z.array(z.object({
  primaryAspect: z.string().nullable(),
  isFeedback: z.boolean(),
  count: z.number().int().nonnegative(),
}))

export function commentFeedbackCounts(work: string, episode: number | null, signal?: AbortSignal) {
  const query = episode === null ? '' : `?episode=${episode}`
  return api.request(`/works/${encodeURIComponent(work)}/comment-feedback/counts${query}`, countRows, 'GET', undefined, signal)
}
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
