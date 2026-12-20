import { CONTEXT_COLORS, contextDistribution, estimatedInput, formatCompactTokens, inputUsage } from './overview.js'

const HTML_ESCAPE_MAP = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
}

export function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, ch => HTML_ESCAPE_MAP[ch])
}

export function tokenCount(value, locale = 'en-US') {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—'
  return Number(value).toLocaleString(locale)
}

export function contextShare(row, category, locale = 'en-US') {
  const composition = contextDistribution(row)
  const ratio = composition.total > 0 ? (composition.parts[category] || 0) / composition.total : 0
  return new Intl.NumberFormat(locale, {
    style: 'percent',
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  }).format(Number.isFinite(ratio) ? ratio : 0)
}

export function contextTooltip(row, category, tr, locale = 'en-US') {
  if (!row || typeof row !== 'object') return ''
  const usage = inputUsage(row)
  const composition = contextDistribution(row)
  const estimated = estimatedInput(row)
  const titleParts = []
  if (row.seq !== undefined && row.seq !== null && row.seq !== '') {
    titleParts.push(`#${escapeHtml(row.seq)}`)
  }
  if (row.model) {
    titleParts.push(escapeHtml(row.model))
  }
  const heading = titleParts.join(' · ') || escapeHtml(tr('requests'))

  const metric = (labelKey, value) => (
    `<div class="tooltip-total"><span>${escapeHtml(tr(labelKey))}</span><b>${value === null ? escapeHtml(tr('usage_not_recorded')) : escapeHtml(tokenCount(value, locale))}</b></div>`
  )

  const rowsHtml = composition.categories.map(key => {
    const safeKey = escapeHtml(key)
    const color = escapeHtml(CONTEXT_COLORS[key] || CONTEXT_COLORS.unclassified)
    const rowClass = key === category ? ' class="hovered-part"' : ''
    return `<tr data-tooltip-part="${safeKey}"${rowClass}><td><i style="background:${color}"></i>${escapeHtml(tr(`category_${key}`))}</td><td>${escapeHtml(tokenCount(composition.parts[key] || 0, locale))}</td><td>${escapeHtml(contextShare(row, key, locale))}</td></tr>`
  }).join('')

  return `<div class="inspector-chart-tooltip"><strong>${heading}</strong>`
    + `<table><thead><tr><th>${escapeHtml(tr('category'))}</th><th>${escapeHtml(tr(composition.reported ? 'allocated_tokens' : 'estimated_tokens'))}</th><th>${escapeHtml(tr('context_share'))}</th></tr></thead><tbody>${rowsHtml}</tbody></table>`
    + metric('provider_input', usage.input)
    + metric('estimated_context', estimated)
    + `<p class="tooltip-note">${escapeHtml(tr(composition.reported ? 'allocation_note' : 'estimate_note'))}</p>`
    + metric('cached_input', usage.cached)
    + metric('uncached_input', usage.uncached)
    + '</div>'
}

export function deltaTooltip(row, tr, locale = 'en-US') {
  if (!row || typeof row !== 'object') return ''
  const base = contextTooltip(row, null, tr, locale)
  const signed = typeof row.delta === 'number' && Number.isFinite(row.delta)
    ? `${row.delta > 0 ? '+' : row.delta < 0 ? '−' : ''}${formatCompactTokens(Math.abs(row.delta))}`
    : '—'
  const basisKey = row.deltaSource === 'provider' ? 'provider_input' : 'estimated_context'
  return `${base}<div class="inspector-chart-tooltip tooltip-delta-footer"><span>${escapeHtml(tr('change_from_previous'))} · ${escapeHtml(tr(basisKey))}</span><b>${escapeHtml(signed)}</b></div>`
}

export function snapshotTooltip(parts, activeKey, total, tr, locale = 'en-US') {
  const safeParts = Array.isArray(parts) ? parts : []
  const rowsHtml = safeParts.map(part => {
    const safeKey = escapeHtml(part.key)
    const color = escapeHtml(part.color || CONTEXT_COLORS.unclassified)
    const rowClass = part.key === activeKey ? ' class="hovered-part"' : ''
    const pct = new Intl.NumberFormat(locale, {
      style: 'percent',
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
    }).format(Number.isFinite(part.share) ? part.share : 0)
    return `<tr data-tooltip-part="${safeKey}"${rowClass}><td><i style="background:${color}"></i>${escapeHtml(part.label || tr(`part_${part.key}`))}</td><td>${escapeHtml(tokenCount(part.value, locale))}</td><td>${escapeHtml(pct)}</td></tr>`
  }).join('')
  return `<div class="inspector-chart-tooltip"><strong>${escapeHtml(tr('context_composition'))}</strong>`
    + `<table><thead><tr><th>${escapeHtml(tr('category'))}</th><th>${escapeHtml(tr('estimated_tokens'))}</th><th>${escapeHtml(tr('context_share'))}</th></tr></thead><tbody>${rowsHtml}</tbody></table>`
    + `<div class="tooltip-total"><span>${escapeHtml(tr('estimated_context'))}</span><b>${escapeHtml(tokenCount(total, locale))}</b></div>`
    + `<p class="tooltip-note">${escapeHtml(tr('estimate_note'))}</p></div>`
}

export function viewportTooltipPosition(element, point, size) {
  if (!element || typeof element.getBoundingClientRect !== 'function' || typeof window === 'undefined') {
    return point
  }
  const bounds = element.getBoundingClientRect()
  const [width, height] = Array.isArray(size?.contentSize) ? size.contentSize : [270, 220]
  const innerWidth = Number.isFinite(window.innerWidth) ? window.innerWidth : 1280
  const innerHeight = Number.isFinite(window.innerHeight) ? window.innerHeight : 800
  const left = Math.max(12, Math.min(bounds.left + point[0] + 16, innerWidth - width - 12)) - bounds.left
  const top = Math.max(12, Math.min(bounds.top + point[1] - height - 16, innerHeight - height - 12)) - bounds.top
  return [left, top]
}
