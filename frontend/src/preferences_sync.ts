/** 将核心本地界面偏好与书架标记同步至 SQLite（随本机完整 ZIP 备份与恢复持久化）。 */
import {api} from './api'

const SYNCED_KEYS = [
  'inkdesk.shelf.markers',
  'inkdesk.shelf.view',
  'inkdesk.shelf.density',
  'inkdesk.comics.view',
  'inkdesk.comics.density',
  'inkdesk.reading.display',
  'inkdesk.reading.layouts',
  'inkdesk.navigation-order',
  'inkdesk.navigation-layout',
  'inkdesk.sidebar-collapsed',
  'inkdesk.corner-style',
  'inkdesk.corner-custom',
  'inkdesk.font-scale',
] as const

let flushTimer: ReturnType<typeof setTimeout> | undefined
const pending = new Map<string, unknown>()

export async function hydratePreferencesFromDatabase(): Promise<boolean> {
  try {
    const response = await api<{items: Record<string, unknown>}>('/preferences')
    const remote = response?.items || {}
    let restored = false
    const toPush: Record<string, unknown> = {}
    for (const key of SYNCED_KEYS) {
      const localRaw = localStorage.getItem(key)
      if (localRaw === null && Object.prototype.hasOwnProperty.call(remote, key)) {
        const value = remote[key]
        localStorage.setItem(key, typeof value === 'string' ? value : JSON.stringify(value))
        restored = true
      } else if (localRaw !== null && !Object.prototype.hasOwnProperty.call(remote, key)) {
        try {
          toPush[key] = JSON.parse(localRaw)
        } catch {
          toPush[key] = localRaw
        }
      }
    }
    if (Object.keys(toPush).length) {
      void api('/preferences', {items: toPush}).catch(() => {})
    }
    return restored
  } catch {
    return false
  }
}

export function syncPreference(key: string, value: unknown): void {
  pending.set(key, value)
  clearTimeout(flushTimer)
  flushTimer = setTimeout(() => {
    const items = Object.fromEntries(pending.entries())
    pending.clear()
    if (Object.keys(items).length) {
      void api('/preferences', {items}).catch(() => {})
    }
  }, 400)
}
