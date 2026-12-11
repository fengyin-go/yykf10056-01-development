<template>
  <section class="page schedule-page" data-module="irrigation">
    <header class="page-head">
      <div>
        <h2>轮灌排班</h2>
        <p class="page-desc">
          按灌区和渠口查看当班可用水量、已排田块和仍可受理的申请。
          余量只按本灌区本渠口核算，另一个灌区即使同名也不参与。
        </p>
      </div>
      <div class="page-actions">
        <label class="inline-field">
          <span>轮灌班次</span>
          <select v-model="selectedRound" data-testid="round-select" @change="reload">
            <option v-for="option in rounds" :key="`${option.灌区编号}-${option.渠口编号}-${option.轮灌班次}`" :value="option.轮灌班次">
              {{ option.轮灌班次 }}（{{ option.灌区编号 }} / {{ option.渠口编号 }}）
            </option>
          </select>
        </label>
        <button class="btn" data-testid="reload-board" type="button" @click="reload">刷新看板</button>
      </div>
    </header>

    <p v-if="boardMessage" class="status-legend" data-testid="board-message">{{ boardMessage }}</p>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">当班渠口</span>
        <strong class="stat-value" data-testid="canal-count">{{ boards.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已排田块</span>
        <strong class="stat-value" data-testid="scheduled-count">{{ totalScheduled }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">仍可受理申请</span>
        <strong class="stat-value" data-testid="acceptable-count">{{ totalAcceptable }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">当班剩余水量方</span>
        <strong class="stat-value" data-testid="remaining-quantity">{{ totalRemaining }}</strong>
      </article>
    </div>

    <article
      v-for="canal in boards"
      :key="`${canal.灌区编号}-${canal.渠口编号}`"
      class="canal-card"
      :data-testid="`canal-${canal.灌区编号}-${canal.渠口编号}`"
    >
      <header class="canal-head">
        <div>
          <h3>
            {{ canal.灌区名称 }} · {{ canal.渠口名称 }}
            <span class="canal-code">{{ canal.灌区编号 }} / {{ canal.渠口编号 }}</span>
          </h3>
          <p class="canal-meta">
            当班 {{ canal.轮灌班次 }} · {{ canal.渠口状态 }}
            <template v-if="canal.审批决定"> · 审批：{{ canal.审批决定 }}（{{ canal.审批说明 }}）</template>
          </p>
        </div>
        <div class="water-meters">
          <span>可用 <b data-testid="available">{{ canal.可用水量方 }}</b> 方</span>
          <span>已排 <b>{{ canal.已排定水量方 }}</b> 方</span>
          <span>已开闸 <b>{{ canal.已开闸水量方 }}</b> 方</span>
          <span class="rest">剩余可受理 <b data-testid="remaining">{{ canal.剩余可受理水量方 }}</b> 方</span>
        </div>
      </header>

      <form class="capacity-bar" @submit.prevent="submitCapacity(canal)">
        <label>
          <span>临时调整可用水量（方）</span>
          <input
            v-model="capacityDraft[canal.渠口ID]"
            :data-testid="`capacity-input-${canal.渠口ID}`"
            type="number"
            min="0"
            step="1"
          />
        </label>
        <button class="btn small" :data-testid="`capacity-submit-${canal.渠口ID}`" type="submit">
          登记降容
        </button>
        <button
          class="btn small"
          :data-testid="`approve-keep-${canal.渠口ID}`"
          type="button"
          @click="approve(canal, '保留原安排')"
        >
          保留甲的原安排
        </button>
        <button
          class="btn small"
          :data-testid="`approve-transfer-${canal.渠口ID}`"
          type="button"
          :disabled="!nextAcceptable(canal)"
          @click="approve(canal, '转给待受理申请')"
        >
          取消甲的取水并转给{{ nextAcceptable(canal)?.田块名称 || '待受理申请' }}
        </button>
      </form>

      <div class="board-grid">
        <section>
          <h4>已排下的田块</h4>
          <table class="data-table">
            <thead>
              <tr>
                <th>田块</th><th>排班编号</th><th>配水（方）</th><th>取水联</th>
                <th>状态</th><th>实放（方）</th><th>办理</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="field in canal.已排田块"
                :key="field.排班编号"
                :data-testid="`scheduled-${field.田块编号}`"
              >
                <td>{{ field.田块名称 }}<small>{{ field.田块编号 }}</small></td>
                <td>{{ field.排班编号 }}</td>
                <td>{{ field.配水量方 }}</td>
                <td>
                  {{ field.取水联号 }}
                  <small>{{ field.取水联状态 }}</small>
                </td>
                <td>{{ field.排班状态 }}</td>
                <td>{{ field.实放水量方 ?? '—' }}</td>
                <td class="row-actions">
                  <button
                    v-if="field.取水联状态 === '待开闸'"
                    class="link"
                    :data-testid="`open-slip-${field.田块编号}`"
                    type="button"
                    @click="askOpenSlip(field)"
                  >
                    凭联开闸
                  </button>
                  <button
                    v-if="field.排班状态 !== '已开闸'"
                    class="link"
                    :data-testid="`delay-${field.田块编号}`"
                    type="button"
                    @click="delay(field)"
                  >
                    延到下一班
                  </button>
                  <button
                    v-if="field.排班状态 !== '已开闸'"
                    class="link"
                    :data-testid="`cancel-${field.田块编号}`"
                    type="button"
                    @click="cancel(field)"
                  >
                    取消排班
                  </button>
                  <button
                    class="link"
                    :data-testid="`trace-${field.田块编号}`"
                    type="button"
                    @click="showRequestByCode(field.申请编号, field.申请ID)"
                  >
                    查申请
                  </button>
                </td>
              </tr>
              <tr v-if="!canal.已排田块.length">
                <td colspan="7" class="empty-state">本班还没有排下田块</td>
              </tr>
            </tbody>
          </table>
        </section>

        <section>
          <h4>仍可受理的申请</h4>
          <table class="data-table">
            <thead>
              <tr>
                <th>田块</th><th>申请水量（方）</th><th>申请人</th><th>结论</th><th>办理</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="item in canal.仍可受理申请"
                :key="item.申请编号"
                :data-testid="`request-${item.田块编号}`"
                :data-acceptable="item.可受理 ? 'yes' : 'no'"
              >
                <td>{{ item.田块名称 }}<small>{{ item.田块编号 }}</small></td>
                <td>{{ item.申请水量方 }}</td>
                <td>{{ item.申请人 }}</td>
                <td :class="item.可受理 ? 'ok-text' : 'error-text'">{{ item.说明 }}</td>
                <td class="row-actions">
                  <button
                    v-if="item.可受理"
                    class="link"
                    :data-testid="`schedule-request-${item.田块编号}`"
                    type="button"
                    @click="schedule(item)"
                  >
                    排班出联
                  </button>
                  <button
                    class="link"
                    :data-testid="`open-request-${item.田块编号}`"
                    type="button"
                    @click="askOpenRequest(item)"
                  >
                    凭申请办理
                  </button>
                  <button
                    class="link"
                    :data-testid="`trace-request-${item.田块编号}`"
                    type="button"
                    @click="showRequestByCode(item.申请编号, item.申请ID)"
                  >
                    查申请
                  </button>
                </td>
              </tr>
              <tr v-if="!canal.仍可受理申请.length">
                <td colspan="5" class="empty-state">本班没有待受理申请</td>
              </tr>
            </tbody>
          </table>
        </section>
      </div>
    </article>

    <article v-if="!boards.length" class="panel">
      <p class="empty-state" data-testid="no-board">当班没有可展示的渠口，请切换班次。</p>
    </article>

    <aside class="panel">
      <h3>登记田块用水申请</h3>
      <form class="inline-form" @submit.prevent="submitRequest">
        <label v-for="field in requestFields" :key="field" class="filter-item">
          <span>{{ field }}</span>
          <input v-model="requestDraft[field]" :data-testid="`request-${field}`" :required="field !== '田块名称' && field !== '备注说明'" />
        </label>
        <button class="btn primary" data-testid="submit-request" type="submit" :disabled="busy">
          提交申请
        </button>
      </form>
      <p class="page-desc">灌区编号和渠口编号要成对填写；另一个灌区也叫“东渠”时，编号不同就不会串用余量。</p>
    </aside>

    <section class="panel">
      <h3>取水联与开闸核对</h3>
      <form class="inline-form" @submit.prevent="lookupSlip">
        <label class="filter-item">
          <span>取水联号</span>
          <input v-model="slipLookup" data-testid="slip-lookup" placeholder="如 SLIP-20261211-0001" />
        </label>
        <button class="btn" data-testid="slip-lookup-submit" type="submit">查联</button>
      </form>
      <form v-if="fieldLookup" class="inline-form" @submit.prevent="lookupField">
        <label class="filter-item">
          <span>田块编号</span>
          <input v-model="fieldLookupCode" data-testid="field-lookup" placeholder="如 FIEL-0001" />
        </label>
        <button class="btn" data-testid="field-lookup-submit" type="submit">查该田块可取水联</button>
      </form>
      <button class="btn small" data-testid="field-slips" type="button" @click="loadField('FIEL-0001')">
        查看甲田可取水联
      </button>
      <pre v-if="traceResult" class="cross-result" data-testid="trace-result">{{ prettyTrace }}</pre>
    </section>

    <p v-if="errorMessage" class="error-text" data-testid="error-message">{{ errorMessage }}</p>
    <p v-if="actionMessage" class="ok-text" data-testid="action-message">{{ actionMessage }}</p>

    <div v-if="pendingOpen" class="modal-backdrop" data-testid="open-modal">
      <form class="modal" @submit.prevent="confirmOpen">
        <h3>登记实际开闸</h3>
        <p class="page-desc">{{ pendingOpen.description }}</p>
        <label class="create-field">
          <span>田块编号</span>
          <input v-model="pendingOpen.fieldCode" data-testid="open-field" />
        </label>
        <label class="create-field">
          <span>实放水量（方）</span>
          <input v-model="pendingOpen.actual" data-testid="open-actual" type="number" min="0" step="0.5" required />
        </label>
        <label class="create-field">
          <span>管水员</span>
          <input v-model="pendingOpen.operator" data-testid="open-operator" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="pendingOpen = null">取消</button>
          <button class="btn primary" data-testid="open-submit" type="submit" :disabled="busy">
            {{ busy ? '登记中…' : '确认开闸' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'

import {
  approveRound,
  cancelSchedule,
  createRequest,
  delaySchedule,
  loadBoard,
  loadFieldSlips,
  loadRequestTrace,
  loadSlipTrace,
  openByRequest,
  openBySlip,
  scheduleRequest,
  setCapacity,
  type AcceptableRequest,
  type CanalBoard,
  type RoundBoard,
  type RoundOption,
  type ScheduledField,
} from '@/api/irrigation'

const board = ref<RoundBoard | null>(null)
const rounds = ref<RoundOption[]>([])
const selectedRound = ref('')
const boardMessage = ref('')
const errorMessage = ref('')
const actionMessage = ref('')
const busy = ref(false)
const capacityDraft = reactive<Record<number, string>>({})
const traceResult = ref<Record<string, unknown> | null>(null)
const slipLookup = ref('')
const fieldLookupCode = ref('FIEL-0001')
const fieldLookup = ref(false)

const requestFields = ['灌区编号', '渠口编号', '轮灌班次', '田块编号', '田块名称', '申请水量方', '申请人', '备注说明']
const requestDraft = reactive<Record<string, string>>({})

const boards = computed(() => board.value?.boards ?? [])
const totalScheduled = computed(() => boards.value.reduce((sum, item) => sum + item.已排田块.length, 0))
const totalAcceptable = computed(() =>
  boards.value.reduce((sum, item) => sum + item.仍可受理申请.filter((row) => row.可受理).length, 0),
)
const totalRemaining = computed(() =>
  boards.value.reduce((sum, item) => sum + item.剩余可受理水量方, 0),
)
const prettyTrace = computed(() => (traceResult.value ? JSON.stringify(traceResult.value, null, 2) : ''))

type PendingOpen = {
  mode: 'slip' | 'request'
  id: number
  code: string
  description: string
  fieldCode: string
  actual: string
  operator: string
}
const pendingOpen = ref<PendingOpen | null>(null)

function nextAcceptable(canal: CanalBoard): AcceptableRequest | undefined {
  return canal.仍可受理申请.find((item) => item.可受理) ?? canal.仍可受理申请[0]
}

function applyRound(payload: RoundBoard) {
  board.value = payload
  rounds.value = payload.rounds
  if (!selectedRound.value || !payload.rounds.some((item) => item.轮灌班次 === selectedRound.value)) {
    selectedRound.value = payload.round
  }
  for (const canal of payload.boards) {
    capacityDraft[canal.渠口ID] = String(canal.可用水量方)
  }
  boardMessage.value = `${payload.round} · ${payload.message}`
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await loadBoard(selectedRound.value || undefined)
    applyRound(payload)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '轮灌看板读取失败'
  }
}

async function run(task: () => Promise<{ ok: boolean; message: string }>) {
  busy.value = true
  errorMessage.value = ''
  actionMessage.value = ''
  try {
    const result = await task()
    if (!result.ok) throw new Error(result.message)
    actionMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '办理失败'
  } finally {
    busy.value = false
  }
}

function approve(canal: CanalBoard, decision: string) {
  const incoming = decision === '转给待受理申请' ? nextAcceptable(canal)?.申请编号 : undefined
  void run(() => approveRound(canal.班次ID, decision, incoming))
}

function submitCapacity(canal: CanalBoard) {
  const draft = capacityDraft[canal.渠口ID]
  if (!draft) {
    errorMessage.value = '请先填写临时可用水量'
    return
  }
  void run(() => setCapacity(canal.渠口ID, draft, '渠口临时降容'))
}

function schedule(item: AcceptableRequest) {
  void run(() => scheduleRequest(item.申请ID))
}

function delay(field: ScheduledField) {
  void run(() => delaySchedule(field.排班编号, '渠口降容，延期至下一班'))
}

function cancel(field: ScheduledField) {
  void run(() => cancelSchedule(field.排班编号, '主管取消本班排班'))
}

function askOpenSlip(field: ScheduledField) {
  pendingOpen.value = {
    mode: 'slip',
    id: field.排班ID,
    code: field.取水联号,
    description: `${field.田块名称} 凭取水联 ${field.取水联号} 登记实际开闸，实放量会记回原轮灌安排。`,
    fieldCode: field.田块编号,
    actual: String(field.配水量方),
    operator: '管水员',
  }
}

function askOpenRequest(item: AcceptableRequest) {
  pendingOpen.value = {
    mode: 'request',
    id: item.申请ID,
    code: item.申请编号,
    description:
      `${item.田块名称} 凭申请 ${item.申请编号} 办理；如果本班已不能取水，会直接说明而不放水。`,
    fieldCode: item.田块编号,
    actual: String(item.申请水量方),
    operator: '管水员',
  }
}

async function confirmOpen() {
  if (!pendingOpen.value) return
  const draft = pendingOpen.value
  await run(() =>
    draft.mode === 'slip'
      ? openBySlip(draft.code, draft.actual, draft.fieldCode, draft.operator)
      : openByRequest(draft.id, draft.actual, draft.operator),
  )
  pendingOpen.value = null
}

async function submitRequest() {
  await run(() => createRequest({ ...requestDraft }))
  requestDraft['备注说明'] = ''
}

async function showRequestByCode(code: string, requestId?: number | null) {
  if (!code) return
  errorMessage.value = ''
  try {
    const id = requestId ?? (await requestIdByCode(code))
    traceResult.value = await loadRequestTrace(id)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '申请链路读取失败'
  }
}

async function requestIdByCode(code: string): Promise<number> {
  const response = await fetch(`/api/irrigationrequest?size=200&keyword=${encodeURIComponent(code)}`)
  if (!response.ok) throw new Error('申请查询失败')
  const payload = (await response.json()) as { items: Array<{ id: number; 申请编号: string }> }
  const match = payload.items.find((row) => row.申请编号 === code)
  if (!match) throw new Error(`申请 ${code} 不存在`)
  return match.id
}

async function lookupSlip() {
  if (!slipLookup.value.trim()) return
  errorMessage.value = ''
  try {
    traceResult.value = await loadSlipTrace(slipLookup.value.trim())
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '取水联读取失败'
  }
}

async function loadField(code: string) {
  fieldLookupCode.value = code
  fieldLookup.value = true
  await lookupField()
}

async function lookupField() {
  if (!fieldLookupCode.value.trim()) return
  fieldLookup.value = true
  errorMessage.value = ''
  try {
    traceResult.value = await loadFieldSlips(fieldLookupCode.value.trim())
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '田块取水联读取失败'
  }
}

onMounted(() => {
  requestDraft['灌区编号'] = '灌区-A'
  requestDraft['渠口编号'] = '东渠-01'
  requestDraft['轮灌班次'] = '2026-12-11 早班'
  requestDraft['申请人'] = '管水员'
  void reload()
})
</script>

<style scoped>
.canal-card {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 16px;
  margin-bottom: 18px;
}
.canal-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 12px;
  border-bottom: 1px solid var(--border);
  padding-bottom: 10px;
}
.canal-head h3 { margin: 0 0 4px; font-size: 17px; }
.canal-code { color: var(--muted); font-size: 12px; font-weight: 400; margin-left: 6px; }
.canal-meta { color: var(--muted); font-size: 12px; margin: 0; }
.water-meters { display: flex; flex-wrap: wrap; gap: 14px; font-size: 13px; align-items: center; }
.water-meters b { font-family: "IBM Plex Mono", monospace; font-size: 17px; }
.water-meters .rest b { color: #166534; }
.capacity-bar { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; margin: 12px 0; }
.capacity-bar label span { display: block; font-size: 12px; color: var(--muted); }
.capacity-bar input, .inline-field select { padding: 6px 10px; border: 1px solid var(--border); border-radius: 6px; font: inherit; }
.board-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); gap: 16px; }
.board-grid h4 { margin: 4px 0 8px; font-size: 14px; }
.board-grid td small { display: block; color: var(--muted); font-size: 11px; }
.inline-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.inline-form { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; }
.panel { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 14px; margin-bottom: 16px; }
.ok-text { color: #166534; }
</style>
