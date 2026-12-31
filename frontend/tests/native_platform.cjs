'use strict'

// 仅由 scripts/native_platform_smoke.py 通过匿名管道驱动，不接受外部站点或现有阅读会话。
const {chromium} = require('playwright-core')
const assert = require('node:assert/strict')
const path = require('node:path')
const {createInterface} = require('node:readline')
const {checkPageEdge, rejectBrokenEdges} = require('./reader_edge.cjs')
const input = createInterface({input: process.stdin})[Symbol.asyncIterator]()
const delay = milliseconds => new Promise(resolve=>setTimeout(resolve,milliseconds))
let stage = '核对隔离会话'
function record(name) { stage = name; console.log('原生检查 ' + name) }
async function read() {
  const row = await input.next()
  assert(!row.done)
  return JSON.parse(row.value)
}
async function probe(action, options={}) {
  console.log('@probe ' + JSON.stringify({action,...options}))
  return read()
}
async function waitFor(check) {
  for (let i=0; i<100; i++) {
    const answer = await check()
    if (answer) return answer
    await delay(100)
  }
  throw new Error('timeout')
}

const palettes = [
  [[33,184,98],[207,35,145],[43,96,214],[243,196,45]],
  [[238,100,36],[35,208,220],[153,45,229],[118,215,33]]
]
function fixture(colors) {
  return '<!doctype html><html><body style="margin:0;height:100vh;display:grid;grid-template:1fr 1fr/1fr 1fr">'
    + colors.map(rgb=>'<div style="background:rgb('+rgb.join(',')+')"></div>').join('')
    + '<script>window.hits=0;addEventListener("click",e=>{if(e.isTrusted)window.hits++})</script></body></html>'
}
function matches(pixels, colors) {
  return pixels.length===4 && colors.every((rgb,i)=>rgb.every((v,j)=>Math.abs(pixels[i][j]-v)<=7))
}

