<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import {
  cancelDownloadJob,
  deleteDownloadFile,
  fetchDownloadFiles,
  fetchDownloadJob,
  fetchDownloadJobs,
  fetchDownloadMeta,
  startDownload,
  startProbe,
  type DownloadFile,
  type DownloadJob,
  type DownloadMeta,
  type SelectedItem,
} from '@/api/download'

const TERMINAL = ['done', 'failed', 'cancelled']

const loading = ref(true)
const errorMsg = ref('')
const notice = ref('')
const meta = ref<DownloadMeta | null>(null)

const text = ref('')
const browser = ref('')
const cookies = ref('')
const extra = ref('')
const probeTimeout = ref(180)
const showAdvanced = ref(false)

const probeJobId = ref('')
const probing = ref(false)
const probeDone = ref(0)
const probeTotal = ref(0)
const selected = ref<SelectedItem[]>([])
const probeFailed = ref<{ url: string; error: string }[]>([])
const checked = ref<Record<string, boolean>>({})

const jobs = ref<DownloadJob[]>([])
const jobDetails = ref<Record<string, DownloadJob>>({})
const openLogs = ref<Record<string, boolean>>({})
const files = ref<DownloadFile[]>([])
const filesDir = ref('')
const submitting = ref(false)

let timer: ReturnType<typeof setInterval> | null = null
let refreshing = false

const checkedCount = computed(() => selected.value.filter((s) => checked.value[s.url]).length)
const allChecked = computed(() => selected.value.length > 0 && checkedCount.value === selected.value.length)

function errText(e: unknown): string {
  const err = e as { response?: { data?: { detail?: unknown } }; message?: string }
  const detail = err?.response?.data?.detail
  if (typeof detail === 'string' && detail) return detail
  if (Array.isArray(detail) && detail.length) {
    const first = detail[0] as { msg?: string }
    return first?.msg || '请求失败'
  }
  return err?.message || '请求失败'
}

function fmtSize(n?: number | null): string {
  const v = Number(n || 0)
  if (v <= 0) return '-'
  if (v < 1024) return `${v} B`
  if (v < 1024 * 1024) return `${(v / 1024).toFixed(1)} KB`
  if (v < 1024 * 1024 * 1024) return `${(v / 1024 / 1024).toFixed(1)} MB`
  return `${(v / 1024 / 1024 / 1024).toFixed(2)} GB`
}

function durationText(sec?: number | null): string {
  const total = Math.round(Number(sec || 0))
  if (!total) return ''
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  const mm = String(m).padStart(2, '0')
  const ss = String(s).padStart(2, '0')
  return h ? `${h}:${mm}:${ss}` : `${m}:${ss}`
}

function scoreText(score?: number[] | null): string {
  const s = Array.isArray(score) ? score : []
  const [h, w, fps, tbr, size] = s
  const parts: string[] = []
  if (w && h) parts.push(`${w}x${h}`)
  if (fps) parts.push(`${Math.round(fps)}fps`)
  if (tbr) parts.push(`${Math.round(tbr)}kbps`)
  if (size) parts.push(fmtSize(size))
  return parts.length ? parts.join(' · ') : '未知清晰度'
}

