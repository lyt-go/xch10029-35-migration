<template>
  <section class="page" data-testid="rain-verify-workbench">
    <header class="page-head">
      <div>
        <h2>降雨核验工作台</h2>
        <p class="page-desc">接到原警来源迁移单后按原站小时核验，对照原发与补报，确认实际被预警采用的是哪一次。</p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" data-testid="reload-board" @click="reload">刷新核对</button>
      </div>
    </header>

    <p v-if="state === 'loading'" role="status">正在读取迁移单…</p>
    <p v-else-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>
    <p v-else-if="!items.length" class="empty-state">暂无来源迁移单</p>

    <template v-else>
      <article v-for="item in items" :key="item.迁移单号" class="verify-card" :data-testid="`ticket-${item.迁移单号}`">
        <header class="verify-head">
          <strong>{{ item.迁移单号 }} · 原警号 {{ item.原警号 }}</strong>
          <span class="badge" :data-status="item.来源核验状态">{{ item.来源核验状态 }}</span>
          <span>迁移状态：{{ item.迁移状态 }}</span>
          <span>可继续办理：{{ item.可继续办理 ? '是' : '否' }}</span>
        </header>

        <div class="verify-compare">
          <div data-testid="ticket-original">
            <h4>原发来源</h4>
            <p>{{ item.原发来源?.来源编号 ?? '—' }} · {{ item.原发来源?.校验 ?? '—' }}</p>
            <p class="muted">{{ recordLine(item.原发来源?.已核雨段) }}</p>
          </div>
          <div data-testid="ticket-supplement">
            <h4>补报来源</h4>
            <p>{{ item.补报来源?.来源编号 ?? '—' }} · {{ item.补报来源?.校验 ?? '—' }}</p>
            <p class="muted">{{ recordLine(item.补报来源?.已核雨段) }}</p>
          </div>
          <div>
            <h4>实际采用</h4>
            <p data-testid="ticket-adopted"><strong>{{ item.采用来源编号 || '—' }}</strong></p>
            <p class="muted">确认受理：{{ item.确认?.['受理号'] ?? '尚未确认' }}</p>
          </div>
        </div>

        <p class="muted">{{ item.提示 }}</p>
        <p data-testid="ticket-segment">已核雨段：{{ recordLine(item.已核雨段) }}</p>

        <form class="verify-form" @submit.prevent="verify(item.迁移单号)">
          <label>
            <span>RN 记录号</span>
            <input v-model="inputs[item.迁移单号].记录编号" :data-testid="`input-${item.迁移单号}-记录编号`" placeholder="RN-413" />
          </label>
          <label>
            <span>监测站点</span>
            <input v-model="inputs[item.迁移单号].监测站点" :data-testid="`input-${item.迁移单号}-监测站点`" />
          </label>
          <label>
            <span>记录时段</span>
            <input v-model="inputs[item.迁移单号].记录时段" :data-testid="`input-${item.迁移单号}-记录时段`" placeholder="2026-12-01 08:00-09:00" />
          </label>
          <label>
            <span>小时雨量</span>
            <input v-model="inputs[item.迁移单号].小时雨量" :data-testid="`input-${item.迁移单号}-小时雨量`" />
          </label>
          <label>
            <span>日累计雨量</span>
            <input v-model="inputs[item.迁移单号].日累计雨量" :data-testid="`input-${item.迁移单号}-日累计雨量`" />
          </label>
          <button class="btn primary" type="submit" :data-testid="`verify-${item.迁移单号}`" :disabled="busy === item.迁移单号">
            按原站小时核验
          </button>
        </form>
        <p v-if="notices[item.迁移单号]" class="source-notice" :data-testid="`notice-${item.迁移单号}`">
          {{ notices[item.迁移单号] }}
        </p>
      </article>

      <div class="table-scroll"><table class="data-table" data-testid="version-table">
        <thead>
          <tr><th>迁移单</th><th>版本</th><th>来源编号</th><th>状态</th><th>校验</th><th>采用</th></tr>
        </thead>
        <tbody>
          <template v-for="item in items" :key="`versions-${item.迁移单号}`">
            <tr v-for="version in item.来源版本" :key="`${item.迁移单号}-${version.版本}-${version.来源编号}`">
              <td>{{ item.迁移单号 }}</td>
              <td>{{ version.版本 }}</td>
              <td>{{ version.来源编号 }}</td>
              <td>{{ version.状态 ?? '—' }}</td>
              <td>{{ version.校验 ?? '—' }}</td>
              <td>{{ version.采用 ? '★ 采用' : '—' }}</td>
            </tr>
          </template>
        </tbody>
      </table></div>
    </template>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import {
  loadMigrationBoard,
  verifyRainfallAgainstTicket,
  type MigrationBoardItem,
} from '@/api/backend-service'

