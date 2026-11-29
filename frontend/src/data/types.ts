/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 候选督办：从污染源按实际排口与发生时段检出、能承接线索事实的督办。 */
export type CandidateOrder = {
  rectify_order_id: number
  督办号: string
  污染问题: string
  调查环节: string
  经办组?: string
  经办人?: string
  转派状态: string
  督办开始: string
  督办结束: string
  覆盖时段: string
  同排口: boolean
  覆盖发生时段: boolean
  可承接事实: string[]
  承接说明: string
  已有关联: boolean
  关联状态: string | null
  可提交: boolean
  历史督办?: boolean
  不可提交原因?: string
}

export type ExcludedOrder = {
  rectify_order_id: number
  督办号: string
  调查环节: string | null
  督办开始: string | null
  督办结束: string | null
  不可为候选原因: string
}

export type RectifyLink = {
  id: number
  status: string
  pollution_src_id: number
  rectify_order_id: number
  督办号快照: string
  排口编号快照: string | null
  排口名称快照: string | null
  排放口位置快照: string | null
  污染源名称快照: string
  调查环节快照: string | null
  申请人: string
  申请时间: string
  受理人: string | null
  受理时间: string | null
  继续经办组: string | null
  继续经办人: string | null
  督办合并至: string | null
}

export type CandidateResult = {
  pollution_source_id: number
  pollution_source: { id: number; 污染源名称: string; 负责人: string }
  outfall: { 排口编号: string | null; 排口名称: string | null; 排放口位置: string | null }
  occurrence: { start: string; end: string; at: string; label: string }
  candidates: CandidateOrder[]
  history: CandidateOrder[]
  excluded: ExcludedOrder[]
  active_link: RectifyLink | null
  can_submit: boolean
  message: string
}

export type LinkSubmitResult = {
  ok: boolean
  message: string
  entry: RectifyLink | null
  code: string
  duplicated?: boolean
  active_link?: RectifyLink
  reason?: string
}

export type NextHandler = {
  scope: string
  rectify_order_id?: number
  pollution_source_id?: number
  督办号?: string
  调查环节?: string
  处理人: string | null
  处理组: string | null
  依据: string
  是否转派中?: boolean
  转派状态?: string
  合并至?: string
  关联督办号?: string | null
  关联状态?: string | null
  追踪链路?: {
    环节: string
    对象: string
    状态?: string
    处理人?: string | null
    处理组?: string | null
    依据?: string
  }[]
}

export type OrderContext = {
  rectify_order_id: number
  督办号: string
  调查环节: string | null
  经办组: string | null
  经办人: string | null
  转派状态: string
  关闭状态: string
  合并至: string | null
  links: RectifyLink[]
  next_handler: NextHandler | null
}

export type ActionResultWithEntry<T> = {
  ok: boolean
  message: string
  entry: T | null
}
