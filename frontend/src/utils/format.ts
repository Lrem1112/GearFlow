/** Date/number formatting shared by the shell and screens. No Temporal, no libraries. */

const DATE_FORMATTER = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
})

const TIME_FORMATTER = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
})

export function formatDate(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value.length <= 10 ? `${value}T00:00:00+08:00` : value)
  if (Number.isNaN(date.getTime())) return value
  return DATE_FORMATTER.format(date).replaceAll('/', '-')
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return TIME_FORMATTER.format(date)
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  return `${formatDate(value)} ${formatTime(value)}`
}

export function formatDateRange(start: string | null, end: string | null): string {
  if (!start || !end) return '—'
  return `${start} → ${end}`
}

/**
 * Compact range for narrow table cells: the start date keeps YYYY-MM-DD and the
 * end date repeats the year only when the range crosses a year boundary.
 * "2026-11-16 → 11-22" stays one unbreakable token instead of wrapping mid-year.
 */
export function formatDateRangeCompact(start: string | null, end: string | null): string {
  if (!start || !end) return '—'
  if (!isIsoDate(start) || !isIsoDate(end)) return formatDateRange(start, end)
  const sameYear = start.slice(0, 4) === end.slice(0, 4)
  return sameYear ? `${start} → ${end.slice(5)}` : `${start} → ${end}`
}

/** Strict YYYY-MM-DD check: shape + real calendar day (no 2026-02-30). */
export function isIsoDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const [year, month, day] = value.split('-').map(Number)
  if (month < 1 || month > 12 || day < 1 || day > 31) return false
  const date = new Date(Date.UTC(year, month - 1, day))
  return (
    date.getUTCFullYear() === year &&
    date.getUTCMonth() === month - 1 &&
    date.getUTCDate() === day
  )
}

/**
 * Accepts the ways people actually type a date (20261201, 2026/12/1, 2026.12.1)
 * and returns YYYY-MM-DD. Anything else is returned trimmed, so the form's own
 * validation can explain the expected shape.
 */
export function normalizeDateInput(value: string): string {
  const trimmed = value.trim()
  if (!trimmed) return ''
  const digits = trimmed.replace(/[^0-9]/g, '')
  const parts = trimmed.match(/^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$/)
  if (parts) {
    const candidate = `${parts[1]}-${parts[2].padStart(2, '0')}-${parts[3].padStart(2, '0')}`
    if (isIsoDate(candidate)) return candidate
  }
  if (/^\d{8}$/.test(digits) && digits === trimmed.replace(/\s/g, '')) {
    const candidate = `${digits.slice(0, 4)}-${digits.slice(4, 6)}-${digits.slice(6, 8)}`
    if (isIsoDate(candidate)) return candidate
  }
  return trimmed
}

export function formatCount(value: number): string {
  return new Intl.NumberFormat('zh-CN').format(value)
}
