export const readerThemes = [
  { id: 'follow', label: '跟随', paper: 'var(--ui-page)', ink: 'var(--ui-ink)' },
  { id: 'paper', label: '纸色', paper: '#f6f4ed', ink: '#201f1b' },
  { id: 'parchment', label: '羊皮', paper: '#eee2cb', ink: '#3f3325' },
  { id: 'green', label: '浅绿', paper: '#e3eae0', ink: '#192b20' },
  { id: 'day', label: '白天', paper: '#ffffff', ink: '#222222' },
  { id: 'dark', label: '黑夜', paper: '#1c2023', ink: '#d4d2c9' },
  { id: 'scroll', label: '古卷', paper: '#f4e7d3', ink: '#4a382e' },
  { id: 'mist', label: '晨雾', paper: '#e7f0f7', ink: '#273b4d' },
  { id: 'lilac', label: '紫藤', paper: '#ebe8ee', ink: '#342e3c' },
  { id: 'cherry', label: '樱花', paper: '#f4e9e7', ink: '#4a3332' },
  { id: 'wood', label: '木纹', paper: '#e9decb', ink: '#443323' },
  { id: 'linen', label: '素雅', paper: '#edece7', ink: '#373a34' },
  { id: 'forest', label: '深林', paper: '#1c302a', ink: '#dce7da' },
  { id: 'ocean', label: '深海', paper: '#1b2a40', ink: '#e2e9f0' },
  { id: 'coral', label: '珊瑚', paper: '#f4e6dc', ink: '#49332a' },
  { id: 'mint', label: '薄荷', paper: '#e0eeea', ink: '#243f37' },
  { id: 'lavender', label: '薰衣', paper: '#ebe9f2', ink: '#3e394c' },
  { id: 'cream', label: '奶油', paper: '#faf2dc', ink: '#40341f' },
  { id: 'coffee', label: '深棕', paper: '#30251e', ink: '#edddca' },
  { id: 'olive', label: '橄榄', paper: '#e6ecd6', ink: '#37412b' },
  { id: 'rose', label: '玫瑰', paper: '#f5dce4', ink: '#4c3440' },
  { id: 'slate', label: '石板', paper: '#dfe6ec', ink: '#31404a' },
] as const

export type ReaderTheme = typeof readerThemes[number]['id']

// 把获取到的 WebView 颜色转成颜色选择器接受的格式。
export function toHexColor(color: string) {
  if (/^#[0-9a-f]{6}$/i.test(color)) return color.toLowerCase()
  const rgb = color.match(/^rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)$/)
  return rgb ? '#' + rgb.slice(1).map(channel => Number(channel).toString(16).padStart(2, '0')).join('') : ''
}

// 与书页上的 CSS brightness 使用同一 sRGB 通道比例，保留用户选择的原色。
export function dimColor(color: string, brightness: number) {
  if (brightness >= 100) return color
  return color.replace(/[0-9a-f]{2}/gi, channel =>
    Math.round(parseInt(channel, 16) * brightness / 100).toString(16).padStart(2, '0'))
}

export function contrastRatio(a: string, b: string) {
  function luminance(color: string) {
    const channels = color.slice(1).match(/[0-9a-f]{2}/gi)?.map(value => parseInt(value, 16))
    if (channels?.length !== 3) return NaN
    const [r, g, b] = channels.map(channel => {
      const value = channel / 255
      return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4
    })
    return 0.2126 * r + 0.7152 * g + 0.0722 * b
  }
  const l1 = luminance(a), l2 = luminance(b)
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)
}
