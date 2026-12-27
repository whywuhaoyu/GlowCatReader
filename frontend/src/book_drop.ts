interface DropWebView extends EventTarget {
  postMessageWithAdditionalObjects(message: string, files: File[]): void
}

interface BookDrop {
  paths: string[]
  hasFolder: boolean
  archivePaths: string[]
}

/** 在拖入事件仍可读取文件时取得系统对象，交由桌面端核对本机路径。
 * @param event 书架接收到的外部拖入事件
 * @return 路径列表与文件夹标记
 * @author why
 * @date 2026/12/10
 */
export async function droppedBookPaths(event: DragEvent): Promise<BookDrop> {
  const transfer = event.dataTransfer
  const files = Array.from(transfer?.files ?? [])
  if (!transfer || !files.length) throw new Error('请从文件夹拖入本地书籍。')
  if (files.length > 100) throw new Error('每次最多拖入 100 个文件或文件夹，请分批添加。')
  const folders = Array.from(transfer.items).filter(item => item.kind === 'file').map(item => item.webkitGetAsEntry()?.isDirectory)
  const hasFolder = folders.some(Boolean)
  const fallback = '无法读取拖入的路径，请使用「导入书籍」选择文件或文件夹。'

  // 主页面的消息通道由 Tauri 占用，为本次拖入创建独立的同源 WebView2 消息通道。
  return new Promise<BookDrop>((resolve, reject) => {
    const frame = document.createElement('iframe')
    frame.hidden = true
    frame.name = 'inkdesk-book-drop'
    frame.src = '/book-drop.html'
    const timer = window.setTimeout(fail, 5000)
    function cleanup() {
      window.clearTimeout(timer)
      frame.remove()
    }
    function fail() {
      cleanup()
      reject(new Error(fallback))
    }
    frame.onerror = fail
    frame.onload = () => {
      try {
        const child = frame.contentWindow as (Window & {chrome?: {webview?: DropWebView}}) | null
        const webview = child?.chrome?.webview
        if (!webview?.postMessageWithAdditionalObjects) return fail()
        webview.addEventListener('message', event => {
          const paths = (event as MessageEvent).data?.paths
          if (!Array.isArray(paths) || paths.length !== files.length) return fail()
          cleanup()
          const archivePaths = paths.filter((path:string, i:number) => !folders[i] && /\.(cbz|zip)$/i.test(path))
          resolve({paths, hasFolder, archivePaths})
        }, {once: true})
        webview.postMessageWithAdditionalObjects(frame.name, files)
      } catch {
        fail()
      }
    }
    document.body.append(frame)
  })
}
