'use strict'
const byId = id => document.getElementById(id)
const choose = byId('choose'), files = byId('files'), pair = byId('pair'), code = byId('code')
const queue = byId('queue'), message = byId('message'), statusLine = byId('status')
let credential = '', active = false, stopped = false, queued = [], sent = 0
const retrying = new Set()
const invite = location.hash.slice(1)
if (invite) history.replaceState(null, '', location.pathname)

function disconnected() {
  stopped = true
  credential = ''
  byId('picker').hidden = true
  byId('tip').textContent = '重新开启接收后，请用手机再次扫码。'
  statusLine.textContent = '连接已断开'
  message.textContent = '请检查 Wi-Fi，或在电脑重新开启手机传书。'
  for (const item of queued) item.finish('未发送', true)
  queued = []
  for (const item of retrying) item.finish('请先在电脑核对，未收到时重新连接发送。', true, false, true)
  retrying.clear()
}

async function connect(secret) {
  pair.hidden = true
  message.textContent = ''
  statusLine.textContent = '正在连接'
  try {
    const response = await fetch('/pair', {method:'POST', headers:{'X-Pair':secret}})
    const data = await response.json()
    if (!response.ok || !data?.key) {
      statusLine.textContent = '待配对'
      message.textContent = data?.message || '配对未完成，请核对电脑上的配对码。'
      pair.hidden = false
      code.focus()
      code.select()
      return
    }
    credential = data.key
    code.value = ''
    byId('picker').hidden = false
    statusLine.textContent = '已连接'
    follow()
  } catch {
    statusLine.textContent = '待配对'
    message.textContent = '无法连接电脑，请检查网络和接收窗口。'
    pair.hidden = false
    code.focus()
    code.select()
  }
}

let failures = 0, waiting = false
function waitForComputer() {
  waiting = true
  statusLine.textContent = '等待电脑'
}
async function follow() {
  if (stopped) return
  if (!active && !document.hidden) {
    const wasWaiting = waiting
    try {
      const result = await fetch('/check', {method:'POST', headers:{Authorization:'Bearer '+credential},signal:AbortSignal.timeout?.(8000)})
      if (result.status === 403 || result.status === 410) return disconnected()
      if (!result.ok) throw new Error('无法确认接收状态')
      failures = 0
      // 只恢复尚未接收的队列。已经发送但结果未知的文件由用户核对后决定是否重试。
      if (wasWaiting && !stopped && (await result.json()).busy === false) {
        waiting = false
        statusLine.textContent = '已连接'
        sendNext()
      }
    } catch {
      if (++failures >= 2) return disconnected()
    }
  }
  setTimeout(follow, waiting ? 1200 : 5000)
}

function addFile(file, comic) {
  const article = document.createElement('article')
  article.innerHTML = '<div class="row"><span></span><span class="state" role="status"></span></div>' +
    '<div class="meta"><span></span><button type="button">取消</button></div><progress aria-label="传输进度" max="100" value="0"></progress>'
  queue.append(article)
  const state = article.querySelector('.state'), action = article.querySelector('button')
  const progress = article.querySelector('progress'), meta = article.querySelector('.meta span')
  article.querySelector('span').textContent = file.name
  state.textContent = '等待发送'
  meta.textContent = (file.size >= 1048576 ? (file.size/1048576).toFixed(1)+' MB' : Math.ceil(file.size/1024)+' KB') + (comic?' · 漫画':' · 书架')
  const item = {file, comic, action, progress, state, finish(text, failed, retry=false, uncertain=false) {
    progress.hidden = true
    const duplicate = !failed && text === '已在书架，未重复添加'
    state.textContent = uncertain ? '待核对' : failed ? '未入架' : duplicate ? '已在书架' : '✓ '+text
    if (duplicate) meta.textContent += ' · 已跳过'
    state.classList.toggle('bad', failed)
    if (failed) meta.textContent = text
    action.hidden = stopped || !retry
    if (retry && !stopped) {
      retrying.add(item)
      action.disabled = false
      action.textContent = '重试'
      action.onclick = () => {
        if (stopped) return
        if (sent + queued.length >= 100) {
          message.textContent = '本次接收已满，请在电脑重新开启。'
          return
        }
        retrying.delete(item)
        article.remove()
        addFile(file,comic)
        sendNext()
      }
    } else {
      action.onclick = null
      item.file = null
    }
  }}
  if (!/\.(txt|epub|pdf|cbz|zip)$/i.test(file.name)) return item.finish('不支持这种格式', true)
  if (!file.size || file.size > (comic?512:120)*1048576) return item.finish('文件为空或超过大小限制',true)
  item.cancel = action.onclick = () => {
    queued = queued.filter(row => row !== item)
    item.finish('已取消',true)
  }
  queued.push(item)
}

function sendNext() {
  if (active || stopped || waiting || !queued.length) return
  active = true
  sent++
  const item = queued.shift()
  const {file, state, action, progress} = item
  const request = new XMLHttpRequest()
  request.open('POST', '/send')
  request.timeout = 15*60*1000
  request.setRequestHeader('Authorization','Bearer '+credential)
  request.setRequestHeader('X-Book-Name',encodeURIComponent(file.name))
  request.setRequestHeader('X-Book-As',item.comic?'comic':'book')
  request.setRequestHeader('Content-Type','application/octet-stream')
  request.responseType = 'json'
  state.textContent = '发送中'
  action.onclick = () => request.abort()
  request.upload.onprogress = e => {
    const pct = Math.min(100, Math.floor(100*e.loaded/file.size))
    progress.value = pct
    state.textContent = pct === 100 ? '正在入架' : pct+'%'
    action.hidden = pct === 100
  }
  request.onload = () => {
    if (request.status !== 200 && request.status !== 422) sent--
    if (request.status === 409 && !stopped) {
      // 接收端尚在收尾，本次未被接收。保留位置和取消入口，避免连发整批。
      queued.unshift(item)
      progress.value = 0
      state.textContent = '等待发送'
      action.hidden = false
      action.onclick = item.cancel
      waitForComputer()
      return
    }
    const failed = request.status !== 200
    // 507 是电脑接收文件前的容量检查，释放磁盘空间后可以直接重试。
    const uncertain = (request.status >= 500 && request.status !== 507) || (!failed && !request.response?.message)
    item.finish(request.response?.message || '请核对电脑上的接收结果',failed || uncertain,request.status >= 500,uncertain)
    if (request.status === 403 || request.status === 410) disconnected()
  }
  request.onabort = () => {
    item.finish('已取消',true)
    if (!stopped) waitForComputer()
  }
  request.onerror = request.ontimeout = () => {
    item.finish('传输中断。先在电脑上核对，未收到时再重试。',true,true,true)
    if (!stopped) waitForComputer()
  }
  request.onloadend = () => {active = false;sendNext()}
  request.send(file)
}

pair.onsubmit = event => {event.preventDefault();connect(code.value)}
choose.onclick = () => files.click()
files.onchange = () => {
  message.textContent = ''
  if (stopped) {files.value = '';return}
  if (files.files.length + sent + queued.length > 100) {
    message.textContent = '本次最多发送 100 份，请分批开启接收。'
  } else {
    for (const file of files.files) addFile(file, /\.(cbz|zip)$/i.test(file.name) || (/\.pdf$/i.test(file.name) && byId('comic').checked))
  }
  files.value = ''
  sendNext()
}
if (invite && /^[\w-]{32}$/.test(invite)) connect(invite)
else {pair.hidden = false;statusLine.textContent = '待配对'}