function timeText(ts?: number | null): string {
  if (!ts) return ''
  try {
    return new Date(ts * 1000).toLocaleString('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    })
  } catch {
    return ''
  }
}

function isActive(job: DownloadJob): boolean {
  return !TERMINAL.includes(job.status)
}

function jobStatusText(job: DownloadJob): string {
  if (job.kind === 'probe') {
    if (job.status === 'queued') return '排队中'
    if (job.status === 'running') return '探测中'
    if (job.status === 'done') return '已完成'
    if (job.status === 'failed') return '失败'
    if (job.status === 'cancelled') return '已取消'
    return job.status
  }
  switch (job.status) {
    case 'queued':
      return '排队中'
    case 'running':
      return '下载中'
    case 'done':
      return '已完成'
    case 'cancelled':
      return '已取消'
    case 'failed':
      return '失败'
    default:
      return job.status
  }
}

function itemStatusText(status: string): string {
  switch (status) {
    case 'queued':
      return '排队'
    case 'downloading':
      return '下载中'
    case 'ingesting':
      return '入库中'
    case 'ok':
      return '已入库'
    case 'dup':
      return '重复跳过'
    case 'invalid':
      return '文件无效'
    case 'error':
      return '失败'
    case 'cancelled':
      return '已取消'
    case 'skipped':
      return '跳过'
    default:
      return status
  }
}

function progressWidth(job: DownloadJob): string {
  let pct = 0
  if (job.kind === 'probe') {
    const total = job.progress_total || (job.urls?.length || 0)
    pct = total ? ((job.progress_done || 0) / total) * 100 : 0
  } else {
    pct = Number(job.overall_progress || 0)
  }
  if (!Number.isFinite(pct)) pct = 0
  return `${Math.max(0, Math.min(100, pct))}%`
}

function jobSummary(job: DownloadJob): string {
  if (job.kind === 'probe') {
    const total = job.progress_total || (job.urls?.length || 0)
    const sel = job.selected?.length || 0
    const failed = job.failed?.length || 0
    const base = `${job.progress_done || 0}/${total} 条`
    if (job.status === 'done') return `${base} · 选中 ${sel}${failed ? ` · 失败 ${failed}` : ''}`
    return base
  }
  const items = job.items || []
  const total = job.progress_total ?? items.length
  const ok = job.ok_count || 0
  const dup = job.dup_count || 0
  const fail = job.fail_count || 0
  if (job.status === 'queued' || job.status === 'running') {
    if (job.status === 'queued') return `${total} 个任务排队中`
    return `已完成 ${job.progress_done || 0}/${total}`
  }
  const parts = [`共 ${total} 个`]
  if (ok) parts.push(`入库 ${ok}`)
  if (dup) parts.push(`重复 ${dup}`)
  if (fail) parts.push(`失败 ${fail}`)
  return parts.join(' · ')
}

async function fetchJobLog(jobId: string) {
  try {
    const { job } = await fetchDownloadJob(jobId)
    jobDetails.value = { ...jobDetails.value, [jobId]: job }
  } catch {
    /* 日志拉取失败不影响主流程 */
  }
}

async function pollProbe() {
  if (!probeJobId.value) return
  try {
    const { job } = await fetchDownloadJob(probeJobId.value)
    probeDone.value = job.progress_done || 0
    probeTotal.value = job.progress_total || (job.urls?.length || 0)
    if (job.status === 'done') {
      selected.value = job.selected || []
      const map: Record<string, boolean> = {}
      for (const s of selected.value) map[s.url] = true
      checked.value = map
      probeFailed.value = job.failed || []
      probing.value = false
      probeJobId.value = ''
      if (!selected.value.length && !probeFailed.value.length) notice.value = '没有探测到可下载的视频'
    } else if (job.status === 'failed' || job.status === 'cancelled') {
      probing.value = false
      probeJobId.value = ''
      if (job.error) errorMsg.value = job.error
    }
  } catch (e) {
    probing.value = false
    probeJobId.value = ''
    errorMsg.value = errText(e)
  }
}

async function refresh() {
  if (refreshing) return
  refreshing = true
  try {
    const hadActive = jobs.value.some(isActive)
    const res = await fetchDownloadJobs(20)
    jobs.value = res.jobs || []
    if (hadActive && !jobs.value.some(isActive)) {
      await refreshFiles()
    }
    await pollProbe()
    for (const id of Object.keys(openLogs.value)) {
      if (openLogs.value[id]) await fetchJobLog(id)
    }
  } catch (e) {
    errorMsg.value = errText(e)
  } finally {
    refreshing = false
  }
}

async function refreshFiles() {
  try {
    const res = await fetchDownloadFiles()
    files.value = res.files || []
    filesDir.value = res.dir || ''
  } catch {
    /* 忽略 */
  }
}

async function loadMeta() {
  try {
    meta.value = await fetchDownloadMeta()
  } catch (e) {
    errorMsg.value = errText(e)
  }
}

async function loadAll() {
  await loadMeta()
  await refresh()
  await refreshFiles()
}

async function onProbe() {
  errorMsg.value = ''
  notice.value = ''
  if (!text.value.trim()) {
    notice.value = '请先粘贴至少一个 http(s) 链接'
    return
  }
  probing.value = true
  probeDone.value = 0
  probeTotal.value = 0
  selected.value = []
  checked.value = {}
  probeFailed.value = []
  probeJobId.value = ''
  try {
    const res = await startProbe({
      text: text.value,
      browser: browser.value,
      cookies: cookies.value,
      extra: extra.value,
      probe_timeout: probeTimeout.value || 180,
    })
    probeJobId.value = res.job_id
    probeTotal.value = res.total
    await refresh()
  } catch (e) {
    probing.value = false
    errorMsg.value = errText(e)
  }
}

async function onDirectDownload() {
  errorMsg.value = ''
  notice.value = ''
  if (!text.value.trim()) {
    notice.value = '请先粘贴至少一个 http(s) 链接'
    return
  }
  submitting.value = true
  try {
    const res = await startDownload({
      text: text.value,
      browser: browser.value,
      cookies: cookies.value,
      extra: extra.value,
    })
    notice.value = `已提交 ${res.total} 个下载任务，完成后自动入库`
    await refresh()
  } catch (e) {
    errorMsg.value = errText(e)
  } finally {
    submitting.value = false
  }
}

async function onDownloadSelected() {
  errorMsg.value = ''
  notice.value = ''
  const items = selected.value
    .filter((s) => checked.value[s.url])
    .map((s) => ({ url: s.url, title: s.title || '', id: s.id || '' }))
  if (!items.length) {
    notice.value = '请先勾选要下载的视频'
    return
  }
  submitting.value = true
  try {
    const res = await startDownload({
      items,
      browser: browser.value,
      cookies: cookies.value,
      extra: extra.value,
    })
    notice.value = `已提交 ${res.total} 个下载任务，完成后自动入库`
    selected.value = []
    checked.value = {}
    probeFailed.value = []
    await refresh()
  } catch (e) {
    errorMsg.value = errText(e)
  } finally {
    submitting.value = false
  }
}

function loadProbeResult(job: DownloadJob) {
  selected.value = job.selected || []
  const map: Record<string, boolean> = {}
  for (const s of selected.value) map[s.url] = true
  checked.value = map
  probeFailed.value = job.failed || []
  notice.value = `已载入 ${selected.value.length} 条探测结果`
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function toggleAll() {
  const next: Record<string, boolean> = {}
  const target = !allChecked.value
  for (const s of selected.value) next[s.url] = target
  checked.value = next
}

async function onCancel(job: DownloadJob) {
  try {
    await cancelDownloadJob(job.id)
    notice.value = '已请求取消下载任务'
    await refresh()
  } catch (e) {
    errorMsg.value = errText(e)
  }
}

async function toggleLog(job: DownloadJob) {
  if (openLogs.value[job.id]) {
    const next = { ...openLogs.value }
    delete next[job.id]
    openLogs.value = next
    return
  }
  openLogs.value = { ...openLogs.value, [job.id]: true }
  await fetchJobLog(job.id)
}

async function onDeleteFile(f: DownloadFile) {
  try {
    await deleteDownloadFile(f.path)
    notice.value = `已删除 ${f.name}`
    await refreshFiles()
  } catch (e) {
    errorMsg.value = errText(e)
  }
}

function tick() {
  if (probing.value || jobs.value.some(isActive)) {
    void refresh()
  }
}

onMounted(async () => {
  await loadAll()
  loading.value = false
  timer = setInterval(tick, 1500)
})

onUnmounted(() => {
  if (timer) clearInterval(timer)
})
</script>

<template>
  <div class="dl-page">
    <header class="dl-head">
      <div class="dl-title">
        <div class="dl-icon">
          <svg width="26" height="26" viewBox="0 0 24 24" fill="none">
            <path d="M12 3v12m0 0l-4.5-4.5M12 15l4.5-4.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
            <path d="M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
          </svg>
        </div>
        <div>
          <h1>远程下载</h1>
          <p>粘贴视频链接，自动挑选最高清版本，下载完成后直接入库到当前媒体库</p>
        </div>
      </div>
      <div v-if="meta" class="dl-status">
        <span class="chip" :class="meta.tools.ytdlp.available ? 'ok' : 'bad'">
          yt-dlp {{ meta.tools.ytdlp.available ? '可用' : '未安装' }}
        </span>
        <span class="chip" :class="meta.tools.ffmpeg.available ? 'ok' : 'bad'">
          ffmpeg {{ meta.tools.ffmpeg.available ? '可用' : '未找到' }}
        </span>
        <span class="chip" :class="meta.library.configured ? 'ok' : 'warn'">
          当前库：{{ meta.library.name || '未打开' }}
        </span>
      </div>
    </header>

    <div v-if="errorMsg" class="banner err">{{ errorMsg }}</div>
    <div v-if="notice" class="banner info">{{ notice }}</div>
    <div v-if="meta && !meta.tools.ytdlp.available" class="banner warn">
      服务器尚未安装 yt-dlp：请在服务所用 Python 环境执行 <code>python -m pip install yt-dlp</code>。
      ffmpeg 用于合并音视频，未找到时部分 m3u8 链接可能无法合并。
    </div>
    <div v-if="meta && !meta.library.configured" class="banner warn">
      当前媒体库未绑定媒体目录：下载后会记入数据库，但文件不会移入分桶目录。
    </div>

    <!-- 链接输入 -->
    <section class="panel">
      <div class="panel-head">
        <h2>链接</h2>
        <button class="link-btn" type="button" @click="showAdvanced = !showAdvanced">
          {{ showAdvanced ? '收起高级选项' : '高级选项' }}
        </button>
      </div>
      <textarea
        v-model="text"
        class="textarea"
        rows="5"
        spellcheck="false"
        placeholder="每行一个链接，也可以直接粘贴整段分享文本（会自动提取其中的 http(s) 链接）"
      ></textarea>
      <div v-if="showAdvanced" class="adv-grid">
        <label class="field">
          <span>浏览器 Cookie</span>
          <select v-model="browser" class="input">
            <option value="">不使用</option>
            <option value="chrome">Chrome</option>
            <option value="edge">Edge</option>
            <option value="firefox">Firefox</option>
            <option value="chromium">Chromium</option>
            <option value="safari">Safari</option>
          </select>
        </label>
        <label class="field">
          <span>Cookie 文件路径</span>
          <input v-model="cookies" class="input" placeholder="可选，如 C:\cookies.txt" />
        </label>
        <label class="field">
          <span>单条探测超时（秒）</span>
          <input v-model.number="probeTimeout" type="number" min="5" max="600" class="input" />
        </label>
        <label class="field field-wide">
          <span>额外 yt-dlp 参数</span>
          <input v-model="extra" class="input" placeholder="可选，如 --proxy http://127.0.0.1:7890" />
        </label>
      </div>
      <div class="actions">
        <button class="btn primary" type="button" :disabled="probing || !text.trim()" @click="onProbe">
          <span v-if="probing">探测中…</span>
          <span v-else>🔍 探测链接</span>
        </button>
        <button class="btn" type="button" :disabled="submitting || !text.trim()" @click="onDirectDownload">
          ⬇ 直接下载
        </button>
        <button class="btn ghost" type="button" :disabled="!text.trim()" @click="text = ''">清空</button>
      </div>
      <p class="tip">
        探测会按「分辨率 &gt; 帧率 &gt; 码率 &gt; 体积」为每条链接挑出最高清版本，并自动把同一视频的多个链接归组去重。
      </p>
    </section>

    <!-- 探测结果 -->
    <section v-if="probing || selected.length || probeFailed.length" class="panel">
      <div class="panel-head">
        <h2>
          探测结果
          <span v-if="probing" class="muted">（{{ probeDone }}/{{ probeTotal || '…' }}）</span>
        </h2>
        <span v-if="selected.length" class="muted">已选 {{ checkedCount }} / {{ selected.length }}</span>
      </div>
      <div v-if="probing" class="progress">
        <div class="progress-bar indeterminate"></div>
      </div>
      <template v-if="selected.length">
        <div class="sel-head">
          <label class="ck">
            <input type="checkbox" :checked="allChecked" @change="toggleAll" />
            全选
          </label>
          <button
            class="btn primary"
            type="button"
            :disabled="submitting || checkedCount === 0"
            @click="onDownloadSelected"
          >
            ⬇ 下载选中（{{ checkedCount }}）
          </button>
        </div>
        <ul class="sel-list">
          <li v-for="item in selected" :key="item.url" class="sel-item" :class="{ dim: !checked[item.url] }">
            <input v-model="checked[item.url]" type="checkbox" class="sel-ck" />
            <div class="thumb">
              <img
                v-if="item.thumbnail"
                :src="item.thumbnail"
                alt=""
                loading="lazy"
                referrerpolicy="no-referrer"
                @error="(e) => ((e.target as HTMLImageElement).style.display = 'none')"
              />
              <span class="thumb-fallback">▶</span>
            </div>
            <div class="sel-info">
              <div class="sel-title" :title="item.title">{{ item.title || item.url }}</div>
              <div class="sel-meta">
                <span v-if="item.extractor" class="tag">{{ item.extractor }}</span>
                <span>{{ scoreText(item.score) }}</span>
                <span v-if="item.duration">{{ durationText(item.duration) }}</span>
              </div>
              <div class="sel-url" :title="item.url">{{ item.url }}</div>
            </div>
          </li>
        </ul>
      </template>
      <ul v-if="probeFailed.length" class="fail-list">
        <li v-for="(f, i) in probeFailed" :key="i">
          <code>{{ f.url }}</code>
          <span>{{ f.error }}</span>
        </li>
      </ul>
    </section>

    <!-- 任务 -->
    <section class="panel">
      <div class="panel-head">
        <h2>任务</h2>
        <button class="link-btn" type="button" @click="loadAll">刷新</button>
      </div>
      <p v-if="loading" class="empty">加载中…</p>
      <p v-else-if="!jobs.length" class="empty">暂无任务</p>
      <div v-for="job in jobs" :key="job.id" class="job">
        <div class="job-head">
          <div class="job-title">
            <span class="kind" :class="job.kind">{{ job.kind === 'probe' ? '探测' : '下载' }}</span>
            <span class="job-sum">{{ jobSummary(job) }}</span>
          </div>
          <div class="job-right">
            <span class="status" :class="job.status">{{ jobStatusText(job) }}</span>
            <span class="job-time">{{ timeText(job.created) }}</span>
            <button
              v-if="job.kind === 'download' && (job.status === 'running' || job.status === 'queued')"
              class="btn tiny danger"
              type="button"
              @click="onCancel(job)"
            >
              取消
            </button>
            <button
              v-if="job.kind === 'probe' && job.status === 'done' && (job.selected?.length || 0) > 0"
              class="btn tiny"
              type="button"
              @click="loadProbeResult(job)"
            >
              载入结果
            </button>
            <button class="btn tiny ghost" type="button" @click="toggleLog(job)">
              {{ openLogs[job.id] ? '收起日志' : '日志' }}
            </button>
          </div>
        </div>
        <div class="progress small">
          <div class="progress-bar" :class="{ fail: job.status === 'failed' }" :style="{ width: progressWidth(job) }"></div>
        </div>
        <div v-if="job.error" class="job-error">{{ job.error }}</div>
        <ul v-if="job.items && job.items.length" class="item-list">
          <li v-for="(it, idx) in job.items" :key="idx" class="item">
            <span class="item-status" :class="it.status">{{ itemStatusText(it.status) }}</span>
            <div class="item-main">
              <div class="item-title" :title="it.url">{{ it.title || it.url }}</div>
              <div class="item-sub">
                <template v-if="it.status === 'downloading'">
                  <span>{{ Math.round(it.progress || 0) }}%<template v-if="it.speed"> · {{ it.speed }}</template><template v-if="it.eta"> · ETA {{ it.eta }}</template></span>
                </template>
                <span v-else-if="it.status === 'ingesting'">下载完成，正在入库…</span>
                <span v-else-if="it.status === 'ok'">已入库，可在视频库中播放</span>
                <span v-else-if="it.status === 'dup'">库中已存在，已跳过</span>
                <span v-else-if="it.status === 'queued'">等待中</span>
                <span v-if="it.error" class="err-text">{{ it.error }}</span>
              </div>
            </div>
            <RouterLink v-if="it.status === 'ok' && it.vid" :to="`/video/${it.vid}`" class="btn tiny primary">
              去播放
            </RouterLink>
          </li>
        </ul>
        <div v-if="job.kind === 'probe' && job.failed && job.failed.length" class="fail-inline">
          {{ job.failed.length }} 条探测失败
        </div>
        <pre v-if="openLogs[job.id]" class="log">{{ (jobDetails[job.id]?.log || []).join('\n') || '（暂无日志）' }}</pre>
      </div>
    </section>

    <!-- 残留文件 -->
    <section v-if="files.length || filesDir" class="panel">
      <div class="panel-head">
        <h2>
          下载目录残留
          <span class="muted">{{ files.length }} 个文件</span>
        </h2>
        <button class="link-btn" type="button" @click="refreshFiles">刷新</button>
      </div>
      <p class="tip">成功入库的文件会自动移出下载目录；这里只保留下载失败或入库失败的文件。</p>
      <p v-if="!files.length" class="empty">暂无残留文件</p>
      <ul v-else class="file-list">
        <li v-for="f in files" :key="f.path" class="file-row">
          <div class="file-main">
            <div class="file-name">{{ f.name }}</div>
            <div class="file-meta">{{ fmtSize(f.size) }} · {{ timeText(f.mtime) }}</div>
          </div>
          <button class="btn tiny danger" type="button" @click="onDeleteFile(f)">删除</button>
        </li>
      </ul>
      <p v-if="filesDir" class="dir-path">目录：{{ filesDir }}</p>
    </section>
  </div>
</template>

<style scoped>
.dl-page {
  max-width: 1000px;
  margin: 0 auto;
  padding: 28px 20px 70px;
  position: relative;
  z-index: 1;
}

.dl-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 18px;
}

.dl-title {
  display: flex;
  gap: 14px;
  align-items: center;
}

.dl-icon {
  width: 52px;
  height: 52px;
  border-radius: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #c084fc;
  background: rgba(168, 85, 247, 0.16);
  border: 1px solid rgba(168, 85, 247, 0.3);
  box-shadow: 0 0 34px rgba(168, 85, 247, 0.2);
  flex-shrink: 0;
}

.dl-title h1 {
  font-family: var(--mv-font, inherit);
  font-size: 24px;
  font-weight: 700;
  line-height: 1.2;
}

.dl-title p {
  margin-top: 5px;
  font-size: 13px;
  color: var(--text-dim);
}

.dl-status {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.chip {
  font-size: 12px;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: rgba(255, 255, 255, 0.03);
  color: var(--text-dim);
  white-space: nowrap;
}

.chip.ok {
  color: #6ee7b7;
  border-color: rgba(0, 184, 148, 0.35);
  background: rgba(0, 184, 148, 0.08);
}

.chip.warn {
  color: #f0c878;
  border-color: rgba(233, 160, 64, 0.35);
  background: rgba(233, 160, 64, 0.08);
}

.chip.bad {
  color: #fca5a5;
  border-color: rgba(233, 69, 96, 0.4);
  background: rgba(233, 69, 96, 0.08);
}

.banner {
  padding: 10px 14px;
  border-radius: 12px;
  font-size: 13px;
  margin-bottom: 14px;
  border: 1px solid var(--border);
  line-height: 1.6;
}

.banner.err {
  color: #fecaca;
  border-color: rgba(233, 69, 96, 0.45);
  background: rgba(233, 69, 96, 0.1);
}

.banner.info {
  color: #bfdbfe;
  border-color: rgba(96, 165, 250, 0.4);
  background: rgba(96, 165, 250, 0.1);
}

.banner.warn {
  color: #fde68a;
  border-color: rgba(233, 160, 64, 0.4);
  background: rgba(233, 160, 64, 0.08);
}

.banner code {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
  padding: 1px 5px;
  border-radius: 4px;
  background: rgba(0, 0, 0, 0.25);
}

.panel {
  background: rgba(17, 24, 39, 0.72);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 18px;
  margin-bottom: 16px;
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  box-shadow: 0 4px 24px rgba(0, 0, 0, 0.2);
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.panel-head h2 {
  font-family: var(--mv-font, inherit);
  font-size: 16px;
  font-weight: 700;
  display: flex;
  align-items: center;
  gap: 6px;
}

.muted {
  font-size: 12px;
  font-weight: 400;
  color: var(--text-muted);
}

.link-btn {
  border: none;
  background: none;
  color: #93c5fd;
  font-size: 12px;
  cursor: pointer;
  padding: 2px 4px;
}

.link-btn:hover {
  color: #bfdbfe;
  text-decoration: underline;
}

.textarea,
.input {
  width: 100%;
  background: rgba(6, 11, 20, 0.65);
  border: 1px solid var(--border);
  border-radius: 10px;
  color: var(--text);
  font-size: 13px;
  padding: 10px 12px;
  outline: none;
  transition: border-color 0.2s, box-shadow 0.2s;
  font-family: inherit;
}

.textarea {
  resize: vertical;
  min-height: 108px;
  line-height: 1.6;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
}

.textarea:focus,
.input:focus {
  border-color: rgba(168, 85, 247, 0.6);
  box-shadow: 0 0 0 3px rgba(168, 85, 247, 0.12);
}

.textarea::placeholder,
.input::placeholder {
  color: var(--text-muted);
}

.adv-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-top: 12px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 12px;
  color: var(--text-dim);
}

.field-wide {
  grid-column: 1 / -1;
}

.actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 14px;
}

.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 8px 16px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: rgba(255, 255, 255, 0.04);
  color: var(--text);
  font-size: 13px;
  cursor: pointer;
  text-decoration: none;
  transition: all 0.2s;
  white-space: nowrap;
}

