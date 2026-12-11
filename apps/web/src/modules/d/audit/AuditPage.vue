<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { errorMessage } from '../../../shared/api/client';
import RequestState from '../../../shared/components/RequestState.vue';
import { listAuditEvents, type AuditEvent } from './api';

const filters = reactive({
  sourceSystem: '',
  action: '',
  actorId: '',
  targetType: '',
  targetId: '',
  result: '',
  fromLocal: '',
  toLocal: '',
});

const items = ref<AuditEvent[]>([]);
const total = ref(0);
const offset = ref(0);
const limit = 20;
const loading = ref(false);
const error = ref('');
const selected = ref<AuditEvent | null>(null);

const hasPrev = computed(() => offset.value > 0);
const hasNext = computed(() => offset.value + items.value.length < total.value);

function toUtcIso(localValue: string): string | undefined {
  if (!localValue) return undefined;
  const parsed = new Date(localValue);
  if (Number.isNaN(parsed.getTime())) return undefined;
  return parsed.toISOString();
}

function formatTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString('zh-CN', { hour12: false });
}

function formatDetail(detail: Record<string, unknown>): string {
  return JSON.stringify(detail ?? {}, null, 2);
}

async function load(resetOffset = false) {
  if (resetOffset) offset.value = 0;
  loading.value = true;
  error.value = '';
  try {
    const page = await listAuditEvents({
      sourceSystem: filters.sourceSystem,
      action: filters.action,
      actorId: filters.actorId,
      targetType: filters.targetType,
      targetId: filters.targetId,
      result: filters.result,
      from: toUtcIso(filters.fromLocal),
      to: toUtcIso(filters.toLocal),
      offset: offset.value,
      limit,
    });
    items.value = page.items;
    total.value = page.total;
  } catch (cause) {
    error.value = errorMessage(cause);
  } finally {
    loading.value = false;
  }
}

function resetFilters() {
  filters.sourceSystem = '';
  filters.action = '';
  filters.actorId = '';
  filters.targetType = '';
  filters.targetId = '';
  filters.result = '';
  filters.fromLocal = '';
  filters.toLocal = '';
  load(true);
}

function prevPage() {
  if (!hasPrev.value) return;
  offset.value = Math.max(0, offset.value - limit);
  load();
}

function nextPage() {
  if (!hasNext.value) return;
  offset.value += limit;
  load();
}

onMounted(() => load(true));
</script>

