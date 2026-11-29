import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  ActionResultWithEntry,
  CandidateResult,
  EntryRow,
  LinkSubmitResult,
  OrderContext,
  OverviewResult,
  PageResult,
  RectifyLink,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ============================================================
// 排污溯源 → 候选督办检索 / 督办关联申请
// ============================================================

export async function loadCandidateOrders(
  sourceId: number,
  options: { at?: string; start?: string; end?: string } = {},
): Promise<CandidateResult> {
  const query = new URLSearchParams()
  if (options.at) query.set('at', options.at)
  if (options.start) query.set('start', options.start)
  if (options.end) query.set('end', options.end)
  const suffix = query.toString() ? `?${query.toString()}` : ''
  const response = await request(`/api/biz/pollution-source/${sourceId}/candidate-orders${suffix}`)
  if (!response.ok) throw new Error('候选督办检索失败')
  return await response.json()
}

export async function loadSourceLinks(sourceId: number): Promise<{
  pollution_source_id: number
  items: RectifyLink[]
  active: RectifyLink | null
  total: number
}> {
  const response = await request(`/api/biz/pollution-source/${sourceId}/rectify-links`)
  if (!response.ok) throw new Error('督办关联记录读取失败')
  return await response.json()
}

export async function submitRectifyLink(
  sourceId: number,
  orderId: number,
  applicant: string,
): Promise<LinkSubmitResult> {
  const response = await request(`/api/biz/pollution-source/${sourceId}/rectify-links`, {
    method: 'POST',
    body: JSON.stringify({ rectify_order_id: orderId, applicant }),
  })
  return await response.json()
}

export async function loadOrderContext(orderId: number): Promise<OrderContext> {
  const response = await request(`/api/biz/rectify-order/${orderId}/context`)
  if (!response.ok) throw new Error('督办关联视角读取失败')
  return await response.json()
}

export async function acceptRectifyLink(
  linkId: number,
  orderId: number,
  acceptor: string,
): Promise<ActionResultWithEntry<RectifyLink>> {
  const response = await request(`/api/biz/rectify-links/${linkId}/accept`, {
    method: 'POST',
    body: JSON.stringify({ rectify_order_id: orderId, acceptor }),
  })
  return await response.json()
}

export async function transferRectifyOrder(
  orderId: number,
  toGroup: string,
  toPerson: string,
): Promise<ActionResultWithEntry<Record<string, unknown>>> {
  const response = await request(`/api/biz/rectify-order/${orderId}/transfer`, {
    method: 'POST',
    body: JSON.stringify({ to_group: toGroup, to_person: toPerson }),
  })
  return await response.json()
}