.btn:hover:not(:disabled) {
  border-color: var(--border-hover);
  background: rgba(255, 255, 255, 0.08);
}

.btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.btn.primary {
  background: linear-gradient(135deg, rgba(168, 85, 247, 0.85), rgba(96, 165, 250, 0.85));
  border-color: transparent;
  color: #fff;
  font-weight: 600;
  box-shadow: 0 6px 20px rgba(120, 70, 220, 0.25);
}

.btn.primary:hover:not(:disabled) {
  filter: brightness(1.08);
}

.btn.ghost {
  background: transparent;
}

.btn.danger {
  color: #fca5a5;
  border-color: rgba(233, 69, 96, 0.35);
  background: rgba(233, 69, 96, 0.08);
}

.btn.tiny {
  padding: 3px 9px;
  font-size: 12px;
  border-radius: 8px;
}

.tip {
  margin-top: 10px;
  font-size: 12px;
  color: var(--text-muted);
  line-height: 1.6;
}

.empty {
  font-size: 13px;
  color: var(--text-muted);
  padding: 6px 0;
}

/* 进度条 */
.progress {
  height: 7px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.06);
  overflow: hidden;
  margin-bottom: 12px;
}

.progress.small {
  height: 4px;
  margin-bottom: 8px;
}

.progress-bar {
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #a855f7, #60a5fa);
  transition: width 0.4s ease;
  min-width: 0;
}