async function run() {
  const config = await read()
  assert.match(config.ws,/^ws:\/\/127\.0\.0\.1:\d+\/devtools\/browser\/[0-9a-f-]+$/)
  assert.match(config.origin,/^http:\/\/127\.0\.0\.1:\d+$/)
  assert(Number.isInteger(config.pid) && config.pid>0 && path.isAbsolute(config.store))
  const browser = await chromium.connectOverCDP(config.ws, {timeout:15000})
  const pages = () => browser.contexts().flatMap(c=>c.pages())
  const app = await waitFor(()=>pages().find(p=>p.url().startsWith(config.origin+'/')))
  app.setDefaultTimeout(10000)
  const [health, library, books] = await app.evaluate(()=>Promise.all(
    ['health','bootstrap','books'].map(k=>fetch('/api/'+k).then(r=>r.json()))))
  assert(health.pid===config.pid && health.app==='InkDesk')
  assert(library.generation && path.resolve(library.data_root)===path.resolve(config.store))
  assert(books.items.length===12 && books.items.some(b=>b.title==='雾港来信'))
  assert(await app.evaluate(()=>!!window.__TAURI__))
  const button = (name,scope=app) => scope.getByRole('button',{name,exact:true}).first()
  const click = (name,scope) => button(name,scope).click()

  if (config.requestedScale===1 && config.systemScale===1) {
    record('从 1021 像素缩至 950 像素，键盘搜索、取消并恢复焦点')
    const originalWidth = await app.evaluate(()=>innerWidth)
    const setWidth = async clientWidth=>{
      await probe('resize',{clientWidth})
      await app.waitForFunction(w=>innerWidth===w,clientWidth)
    }
    await setWidth(1021)
    const openLibrary=button('搜索藏书',app.locator('.folio-masthead')).and(app.locator(':enabled'))
    await openLibrary.waitFor()
    await openLibrary.focus()
    assert(await openLibrary.evaluate(node=>node===document.activeElement))
    await openLibrary.press('Enter')
    await setWidth(1020)
    await setWidth(950)
    const search=app.getByRole('combobox',{name:'搜索藏书'})
    await search.waitFor()
    assert(await search.evaluate(el=>el===document.activeElement))
    const ime=await app.context().newCDPSession(app)
    try{
      await ime.send('Input.imeSetComposition',{text:'wu',selectionStart:2,selectionEnd:2})
      await search.evaluate(node=>node.dispatchEvent(new KeyboardEvent('keydown',{
        key:'Enter',keyCode:229,isComposing:true,cancelable:true,bubbles:true
      })))
      assert(await search.evaluate(el=>el===document.activeElement))
      await ime.send('Input.insertText',{text:'雾港'})
      assert.equal(await search.inputValue(),'雾港')
    }finally{await ime.detach()}
    await app.locator('#found-books [role=option]').filter({hasText:'雾港来信'}).waitFor()
    await app.keyboard.press('Escape')
    await app.waitForFunction(()=>document.activeElement===document.querySelector('.folio-masthead .quick-search'))
    await setWidth(1021)
    record('恢复窗口宽度后核对书房标志并保留搜索焦点')
    const logo = app.locator('.folio-masthead .folio-nameplate img')
    await logo.waitFor()
    assert(await logo.evaluate(img=>img.complete && img.naturalWidth>0))
    assert(await openLibrary.evaluate(node=>node===document.activeElement))
    await setWidth(originalWidth)
  }

  // 小屏 Windows runner 在 150% 时初始视口可能不足 681 CSS 像素，先满足宽屏书页测试条件。
  const screen = await app.evaluate(()=>({width:innerWidth,scale:devicePixelRatio}))
  if (screen.width<=680) {
    await probe('resize',{clientWidth:Math.ceil(760*screen.scale)})
    await app.waitForFunction(()=>innerWidth>680)
  }
  record('书页边线与缩放')
  await click('继续阅读')
  await app.locator('.book-chapter').waitFor()
  const options = {engine:'WebView2',theme:'浅色',systemScale:config.systemScale,shadow:false}
  const light = await checkPageEdge(app,options)
  if (config.requestedScale) assert(Math.abs(light.dpr-config.requestedScale)<0.01)
  await rejectBrokenEdges(app,options)
  await app.mouse.move(480,250)
  await app.mouse.move(480,5)
  record('切换夜间排版并核对书页阴影')
  await click('排版')
  await click('黑夜')
  const night = {...options,theme:'黑夜'}
  assert.notEqual((await checkPageEdge(app,night)).expectedColor,light.expectedColor)
  const shadow = app.getByRole('checkbox',{name:'书页阴影'})
  assert(!await shadow.isChecked())
  await shadow.check()
  await checkPageEdge(app,{...night,shadow:true})
  await shadow.uncheck()
  await checkPageEdge(app,night)
  record('关闭排版并从阅读页返回最近')
  await click('收起排版')
  await app.mouse.move(480,5)
  await click('返回最近')
  await app.locator('.ink-home .ink-lead').waitFor()
  await click('发现',app.locator('.folio-masthead'))
  const nav = app.getByRole('navigation',{name:'内容发现'})
  await click('发现小说',nav)
  const strip = app.getByRole('navigation',{name:'官网标签'})
  const pane = app.locator('.platform-pane')
  await click('官方平台',nav)
  const tabs = []
  async function open(name, host) {
    record('离线载入'+name)
    const prior = pages()
    await click('打开 '+name,app.locator('.platform-cards'))
    await pane.waitFor()
    const page = await waitFor(()=>pages().find(p=>!prior.includes(p)))
    const url = 'https://'+host+'/glowcat-offline-probe'
    const body = fixture(palettes[tabs.length])
    await page.route('**/*',route=>route.request().url()===url
      ? route.fulfill({status:200,contentType:'text/html; charset=utf-8',body})
      : route.abort())
    await page.goto(url,{timeout:12000})
    assert(await page.evaluate(()=>window.hits===0 && !window.__TAURI__ && !window.__TAURI_INTERNALS__))
    tabs.push(page)
  }
  async function bounds() {
    await delay(450)
    return pane.evaluate(node=>{
      const {left,top,width,height}=node.getBoundingClientRect()
      return [left,top,width,height].map(n=>Math.round(n*devicePixelRatio))
    })
  }
  const hits = () => Promise.all(tabs.map(tab=>tab.evaluate(()=>window.hits)))
  async function validate(index, covered=false) {
    record('整窗标记与宿主层级 '+(index+1))
    const rect = await bounds()
    const sample = async()=>matches(await probe('pixels',{bounds:rect}),palettes[index])
    await waitFor(sample)
    if (covered) {
      record('遮挡时必须检出画面异常')
      const mask = await tabs[index].addStyleTag({content:'body::after{content:"";position:fixed;inset:0;background:#888}'})
      await delay(350)
      assert.equal(await sample(),false)
      await mask.evaluate(el=>el.remove())
      await waitFor(sample)
    }
    record('原生点击只送达当前标签 '+(index+1))
    const before = await hits()
    const expected = [...before]
    expected[index]++
    for (const target of ['Chrome_WidgetWin_1','Chrome_RenderWidgetHostHWND','Chrome_WidgetWin_0']) {
      if (!await probe('click',{target,bounds:rect})) continue
      await delay(500)
      if ((await hits())[index]!==before[index]) break
    }
    assert.deepEqual(await hits(),expected)
    return rect
  }
  async function back() {
    record('返回本地界面后官网宿主不再遮挡')
    await click('返回小说发现',strip)
    await pane.waitFor({state:'hidden'})
    await delay(300)
    await probe('shelf')
  }

  await open('番茄小说','fanqienovel.com')
  await validate(0,true)
  await back()
  await open('起点中文网','www.qidian.com')
  await validate(1)
  await click('番茄小说',strip)
  const original = await validate(0)
  record('改变整窗尺寸')
  await probe('resize')
  const changed = await validate(0)
  assert(changed[2]!==original[2] || changed[3]!==original[3])
  record('关闭当前标签后显示相邻标签')
  await click('关闭 番茄小说',strip)
  await waitFor(()=>button('起点中文网',strip).getAttribute('aria-current').then(v=>v==='page'))
  assert(matches(await probe('pixels',{bounds:await bounds()}),palettes[1]))
  await back()
  record('官网前台离开书源导入时，先显示本地草稿确认')
  await click('来源中心',nav)
  await click('添加来源',app.locator('.center-top'))
  await app.getByRole('dialog',{name:'添加来源'}).getByRole('button',{name:/^导入小说书源/}).click()
  await click('粘贴文本',app.locator('.rule-import'))
  const editor = app.getByRole('textbox',{name:'规则 JSON',exact:true})
  try {
    await editor.fill('离线示例草稿')
    for (const search of [false,true]) {
      await click('起点中文网',strip)
      await pane.waitFor()
      if (search) {
        await click('搜索藏书',app.locator('.folio-masthead'))
        const input=app.getByRole('combobox',{name:'搜索藏书'})
        await input.fill('雾港来信')
        await app.locator('#found-books [role=option]').first().click()
      } else await click('最近',app.locator('.folio-masthead'))
      const guard = app.getByRole('dialog',{name:'核对未完成的导入'})
      await guard.waitFor()
      await pane.waitFor({state:'hidden'})
      await delay(300)
      await probe('shelf')
      await click('留在此处',guard)
      assert.equal(await editor.inputValue(),'离线示例草稿')
    }
  } finally {
    if(await button('返回管理').isVisible())await click('返回管理')
    if(await button('放弃并离开').isVisible())await click('放弃并离开')
  }
  record('回到书架后搜索并核对唯一可见的样书')
  await click('书架',app.locator('.folio-masthead'))
  await click('视图')
  await click('切换宫格')
  await app.getByLabel('搜索书架',{exact:true}).fill('雾港来信')
  const cards=app.locator('.books-grid [data-book],.shelf-list [data-book]')
  await waitFor(async()=>await cards.count()===1 && await cards.first().isVisible() && (await cards.first().innerText()).includes('雾港来信'))
  await probe('shelf')
  record('检查通过，等待客户端自行关闭')
  console.log('@pass')
}

// 不向报告输出调试地址、异常参数或网页内容，明确给出失败步骤。
function fail() { console.log('原生失败 '+stage); process.exit(1) }
setTimeout(fail,120000).unref()
run().then(()=>process.exit(0),fail)
