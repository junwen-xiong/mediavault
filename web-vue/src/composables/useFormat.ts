// ── 通用格式化（从各 View 抽取）──

/** 文件大小 → "1.5MB" */
export function formatFileSize(bytes: number | undefined | null): string {
  if (bytes === undefined || bytes === null || bytes === 0) return '?'
  return `${(bytes / 1024 / 1024).toFixed(1)}MB`
}

/** 时长(分钟) → "3:25" */
export function formatDuration(minutes: number | undefined | null): string {
  if (minutes === undefined || minutes === null) return '?'
  const m = Math.floor(minutes)
  const s = Math.floor((minutes - m) * 60)
  return `${m}:${String(s).padStart(2, '0')}`
}

/** 码率(bps) → "1500kbps" */
export function formatBitrate(bps: number | undefined | null): string {
  if (bps === undefined || bps === null || bps === 0) return '?'
  return `${(bps / 1000).toFixed(0)}kbps`
}

/** 分辨率 → "1920×1080" */
export function formatResolution(w: number | undefined | null, h: number | undefined | null): string {
  if (!w || !h) return '?'
  return `${w}×${h}`
}

/** 通用 meta 字段格式化 */
export function formatMeta(key: string, val: any): string {
  if (val === undefined || val === null || val === '') return ''
  switch (key) {
    case 'file_size': return formatFileSize(val)
    case 'duration_min': return formatDuration(val)
    case 'bitrate': return formatBitrate(val)
    default: return String(val)
  }
}