<template>
  <div class="audit-page">
    <header class="feature-header">
      <p class="ui-eyebrow">OPERATION AUDIT</p>
      <h1>操作审计日志</h1>
      <p>只追加记录各模块关键操作，单次查询时间范围不超过 90 天。</p>
    </header>

    <form class="audit-filters ui-panel" @submit.prevent="load(true)">
      <div class="filter-grid">
        <label class="field">
          <span>来源系统</span>
          <select v-model="filters.sourceSystem">
            <option value="">全部</option>
            <option value="D">D</option>
            <option value="M1">M1</option>
            <option value="M2">M2</option>
            <option value="M3">M3</option>
          </select>
        </label>
        <label class="field">
          <span>动作</span>
          <input v-model="filters.action" placeholder="如 m2.approval.approve" />
        </label>
        <label class="field">
          <span>操作者 ID</span>
          <input v-model="filters.actorId" placeholder="用户或系统 ID" />
        </label>
        <label class="field">
          <span>对象类型</span>
          <input v-model="filters.targetType" placeholder="如 reservation / application" />
        </label>
        <label class="field">
          <span>对象 ID</span>
          <input v-model="filters.targetId" placeholder="对象 ID" />
        </label>
        <label class="field">
          <span>结果</span>
          <select v-model="filters.result">
            <option value="">全部</option>
            <option value="SUCCESS">SUCCESS</option>
            <option value="FAILURE">FAILURE</option>
          </select>
        </label>
        <label class="field">
          <span>开始时间</span>
          <input v-model="filters.fromLocal" type="datetime-local" />
        </label>
        <label class="field">
          <span>结束时间</span>
          <input v-model="filters.toLocal" type="datetime-local" />
        </label>
      </div>
      <div class="filter-actions">
        <button type="submit" class="ui-button ui-button--primary">查询</button>
        <button type="button" class="ui-button" @click="resetFilters">重置</button>
        <span class="total-note">共 {{ total }} 条</span>
      </div>
    </form>

    <RequestState :loading="loading" :error="error" :empty="!items.length" empty-text="暂无符合条件的审计记录" @retry="load" />

    <div v-if="!loading && !error && items.length" class="table-wrap ui-panel">
      <table class="audit-table">
        <thead>
          <tr>
            <th>时间</th>
            <th>来源</th>
            <th>操作者</th>
            <th>动作</th>
            <th>对象</th>
            <th>结果</th>
            <th>详情</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="event in items" :key="event.eventId">
            <td>{{ formatTime(event.occurredAt) }}</td>
            <td><span class="ui-badge">{{ event.sourceSystem }}</span></td>
            <td>{{ event.actor.displayName || event.actor.id }} ({{ event.actor.type }})</td>
            <td><code>{{ event.action }}</code></td>
            <td>{{ event.target.type }}: {{ event.target.code || event.target.id }}</td>
            <td>
              <span class="ui-badge" :class="{ 'badge-fail': event.result === 'FAILURE' }">{{ event.result }}</span>
            </td>
            <td>
              <button type="button" class="ui-button" @click="selected = event">查看详情</button>
            </td>
          </tr>
        </tbody>
      </table>

      <div class="pager">
        <button type="button" class="ui-button" :disabled="!hasPrev" @click="prevPage">上一页</button>
        <span>第 {{ Math.floor(offset / limit) + 1 }} 页（共 {{ Math.max(1, Math.ceil(total / limit)) }} 页）</span>
        <button type="button" class="ui-button" :disabled="!hasNext" @click="nextPage">下一页</button>
      </div>
    </div>

    <div v-if="selected" class="drawer-backdrop" @click.self="selected = null">
      <aside class="drawer ui-panel" role="dialog" aria-label="审计详情">
        <header class="drawer-header">
          <h2>审计事件详情</h2>
          <button type="button" class="ui-button" @click="selected = null">关闭</button>
        </header>
        <dl class="meta-list">
          <dt>事件 ID</dt><dd><code>{{ selected.eventId }}</code></dd>
          <dt>发生时间</dt><dd>{{ selected.occurredAt }}</dd>
          <dt>入库时间</dt><dd>{{ selected.receivedAt }}</dd>
          <dt>来源 / 动作</dt><dd>{{ selected.sourceSystem }} · <code>{{ selected.action }}</code></dd>
          <dt>操作者</dt><dd>{{ selected.actor.displayName || '-' }} ({{ selected.actor.type }} / {{ selected.actor.id }})</dd>
          <dt>对象</dt><dd>{{ selected.target.type }} / {{ selected.target.id }} {{ selected.target.code ? `(${selected.target.code})` : '' }}</dd>
          <dt>结果</dt><dd>{{ selected.result }}</dd>
          <dt v-if="selected.traceId">Trace ID</dt><dd v-if="selected.traceId"><code>{{ selected.traceId }}</code></dd>
        </dl>
        <h3>Detail JSON</h3>
        <pre class="detail-json">{{ formatDetail(selected.detail) }}</pre>
      </aside>
    </div>
  </div>
</template>

<style scoped src="../../../shared/styles/feature.css"></style>
<style scoped>
.audit-filters { padding: 16px; margin-bottom: 16px; }
.filter-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; }
.field { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.field input, .field select { padding: 6px 8px; border: 1px solid var(--border, #d0d7de); border-radius: 6px; }
.filter-actions { display: flex; align-items: center; gap: 10px; margin-top: 12px; }
.total-note { margin-left: auto; font-size: 13px; color: var(--muted, #57606a); }
.table-wrap { overflow-x: auto; padding: 12px; }
.audit-table { width: 100%; border-collapse: collapse; font-size: 14px; }
.audit-table th, .audit-table td { text-align: left; padding: 10px 8px; border-bottom: 1px solid var(--border, #e5e7eb); }
.badge-fail { background: #fee2e2; color: #991b1b; }
.pager { display: flex; align-items: center; justify-content: flex-end; gap: 12px; margin-top: 12px; }
.drawer-backdrop { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.35); display: flex; justify-content: flex-end; z-index: 50; }
.drawer { width: min(520px, 95vw); height: 100%; overflow-y: auto; padding: 20px; background: var(--surface, #fff); }
.drawer-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; }
.meta-list { display: grid; grid-template-columns: 96px 1fr; gap: 8px 12px; font-size: 13px; margin-bottom: 16px; }
.meta-list dt { color: var(--muted, #57606a); font-weight: 600; }
.meta-list dd { margin: 0; word-break: break-all; }
.detail-json { background: #0f172a; color: #e2e8f0; padding: 12px; border-radius: 6px; overflow-x: auto; font-size: 12px; line-height: 1.5; }
</style>