.progress-bar.fail {
  background: linear-gradient(90deg, #e94560, #f59e0b);
}

.progress-bar.indeterminate {
  width: 35%;
  animation: indet 1.2s ease-in-out infinite;
}

@keyframes indet {
  0% {
    margin-left: -35%;
  }
  100% {
    margin-left: 100%;
  }
}

/* 探测结果 */
.sel-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}

.ck {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--text-dim);
  cursor: pointer;
}

.sel-list {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0;
  padding: 0;
}

.sel-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px;
  border-radius: 12px;
  border: 1px solid var(--border);
  background: rgba(255, 255, 255, 0.025);
  transition: border-color 0.2s, opacity 0.2s;
}

.sel-item.dim {
  opacity: 0.55;
}

.sel-item:hover {
  border-color: var(--border-hover);
}

.sel-ck {
  margin-top: 24px;
  accent-color: #a855f7;
  flex-shrink: 0;
}

.thumb {
  width: 128px;
  height: 72px;
  border-radius: 8px;
  overflow: hidden;
  background: rgba(0, 0, 0, 0.35);
  display: flex;
  align-items: center;
  justify-content: center;
  position: relative;
  flex-shrink: 0;
}

.thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  position: relative;
  z-index: 1;
}

.thumb-fallback {
  position: absolute;
  color: var(--text-muted);
  font-size: 20px;
}

