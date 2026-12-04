<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  confirmWarning,
  loadWarningHistory,
  submitWarningDraft,
  type WarningHistory,
} from '@/api/backend-service'

const props = defineProps<{ warningNo: string }>()
const emit = defineEmits<{ (event: 'close'): void; (event: 'changed'): void }>()

const history = ref<WarningHistory | null>(null)
const loading = ref(true)
const errorMessage = ref('')
const notice = ref('')
const draftValues = ref<Record<string, string>>({})
const busy = ref(false)

const versions = computed(() => history.value?.来源版本 ?? [])
const original = computed(() => history.value?.核验.原发来源 ?? null)
const supplement = computed(() => history.value?.核验.补报来源 ?? null)
const adopted = computed(() => history.value?.当前采用 ?? { 来源编号: '', 版本: 0 })

async function reload() {
  loading.value = true
  errorMessage.value = ''
  try {
    history.value = await loadWarningHistory(props.warningNo)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '预警回查失败'
  } finally {
    loading.value = false
  }
}

async function confirm() {
  busy.value = true
  errorMessage.value = ''
  notice.value = ''
  try {
    const result = await confirmWarning(props.warningNo, {})
    notice.value = result.message
    if (!result.message.includes('失败')) emit('changed')
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '确认失败'
  } finally {
    busy.value = false
  }
}

async function submitDraft() {
  busy.value = true
  errorMessage.value = ''
  notice.value = ''
  try {
    const result = await submitWarningDraft(props.warningNo, draftValues.value)
    notice.value = result.message
    await reload()
    emit('changed')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '草稿提交失败'
  } finally {
    busy.value = false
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

<template>
  <aside class="source-panel" data-testid="warning-source-panel">
    <header class="source-head">
      <div>
        <h3>来源关系 · {{ warningNo }}</h3>
        <p class="page-desc">{{ history?.警次编号 ?? '' }}</p>
      </div>
      <button class="btn ghost" type="button" data-testid="close-source-panel" @click="emit('close')">
        关闭
      </button>
    </header>

    <p v-if="loading" role="status">正在读取来源关系…</p>
    <p v-else-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>
    <template v-else-if="history">
      <div class="source-verify" :class="{ blocked: !history.可继续办理 }">
        <strong>来源核验：{{ history.核验.来源核验状态 }}</strong>        <span data-testid="source-hint">{{ history.提示 }}</span>
        <span>
          原站 {{ history.核验.目标站点 || '—' }} / 原本时段 {{ history.核验.目标时段 || '—' }}
        </span>
        <span data-testid="verified-segment">
          已核雨段：{{ recordLine(history.核验.已核雨段) }}
        </span>
        <span>确认受理：{{ history.确认?.['受理号'] ?? '尚未确认' }}（
          {{ history.确认?.['来源编号'] ?? '—' }}）</span>
      </div>

      <dl class="source-old" data-testid="legacy-snapshot">
        <dt>旧警次</dt>
        <dd>{{ history.旧警次['警次编号'] }}（id {{ history.旧警次['id'] }}，{{ history.旧警次['status'] }}）</dd>
        <dt>旧触发来源</dt>
        <dd>{{ history.旧来源字段['触发来源'] }} / 数据ID {{ history.旧来源字段['触发数据ID'] }}</dd>
        <dt>此前实际采用</dt>
        <dd data-testid="legacy-adopted">{{ history.旧来源字段['采用来源编号'] ?? history.旧警次['采用来源编号'] }}</dd>
      </dl>

      <table class="data-table source-versions">
        <thead>
          <tr><th>版本</th><th>来源编号</th><th>状态</th><th>核验</th><th>采用</th><th>雨段</th></tr>
        </thead>
        <tbody>
          <tr v-for="item in versions" :key="`${item.版本}-${item.来源编号}`" :data-testid="`version-${item.版本}`">
            <td>{{ item.版本 }}</td>
            <td>{{ item.来源编号 }}</td>
            <td>{{ item.状态 ?? '—' }}</td>
            <td>{{ item.校验 ?? '—' }}</td>
            <td>{{ item.采用 ? '★ 采用' : '—' }}</td>
            <td>{{ recordLine(item.已核雨段) }}</td>
          </tr>
        </tbody>
      </table>

      <div class="source-compare">
        <p data-testid="compare-original">
          原发 {{ original?.来源编号 ?? '—' }}：{{ original?.校验 ?? '—' }}
          {{ original?.说明 ? `（${original.说明}）` : '' }}
        </p>
        <p data-testid="compare-supplement">
          补报 {{ supplement?.来源编号 ?? '—' }}：{{ supplement?.校验 ?? '—' }}
          {{ supplement?.说明 ? `（${supplement.说明}）` : '' }}
        </p>
        <p>实际采用：<strong data-testid="compare-adopted">{{ adopted.来源编号 || '—' }}（版本 {{ adopted.版本 }}）</strong></p>
      </div>

      <div class="page-actions">
        <button class="btn primary" type="button" data-testid="confirm-warning" :disabled="busy" @click="confirm">
          按原警号确认发布
        </button>
      </div>
      <p v-if="notice" class="source-notice" data-testid="source-notice">{{ notice }}</p>

      <form class="draft-form" @submit.prevent="submitDraft">
        <h4>新草稿（作为新来源版本追加）</h4>
        <label v-for="field in ['触发来源', '触发数据ID', '采用来源编号', '监测站点', '记录日期', '备注说明']" :key="field">
          <span>{{ field }}</span>
          <input v-model="draftValues[field]" :data-testid="`draft-${field}`" />
        </label>
        <button class="btn" type="submit" data-testid="submit-draft" :disabled="busy">提交草稿</button>
      </form>
    </template>
  </aside>
</template>

<style scoped>
.source-panel {
  position: fixed;
  right: 0;
  top: 0;
  bottom: 0;
  width: min(560px, 100vw);
  overflow-y: auto;
  background: #fff;
  border-left: 1px solid var(--border);
  box-shadow: -12px 0 32px rgb(15 23 42 / 16%);
  padding: 18px 22px;
  z-index: 30;
}
.source-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}
.source-verify {
  display: grid;
  gap: 4px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #edf5ee;
  font-size: 13px;
  margin: 10px 0;
}
.source-verify.blocked {
  background: #fdeeee;
}
.source-old {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 4px 12px;
  font-size: 13px;
  margin: 10px 0;
}
.source-old dt {
  color: var(--muted);
}
.source-old dd {
  margin: 0;
}
.source-versions {
  border: 1px solid var(--border);
  border-radius: 8px;
  font-size: 12px;
}
.source-compare {
  font-size: 13px;
  margin: 10px 0;
}
.source-notice {
  color: #135c3d;
  font-size: 13px;
}
.draft-form {
  display: grid;
  gap: 8px;
  border-top: 1px solid var(--border);
  padding-top: 10px;
  font-size: 13px;
}
.draft-form label span {
  display: block;
  color: var(--muted);
  font-size: 12px;
}
.draft-form input {
  width: 100%;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  padding: 7px;
  font: inherit;
}
</style>
