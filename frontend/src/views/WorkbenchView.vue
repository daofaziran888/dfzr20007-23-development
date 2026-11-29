<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="meta.key === 'pollution_src'"
              class="link"
              type="button"
              :data-testid="`candidate-open-${row.id}`"
              @click="openCandidates(row)"
            >
              检索候选督办
            </button>
            <button
              v-if="meta.key === 'rectify_order'"
              class="link"
              type="button"
              :data-testid="`order-open-${row.id}`"
              @click="openOrderView(row)"
            >
              查看关联网索/转派
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>

    <div
      v-if="candidateOpen"
      class="modal-backdrop"
      data-testid="candidate-modal"
      @click.self="closeCandidates"
    >
      <section class="modal candidate-modal">
        <header class="candidate-head">
          <div>
            <h3>检索候选督办</h3>
            <p class="page-desc">
              {{ candidateSource }} · 排口
              {{ candidateData?.outfall.排口编号 || candidateData?.outfall.排放口位置 || '未登记' }}
              · 发生时段 {{ candidateData?.occurrence.label }}
            </p>
          </div>
          <button class="btn ghost" type="button" data-testid="candidate-close" @click="closeCandidates">
            关闭
          </button>
        </header>

        <p v-if="candidateLoading" class="empty-state">检索中…</p>
        <p v-else-if="candidateError" class="error-text">{{ candidateError }}</p>

        <template v-else-if="candidateData">
          <p class="candidate-hint" data-testid="candidate-message">{{ candidateData.message }}</p>

          <article
            v-for="item in candidateData.candidates"
            :key="item.rectify_order_id"
            class="candidate-card"
            :data-testid="`candidate-${item.rectify_order_id}`"
          >
            <div class="candidate-card-head">
              <strong>{{ item.督办号 }}</strong>
              <span class="candidate-window">{{ item.覆盖时段 }}</span>
              <span class="tag">{{ item.调查环节 }}</span>
              <span v-if="item.转派状态 === '转派中'" class="tag warn">转派中</span>
            </div>
            <p class="candidate-problem">{{ item.污染问题 }}</p>
            <dl class="candidate-facts">
              <dt>可承接事实</dt>
              <dd>
                <ul>
                  <li v-for="fact in item.可承接事实" :key="fact">{{ fact }}</li>
                </ul>
              </dd>
              <dt>当前经办</dt>
              <dd>{{ item.经办组 || '—' }} / {{ item.经办人 || '—' }}</dd>
            </dl>
            <div class="candidate-card-actions">
              <button
                class="btn primary"
                type="button"
                :disabled="!item.可提交 || submitting"
                :data-testid="`candidate-submit-${item.rectify_order_id}`"
                @click="submitLink(item)"
              >
                {{ item.已有关联 ? '已提交关联' : '提交督办关联申请' }}
              </button>
            </div>
          </article>

          <p v-if="!candidateData.candidates.length" class="empty-state" data-testid="candidate-empty">
            本排口没有覆盖发生时段的未关闭督办
          </p>

          <details v-if="candidateData.history.length" class="candidate-history">
            <summary>可追溯的历史督办（已关闭/已合并，不可提交）</summary>
            <p v-for="item in candidateData.history" :key="item.rectify_order_id">
              {{ item.督办号 }} · {{ item.调查环节 }} · {{ item.覆盖时段 }} ·
              {{ item.不可提交原因 }}
            </p>
          </details>

          <details v-if="candidateData.excluded.length" class="candidate-history">
            <summary>其余未入选督办与原因</summary>
            <p v-for="item in candidateData.excluded" :key="item.rectify_order_id">
              {{ item.督办号 }} · {{ item.不可为候选原因 }}
            </p>
          </details>

          <section class="candidate-links">
            <h4>该线索的督办关联</h4>
            <p v-if="!sourceLinks.length" class="empty-state">尚未提交督办关联申请</p>
            <table v-else class="data-table">
              <thead>
                <tr>
                  <th>督办号（当时快照）</th>
                  <th>排口快照</th>
                  <th>状态</th>
                  <th>受理人</th>
                  <th>继续经办</th>
                  <th>备注</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="link in sourceLinks" :key="link.id">
                  <td>{{ link.督办号快照 }}</td>
                  <td>{{ link.排口编号快照 || link.排放口位置快照 || '—' }}</td>
                  <td>{{ link.status }}</td>
                  <td>{{ link.受理人 || '—' }}</td>
                  <td>
                    {{ link.继续经办组 || '—' }} / {{ link.继续经办人 || '—' }}
                    <span v-if="link.督办合并至" class="tag">已合并至 {{ link.督办合并至 }}</span>
                  </td>
                  <td>{{ link.督办合并至 ? '按原督办号追溯' : '—' }}</td>
                </tr>
              </tbody>
            </table>
          </section>
        </template>
      </section>
    </div>

    <div
      v-if="orderOpen"
      class="modal-backdrop"
      data-testid="order-modal"
      @click.self="closeOrderView"
    >
      <section class="modal candidate-modal">
        <header class="candidate-head">
          <div>
            <h3>督办 {{ orderContext?.督办号 }}</h3>
            <p class="page-desc">
              调查环节 {{ orderContext?.调查环节 || '未登记' }} · 经办
              {{ orderContext?.经办组 || '—' }} / {{ orderContext?.经办人 || '—' }} ·
              {{ orderContext?.转派状态 }} · {{ orderContext?.关闭状态 }}
            </p>
          </div>
          <button class="btn ghost" type="button" data-testid="order-close" @click="closeOrderView">
            关闭
          </button>
        </header>

        <p v-if="orderLoading" class="empty-state">读取中…</p>
        <p v-else-if="orderError" class="error-text">{{ orderError }}</p>

        <template v-else-if="orderContext">
          <section class="candidate-links">
            <h4>按关联申请受理线索</h4>
            <p v-if="!orderContext.links.length" class="empty-state" data-testid="order-links-empty">
              本督办暂无督办关联申请
            </p>
            <table v-else class="data-table">
              <thead>
                <tr>
                  <th>线索</th>
                  <th>排口</th>
                  <th>状态</th>
                  <th>受理人</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="link in orderContext.links" :key="link.id">
                  <td>{{ link.污染源名称快照 }}</td>
                  <td>{{ link.排口编号快照 || link.排放口位置快照 || '—' }}</td>
                  <td>{{ link.status }}</td>
                  <td>{{ link.受理人 || '—' }}</td>
                  <td class="row-actions">
                    <button
                      v-if="link.status === '待受理'"
                      class="link"
                      type="button"
                      :data-testid="`order-accept-${link.id}`"
                      @click="acceptLink(link)"
                    >
                      受理线索
                    </button>
                    <span v-else>—</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </section>

          <section class="candidate-links">
            <h4>转派给其他经办组</h4>
            <form class="filter-bar" @submit.prevent="transferOrder">
              <label class="filter-item">
                <span>转入经办组</span>
                <input v-model="transferGroup" data-testid="transfer-group" placeholder="如 溯源三组" />
              </label>
              <label class="filter-item">
                <span>转入经办人</span>
                <input v-model="transferPerson" data-testid="transfer-person" placeholder="如 王新" />
              </label>
              <button class="btn primary" data-testid="transfer-submit" type="submit" :disabled="orderSubmitting">
                提交转派
              </button>
            </form>
          </section>

          <section class="candidate-links">
            <h4>真正的下一位处理人</h4>
            <p data-testid="order-next-handler">
              <template v-if="orderContext.next_handler">
                {{ orderContext.next_handler.处理组 || '—' }} /
                {{ orderContext.next_handler.处理人 || '—' }}
                <span class="tag">{{ orderContext.next_handler.依据 }}</span>
              </template>
              <template v-else>—</template>
            </p>
          </section>

          <p v-if="orderMessage" class="candidate-hint" data-testid="order-message">{{ orderMessage }}</p>
        </template>
      </section>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  acceptRectifyLink,
  createEntry,
  downloadEntries,
  listEntries,
  loadCandidateOrders,
  loadOrderContext,
  loadSourceLinks,
  moduleMeta,
  runAction as applyAction,
  submitRectifyLink,
  transferRectifyOrder,
} from '@/api/backend-service'
import type {
  CandidateOrder,
  CandidateResult,
  EntryRow,
  OrderContext,
  RectifyLink,
} from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