.sel-info {
  min-width: 0;
  flex: 1;
}

.sel-title {
  font-size: 13px;
  font-weight: 600;
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}

.sel-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-top: 5px;
  font-size: 12px;
  color: var(--text-dim);
}

.tag {
  font-size: 11px;
  padding: 1px 7px;
  border-radius: 999px;
  background: rgba(168, 85, 247, 0.14);
  color: #d8b4fe;
  border: 1px solid rgba(168, 85, 247, 0.25);
}

.sel-url {
  margin-top: 4px;
  font-size: 11px;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
}

.fail-list {
  list-style: none;
  margin: 12px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.fail-list li {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 12px;
  color: #fca5a5;
  padding: 7px 10px;
  border-radius: 8px;
  background: rgba(233, 69, 96, 0.07);
  border: 1px solid rgba(233, 69, 96, 0.2);
}

.fail-list code {
  color: var(--text-dim);
  word-break: break-all;
}

/* 任务 */
.job {
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 12px;
  margin-bottom: 10px;
  background: rgba(255, 255, 255, 0.02);
}

.job:last-child {
  margin-bottom: 0;
}

.job-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.job-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  min-width: 0;
}

.job-sum {
  color: var(--text-dim);
}

.kind {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  font-weight: 600;
  white-space: nowrap;
}