const items = ref<MigrationBoardItem[]>([])
const inputs = reactive<Record<string, Record<string, string>>>({})
const notices = reactive<Record<string, string>>({})
const state = ref<'loading' | 'ready' | 'error'>('loading')
const errorMessage = ref('')
const busy = ref('')

function ensureInput(ticketNo: string) {
  if (!inputs[ticketNo]) {
    inputs[ticketNo] = { 记录编号: '', 监测站点: '', 记录时段: '', 小时雨量: '', 日累计雨量: '' }
  }
  return inputs[ticketNo]
}

async function reload() {
  state.value = 'loading'
  errorMessage.value = ''
  try {
    const board = await loadMigrationBoard()
    items.value = board.items
    for (const item of board.items) ensureInput(item.迁移单号)
    state.value = 'ready'
  } catch (error) {
    state.value = 'error'
    errorMessage.value = error instanceof Error ? error.message : '核验单读取失败'
  }
}

async function verify(ticketNo: string) {
  busy.value = ticketNo
  errorMessage.value = ''
  notices[ticketNo] = ''
  try {
    const values = Object.fromEntries(
      Object.entries(ensureInput(ticketNo)).filter(([, value]) => value.trim()),
    )
    const result = await verifyRainfallAgainstTicket(ticketNo, values)
    notices[ticketNo] = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '核验失败'
  } finally {
    busy.value = ''
  }
}

function recordLine(record: Record<string, unknown> | null | undefined) {
  if (!record) return '—'
  return `${record['记录编号'] ?? record['id'] ?? '—'} · ${record['监测站点'] ?? '—'} · ${
    record['记录时段'] ?? record['记录日期'] ?? '—'
  } · ${record['小时雨量'] ?? '—'}`
}

onMounted(reload)
</script>

<style scoped>
.verify-card {
  border: 1px solid var(--border);
  border-radius: 10px;
  background: #fff;
  padding: 14px 16px;
  margin-bottom: 14px;
}
.verify-head {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  font-size: 14px;
}
.badge {
  border-radius: 999px;
  padding: 2px 10px;
  font-size: 12px;
  background: #ede7d3;
}
.badge[data-status='已核'] {
  background: #d6ecdd;
  color: #135c3d;
}
.verify-compare {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px;
  margin: 10px 0;
  font-size: 13px;
}
.verify-compare h4 {
  margin: 0 0 4px;
  color: var(--muted);
  font-weight: 600;
}
.verify-compare p {
  margin: 0;
}
.muted {
  color: var(--muted);
  font-size: 12px;
}
.verify-form {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: flex-end;
}
.verify-form label span {
  display: block;
  font-size: 12px;
  color: var(--muted);
}
.verify-form input {
  border: 1px solid #9eafa4;
  border-radius: 6px;
  padding: 6px 8px;
  font: inherit;
}
.source-notice {
  color: #135c3d;
  font-size: 13px;
  margin: 8px 0 0;
}
.nested {
  border: 0;
  font-size: 12px;
}
.empty-state {
  color: var(--muted);
  padding: 16px;
}
</style>
