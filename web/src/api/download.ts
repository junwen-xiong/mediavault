import api from './client'

export interface ToolInfo {
  available: boolean
  command?: string[]
  location?: string | null
}

export interface DownloadTools {
  ytdlp: ToolInfo
  ffmpeg: ToolInfo
}

export interface DownloadMeta {
  ok: boolean
  version: string
  user: string
  downloads_dir: string
  tools: DownloadTools
  library: { id: string; name: string; path: string; configured: boolean }
}

export interface SelectedItem {
  url: string
  score: number[]
  title: string
  duration: number | null
  thumbnail: string | null
  extractor: string
  id: string
}

export interface JobItem {
  url: string
  title?: string
  id?: string
  status: string
  progress?: number
  speed?: string | null
  eta?: string | null
  error?: string | null
  file?: string | null
  ingest_status?: string | null
  vid?: string | null
}

export interface DownloadJob {
  id: string
  kind: 'probe' | 'download'
  status: string
  created: number
  started?: number | null
  finished?: number | null
  error?: string | null
  urls?: string[]
  items?: JobItem[]
  selected?: SelectedItem[]
  failed?: { url: string; error: string }[]
  log?: string[]
  progress_done?: number
  progress_total?: number
  overall_progress?: number
  ok_count?: number
  dup_count?: number
  fail_count?: number
  downloads_dir?: string
}

export interface ProbePayload {
  text?: string
  urls?: string[]
  browser?: string
  cookies?: string
  extra?: string
  probe_jobs?: number
  probe_timeout?: number
}

export interface StartPayload {
  text?: string
  items?: { url: string; title?: string; id?: string }[]
  urls?: string[]
  browser?: string
  cookies?: string
  extra?: string
}

export interface DownloadFile {
  path: string
  name: string
  size: number
  mtime: number
  ext: string
}

export function fetchDownloadMeta() {
  return api.get<DownloadMeta>('/download/meta').then((r) => r.data)
}

export function startProbe(payload: ProbePayload) {
  return api
    .post<{ ok: boolean; job_id: string; total: number }>('/download/probe', payload)
    .then((r) => r.data)
}

export function startDownload(payload: StartPayload) {
  return api
    .post<{ ok: boolean; job_id: string; total: number }>('/download/start', payload)
    .then((r) => r.data)
}

export function fetchDownloadJobs(limit = 20) {
  return api
    .get<{ ok: boolean; jobs: DownloadJob[] }>('/download/jobs', { params: { limit } })
    .then((r) => r.data)
}

export function fetchDownloadJob(jobId: string) {
  return api
    .get<{ ok: boolean; job: DownloadJob }>(`/download/jobs/${jobId}`)
    .then((r) => r.data)
}

export function cancelDownloadJob(jobId: string) {
  return api
    .post<{ ok: boolean; job: DownloadJob }>(`/download/jobs/${jobId}/cancel`)
    .then((r) => r.data)
}

export function fetchDownloadFiles() {
  return api
    .get<{ ok: boolean; files: DownloadFile[]; total: number; total_size: number; dir: string }>(
      '/download/files',
    )
    .then((r) => r.data)
}

export function deleteDownloadFile(path: string) {
  return api
    .delete<{ ok: boolean }>('/download/files', { params: { path } })
    .then((r) => r.data)
}