.kind.probe {
  background: rgba(96, 165, 250, 0.14);
  color: #93c5fd;
  border: 1px solid rgba(96, 165, 250, 0.28);
}

.kind.download {
  background: rgba(0, 184, 148, 0.12);
  color: #6ee7b7;
  border: 1px solid rgba(0, 184, 148, 0.28);
}

.job-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.job-time {
  font-size: 11px;
  color: var(--text-muted);
  white-space: nowrap;
}

.status {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  white-space: nowrap;
  background: rgba(255, 255, 255, 0.06);
  color: var(--text-dim);
}

.status.running,
.status.queued {
  color: #93c5fd;
  background: rgba(96, 165, 250, 0.12);
}

.status.done {
  color: #6ee7b7;
  background: rgba(0, 184, 148, 0.12);
}

.status.failed {
  color: #fca5a5;
  background: rgba(233, 69, 96, 0.12);
}

.status.cancelled {
  color: #fde68a;
  background: rgba(233, 160, 64, 0.12);
}

.job-error {
  font-size: 12px;
  color: #fca5a5;
  margin-top: 4px;
  word-break: break-word;
}

.item-list {
  list-style: none;
  margin: 4px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border-radius: 8px;
  background: rgba(0, 0, 0, 0.18);
}

.item-status {
  font-size: 11px;
  padding: 2px 7px;
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.06);
  color: var(--text-dim);
  white-space: nowrap;
  flex-shrink: 0;
}