// ============================================================
// 排污溯源：检索候选督办 → 提交督办关联申请
// ============================================================
const candidateOpen = ref(false)
const candidateLoading = ref(false)
const candidateError = ref('')
const candidateData = ref<CandidateResult | null>(null)
const candidateSource = ref('')
const sourceLinks = ref<RectifyLink[]>([])
const submitting = ref(false)

async function refreshCandidates(sourceId: number) {
  candidateLoading.value = true
  candidateError.value = ''
  try {
    const [candidates, links] = await Promise.all([
      loadCandidateOrders(sourceId),
      loadSourceLinks(sourceId),
    ])
    candidateData.value = candidates
    sourceLinks.value = links.items
  } catch (error) {
    candidateError.value = error instanceof Error ? error.message : '候选督办检索失败'
  } finally {
    candidateLoading.value = false
  }
}

async function openCandidates(row: EntryRow) {
  const sourceId = Number(row.id)
  candidateSource.value = String(row['污染源名称'] ?? row.id)
  candidateOpen.value = true
  candidateData.value = null
  sourceLinks.value = []
  await refreshCandidates(sourceId)
}

function closeCandidates() {
  candidateOpen.value = false
  candidateData.value = null
  sourceLinks.value = []
  candidateError.value = ''
}

async function submitLink(item: CandidateOrder) {
  if (!candidateData.value || !item.可提交 || submitting.value) return
  submitting.value = true
  candidateError.value = ''
  try {
    const result = await submitRectifyLink(
      candidateData.value.pollution_source_id,
      item.rectify_order_id,
      candidateData.value.pollution_source.负责人,
    )
    if (!result.ok) throw new Error(result.message)
    // 提交后重新检索：旧列表不能再次并单，候选会整体锁定
    await refreshCandidates(candidateData.value.pollution_source_id)
  } catch (error) {
    candidateError.value = error instanceof Error ? error.message : '提交督办关联失败'
  } finally {
    submitting.value = false
  }
}

