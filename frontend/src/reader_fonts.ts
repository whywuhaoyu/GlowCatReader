/**
 * 读取系统报告的字族名称。正文交给浏览器按 CSS 字族排版，无需导入系统字体文件。
 * @author why
 */
import {native} from './api'

export interface ReaderSystemFont {
  value: string
  label: string
  family: string
}

// 旧版已经保存这些英文标识，系统以中文报告时也要能找到原来的设置。
const oldNames: Record<string, string> = {
  SimSun: '宋体', 'Microsoft YaHei': '微软雅黑', KaiTi: '楷体', FangSong: '仿宋',
  SimHei: '黑体', DengXian: '等线', 'Noto Serif SC': '思源宋体', 'Noto Sans SC': '思源黑体',
}
const oldAliases = new Map<string, string>()
for (const [name, zh] of Object.entries(oldNames)) {
  oldAliases.set(name.toLowerCase(), name)
  // 思源是旧菜单中的 Noto 系列说明；Adobe 的同名字族可以另外安装。
  if (!name.startsWith('Noto ')) oldAliases.set(zh, name)
}
type FamilyNames = readonly [string, string]

function systemFont(name: string, localName: string): ReaderSystemFont {
  const canonical = oldAliases.get(name.toLowerCase()) ?? name
  const known = Object.hasOwn(oldNames, canonical) ? oldNames[canonical] : undefined
  const display = known ?? localName
  let label = display
  if (canonical === 'SimSun') label = '宋体（默认书刊）'
  else if (display !== canonical && (!known || canonical.startsWith('Noto '))) label = display + '（' + canonical + '）'
  const names = [...new Set([canonical, name, localName])]
  return {
    value: canonical === 'SimSun' ? 'default' : 'system:' + canonical,
    label,
    family: names.map(family => JSON.stringify(family)).join(', ') + ', serif',
  }
}

export function storedReaderSystemFont(value: string): ReaderSystemFont | null {
  if (typeof value !== 'string' || !value.startsWith('system:')) return null
  const name = value.slice(7).trim()
  return name && !name.startsWith('@') && !/[\u0000-\u001f]/u.test(name) ? systemFont(name, name) : null
}

async function browserFontNames(requestAccess: boolean): Promise<FamilyNames[]> {
  if (!window.queryLocalFonts) throw new Error('当前浏览器不支持读取系统字体，可在桌面版选择，或使用已导入的字体。')
  if (!requestAccess) {
    // 浏览器要求通过用户操作申请权限；打开书籍只复用已经授予的权限。
    try {
      const permission = await navigator.permissions.query({name: 'local-fonts' as PermissionName})
      if (permission.state !== 'granted') return []
    } catch { return [] }
  }
  try {
    const fonts = await window.queryLocalFonts()
    return fonts.map(font => [font.family, font.family])
  } catch {
    throw new Error('浏览器未能读取系统字体。请在前台打开字体设置，并允许访问本机字体后重试。')
  }
}

export async function readerSystemFonts(requestBrowserAccess = false): Promise<ReaderSystemFont[]> {
  let names: readonly FamilyNames[]
  if (window.__TAURI__) {
    try { names = await native<FamilyNames[]>('list_system_fonts') }
    catch (error) { throw new Error(typeof error === 'string' ? error : '无法读取 Windows 系统字体，请重试。') }
  } else {
    names = await browserFontNames(requestBrowserAccess)
    if (!names.length && !requestBrowserAccess) return []
  }
  const unique = new Map<string, ReaderSystemFont>()
  for (const [rawName, rawLocal] of names) {
    const name = rawName.trim(), local = rawLocal.trim() || name
    if (!name || name.startsWith('@') || local.startsWith('@') || /[\u0000-\u001f]/u.test(name + local)) continue
    const font = systemFont(name, local)
    const key = font.value.toLowerCase()
    if (!unique.has(key)) unique.set(key, font)
  }
  if (!unique.size) throw new Error('没有读到可用的系统字族，请重试。')
  const collator = new Intl.Collator('zh-CN', {numeric: true, sensitivity: 'base'})
  return [...unique.values()].sort((a, b) =>
    Number(b.value === 'default') - Number(a.value === 'default') || collator.compare(a.label, b.label))
}