.item-status.downloading,
.item-status.ingesting,
.item-status.queued {
  color: #93c5fd;
  background: rgba(96, 165, 250, 0.12);
}

.item-status.ok {
  color: #6ee7b7;
  background: rgba(0, 184, 148, 0.12);
}

.item-status.dup {
  color: #fde68a;
  background: rgba(233, 160, 64, 0.12);
}

.item-status.error,
.item-status.invalid {
  color: #fca5a5;
  background: rgba(233, 69, 96, 0.12);
}

.item-main {
  min-width: 0;
  flex: 1;
}

.item-title {
  font-size: 12px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.item-sub {
  font-size: 11px;
  color: var(--text-muted);
  margin-top: 2px;
  word-break: break-word;
}

.err-text {
  color: #fca5a5;
}

.fail-inline {
  font-size: 12px;
  color: #fca5a5;
  margin-top: 6px;
}

.log {
  margin: 8px 0 0;
  padding: 10px;
  max-height: 240px;
  overflow: auto;
  border-radius: 8px;
  background: rgba(2, 6, 14, 0.75);
  border: 1px solid var(--border);
  font-size: 11px;
  line-height: 1.5;
  color: #94a3b8;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
}

/* 残留文件 */
.file-list {
  list-style: none;
  margin: 10px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.file-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: rgba(255, 255, 255, 0.02);
}

.file-main {
  min-width: 0;
}

.file-name {
  font-size: 12px;
  word-break: break-all;
}

.file-meta {
  font-size: 11px;
  color: var(--text-muted);
  margin-top: 2px;
}

.dir-path {
  margin-top: 10px;
  font-size: 11px;
  color: var(--text-muted);
  word-break: break-all;
}

@media (max-width: 720px) {
  .adv-grid {
    grid-template-columns: 1fr;
  }
  .dl-page {
    padding: 18px 12px 60px;
  }
  .sel-item {
    flex-wrap: wrap;
  }
  .thumb {
    width: 100%;
    height: 150px;
  }
}
</style>
