import { request } from './client'
import { fetchJson } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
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

export type WarningVersion = {
  版本: number
  来源编号: string
  来源模块?: string
  状态?: string
  校验?: string
  采用?: boolean
  旧触发来源?: string
  旧触发数据ID?: string | number | null
  迁移单号?: string
  说明?: string
  已核雨段?: Record<string, unknown> | null
  [key: string]: unknown
}

export type WarningSource = {
  版本: number
  类别: string
  来源编号: string
  校验: string
  采用: boolean
  同站: boolean
  同时段: boolean
  说明?: string
  记录?: Record<string, unknown> | null
  已核雨段?: Record<string, unknown> | null
}

export type WarningHistory = {
  预警编号: string
  警次编号: string
  旧警次: Record<string, unknown>
  旧来源字段: Record<string, unknown>
  来源版本: WarningVersion[]
  当前采用: { 来源编号: string; 版本: number }
  来源记录: Record<string, unknown> | null
  迁移单: Record<string, unknown> | null
  核验: {
    来源核验状态: string
    目标站点: string
    目标时段: string
    已核雨段: Record<string, unknown> | null
    原发来源: WarningSource | null
    补报来源: WarningSource | null
    候选: WarningSource[]
    采用来源编号: string
    可继续办理: boolean
    提示: string
    迁移状态?: string
  }
  确认: Record<string, unknown> | null
  可继续办理: boolean
  提示: string
}

export type MigrationBoardItem = {
  迁移单: Record<string, unknown>
  迁移单号: string
  迁移状态: string
  原警号: string
  预警编号: string
  原发来源: WarningSource | null
  补报来源: WarningSource | null
  候选: WarningSource[]
  已核雨段: Record<string, unknown> | null
  来源核验状态: string
  采用来源编号: string
  可继续办理: boolean
  提示: string
  来源版本: WarningVersion[]
  确认: Record<string, unknown> | null
}

export async function loadWarningHistory(warningNo: string): Promise<WarningHistory> {
  return await fetchJson<WarningHistory>(`/api/warning-source/${encodeURIComponent(warningNo)}`)
}

export async function loadWarningByEntry(entryId: number): Promise<WarningHistory> {
  const response = await request(`/api/early_warning/${entryId}`)
  if (!response.ok) throw new Error('预警回查失败')
  const row = await response.json()
  const number = String(row['预警编号'] ?? row['原警号'] ?? entryId)
  return await loadWarningHistory(number)
}

export async function confirmWarning(
  warningNo: string,
  values: Record<string, unknown> = {},
): Promise<ActionResult> {
  const response = await request(`/api/warning-source/${encodeURIComponent(warningNo)}/confirm`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function submitWarningDraft(
  warningNo: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/warning-source/${encodeURIComponent(warningNo)}/versions`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function loadMigrationBoard(): Promise<{ total: number; items: MigrationBoardItem[] }> {
  return await fetchJson<{ total: number; items: MigrationBoardItem[] }>('/api/warning-migration/board')
}

export async function verifyRainfallAgainstTicket(
  ticketNo: string,
  values: Record<string, unknown>,
): Promise<ActionResult> {
  const response = await request(`/api/warning-migration/${encodeURIComponent(ticketNo)}/verify`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}
