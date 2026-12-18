/** 将核心本地界面偏好与书架标记同步至 SQLite（随本机完整 ZIP 备份与恢复持久化）。 */
import {api} from './api'

const SYNCED_KEYS = [
  'inkdesk.platforms',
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
let saving: Promise<void> | undefined

/** 启动时补齐本地偏好，恢复书库时以目标备份中的官网目录为准。
 * @param restoring 是否刚切换到恢复后的书库
 * @return 是否用数据库中的值补齐了缺失的本地偏好
 * @author why
 * @date 2026/12/18
 */
export async function hydratePreferencesFromDatabase(restoring=false): Promise<boolean> {
  try {
    const response = await api<{items: Record<string, unknown>}>('/preferences')
    const remote = response?.items || {}
    let restored = false
    const toPush: Record<string, unknown> = {}
    for (const key of SYNCED_KEYS) {
      if (key === 'inkdesk.platforms' && restoring) {
        // 旧备份没有平台偏好时也要回到默认值，不能把恢复前的自定义域名送进新库。
        if (Object.prototype.hasOwnProperty.call(remote,key)) localStorage.setItem(key,JSON.stringify(remote[key]))
        else localStorage.removeItem(key)
        continue
      }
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
  } catch (error) {
    if (restoring) throw error
    return false
  }
}

export function syncPreference(key: string, value: unknown): void {
  pending.set(key, value)
  clearTimeout(flushTimer)
  flushTimer = setTimeout(() => { void flushPreferences().catch(() => {}) }, 400)
}

export async function flushPreferences(): Promise<void> {
  clearTimeout(flushTimer)
  if (saving) await saving
  if (!pending.size) return
  const items = Object.fromEntries(pending)
  pending.clear()
  saving = api('/preferences', {items}).catch(error => {
    for (const [key,value] of Object.entries(items)) if (!pending.has(key)) pending.set(key,value)
    throw error
  }).finally(() => { saving=undefined })
  await saving
}
