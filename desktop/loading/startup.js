const hint = document.getElementById('hint')
document.getElementById('retry').addEventListener('click', event => {
  event.currentTarget.disabled = true
  window.location.reload()
})
document.getElementById('logs').addEventListener('click', async () => {
  try {
    await window.__TAURI__.core.invoke('open_storage_location', {kind: 'logs'})
  } catch {
    hint.textContent = '暂时无法打开日志目录，请检查数据目录的读写权限。'
  }
})
document.getElementById('close').addEventListener('click', async () => {
  try {
    await window.__TAURI__.window.getCurrentWindow().close()
  } catch {
    hint.textContent = '请使用窗口右上角的关闭按钮。'
  }
})
