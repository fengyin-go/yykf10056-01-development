import { request } from './client'

export type RoundOption = {
  id: number
  班次编号: string
  轮灌班次: string
  灌区编号: string
  渠口编号: string
  班次日期: string
  起止时刻: string
  status: string
}

export type ScheduledField = {
  排班ID: number
  排班编号: string
  田块编号: string
  田块名称: string
  申请ID: number | null
  申请编号: string
  配水量方: number
  排班状态: string
  取水联号: string
  取水联状态: string
  开闸时间: string
  实放水量方: number | null
}

export type AcceptableRequest = {
  申请ID: number
  申请编号: string
  田块编号: string
  田块名称: string
  申请水量方: number
  申请人: string
  申请时间: string
  可受理: boolean
  说明: string
}

export type CanalBoard = {
  渠口ID: number
  灌区编号: string
  灌区名称: string
  渠口编号: string
  渠口名称: string
  渠口状态: string
  轮灌班次: string
  班次状态: string
  班次ID: number
  设计流量: number
  可用水量方: number
  已排定水量方: number
  已出联水量方: number
  已开闸水量方: number
  剩余可受理水量方: number
  已排田块: ScheduledField[]
  仍可受理申请: AcceptableRequest[]
  待排申请数: number
  审批决定: string
  审批时间: string
  审批说明: string
}

export type RoundBoard = {
  ok: boolean
  round: string
  rounds: RoundOption[]
  boards: CanalBoard[]
  message: string
}

export type OperationResult = {
  ok: boolean
  message: string
  duplicate?: boolean
  request?: Record<string, unknown>
  schedule?: Record<string, unknown>
  slip?: Record<string, unknown>
  gate?: Record<string, unknown>
}

async function post(path: string, body: Record<string, unknown>): Promise<OperationResult> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return (await response.json()) as OperationResult
}

async function get<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error('轮灌排班数据读取失败')
  return (await response.json()) as T
}

export function loadBoard(round?: string): Promise<RoundBoard> {
  const query = round ? `?round=${encodeURIComponent(round)}` : ''
  return get<RoundBoard>(`/api/irrigation/board${query}`)
}

export function loadRequestTrace(id: number): Promise<Record<string, unknown>> {
  return get<Record<string, unknown>>(`/api/irrigation/requests/${id}`)
}

export function loadFieldSlips(fieldCode: string): Promise<Record<string, unknown>> {
  return get<Record<string, unknown>>(`/api/irrigation/fields/${encodeURIComponent(fieldCode)}/slips`)
}

export function loadSlipTrace(slipCode: string): Promise<Record<string, unknown>> {
  return get<Record<string, unknown>>(`/api/irrigation/slips/${encodeURIComponent(slipCode)}`)
}

export function createRequest(values: Record<string, string>): Promise<OperationResult> {
  return post('/api/irrigationrequest', { values })
}

export function scheduleRequest(id: number, operator = '管水员'): Promise<OperationResult> {
  return post(`/api/irrigation/requests/${id}/schedule`, { operator })
}

export function openByRequest(id: number, actual: string, operator = '管水员'): Promise<OperationResult> {
  return post(`/api/irrigation/requests/${id}/open`, {
    actual_quantity: actual,
    operator,
  })
}

export function openBySlip(
  slipCode: string,
  actual: string,
  fieldCode: string,
  operator = '管水员',
): Promise<OperationResult> {
  return post(`/api/irrigation/slips/${encodeURIComponent(slipCode)}/open`, {
    actual_quantity: actual,
    field_code: fieldCode,
    operator,
  })
}

export function delaySchedule(scheduleCode: string, reason: string, operator = '主管'): Promise<OperationResult> {
  return post(`/api/irrigation/schedules/${scheduleCode}/delay`, { reason, operator })
}

export function cancelSchedule(scheduleCode: string, reason: string, operator = '主管'): Promise<OperationResult> {
  return post(`/api/irrigation/schedules/${scheduleCode}/cancel`, { reason, operator })
}

export function approveRound(
  roundId: number,
  decision: string,
  incomingRequestCode?: string,
  operator = '主管',
): Promise<OperationResult> {
  return post(`/api/irrigation/rounds/${roundId}/approve`, {
    decision,
    incoming_request_code: incomingRequestCode,
    operator,
  })
}

export function setCapacity(
  canalId: number,
  available: string,
  reason: string,
  operator = '主管',
): Promise<OperationResult> {
  return post(`/api/irrigation/canals/${canalId}/capacity`, {
    available_quantity: available,
    reason,
    operator,
  })
}