// ============================================================
// 督办整改：按关联申请受理线索 / 转派 / 下一位处理人
// ============================================================
const orderOpen = ref(false)
const orderLoading = ref(false)
const orderError = ref('')
const orderMessage = ref('')
const orderContext = ref<OrderContext | null>(null)
const orderSubmitting = ref(false)
const transferGroup = ref('')
const transferPerson = ref('')

async function refreshOrderContext(orderId: number) {
  orderLoading.value = true
  orderError.value = ''
  try {
    orderContext.value = await loadOrderContext(orderId)
  } catch (error) {
    orderError.value = error instanceof Error ? error.message : '督办关联视角读取失败'
  } finally {
    orderLoading.value = false
  }
}

async function openOrderView(row: EntryRow) {
  orderOpen.value = true
  orderMessage.value = ''
  orderContext.value = null
  transferGroup.value = ''
  transferPerson.value = ''
  await refreshOrderContext(Number(row.id))
}

function closeOrderView() {
  orderOpen.value = false
  orderContext.value = null
  orderError.value = ''
  orderMessage.value = ''
}

async function acceptLink(link: RectifyLink) {
  if (!orderContext.value || orderSubmitting.value) return
  orderSubmitting.value = true
  orderError.value = ''
  try {
    const result = await acceptRectifyLink(
      link.id,
      orderContext.value.rectify_order_id,
      orderContext.value.经办人 || '督办经办',
    )
    if (!result.ok) throw new Error(result.message)
    orderMessage.value = result.message
    await refreshOrderContext(orderContext.value.rectify_order_id)
  } catch (error) {
    orderError.value = error instanceof Error ? error.message : '受理线索失败'
  } finally {
    orderSubmitting.value = false
  }
}

async function transferOrder() {
  if (!orderContext.value || orderSubmitting.value) return
  orderSubmitting.value = true
  orderError.value = ''
  try {
    const result = await transferRectifyOrder(
      orderContext.value.rectify_order_id,
      transferGroup.value.trim(),
      transferPerson.value.trim(),
    )
    if (!result.ok) throw new Error(result.message)
    orderMessage.value = result.message
    transferGroup.value = ''
    transferPerson.value = ''
    await refreshOrderContext(orderContext.value.rectify_order_id)
  } catch (error) {
    orderError.value = error instanceof Error ? error.message : '转派失败'
  } finally {
    orderSubmitting.value = false
  }
}

onMounted(reload)
</script>
