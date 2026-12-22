// 仅供 smoke.py 的新空库调用。位置、提示、焦点、目录与标记同时从 DOM 和服务回读核对。
const assert = require('node:assert/strict')
const {createHash,randomUUID} = require('node:crypto')
const fs = require('node:fs')
const {resolve} = require('node:path')
const {chromium} = require('playwright-core')

async function verify(page,origin,folder,resize=size=>page.setViewportSize(size)) {
  const problems = []
  page.on('pageerror', e => problems.push(e.message))
  page.setDefaultTimeout(10000)
  const api = async (url,body) => {
    const res = await page.request.fetch(origin+'/api'+url,{method:body?'POST':'GET',data:body,headers:{Origin:origin}})
    assert(res.ok(),url+' '+res.status())
    return res.json()
  }
  const {generation,data_root} = await api('/bootstrap')
  assert.equal(fs.realpathSync(folder),fs.realpathSync(data_root))
  assert.equal((await api('/books')).items.length,0)
  const items = ['分节.epub','长行.txt'].map(name=>{
    const path=resolve(folder,name)
    return {path,sha256:createHash('sha256').update(fs.readFileSync(path)).digest('hex')}
  })
  const [epub,txt]=(await api('/books/import',{generation,items})).items.map(row=>row.book.id)
  const state = await api('/books/'+txt+'/state',{generation,base_revision:0,chapter:0,offset:2,request_id:randomUUID()})
  const key='inkdesk.book-state-pending.v1:'+generation+':'+txt
  const invalid={generation,base_revision:state.revision,request_id:randomUUID(),session_id:randomUUID(),
    chapter:0,offset:500000,page:1,scroll:0,chapter_length:500000,zoom:1,duration_seconds:48}
  const button=name=>page.getByRole('button',{name,exact:true}).first()
  const rail=name=>page.locator('.nav-rail').getByRole('button',{name,exact:true})
  const toolbar=async name=>{await page.mouse.move(450,4);await button(name).click()}
  const paper=page.locator('.book-paper')
  const open=async id=>{
    await page.locator('[data-book="'+id+'"] .books-cover').first().click()
    await paper.locator('.book-chapter-text').waitFor()
  }
  const search=async query=>{
    await toolbar('搜索')
    const input=page.getByLabel('搜索书中内容')
    await input.fill(query);await input.press('Enter')
    await page.locator('.book-result-list button').first().click()
  }
  const highlighted=text=>page.waitForFunction(q=>[...(CSS.highlights.get('book-location')||[])].some(r=>r.toString()===q),text)
  await page.goto(origin)
  await page.evaluate(([k,value])=>localStorage.setItem(k,JSON.stringify(value)),[key,invalid])
  await resize({width:1021,height:720})
  await rail('收起侧栏').click()
  await resize({width:1020,height:720})
  await rail('展开侧栏').press('Enter')
  await page.locator('.nav-rail .brand b').waitFor()
  await page.keyboard.press('Escape')
  await page.waitForFunction(()=>document.activeElement===document.querySelector('.nav-rail .brand button'))
  await resize({width:1366,height:768})
  await rail('展开侧栏').click()
  await rail('书架').click()
  await open(txt)
  assert.equal((await api('/books/'+txt)).state.offset,2)
  assert.deepEqual(await page.evaluate(k=>[localStorage.getItem(k),JSON.parse(localStorage.getItem(k+'.invalid')).offset],key),[null,500000])
  await toolbar('排版')
  await page.locator('.reader-option-tabs').getByText('排版',{exact:true}).click()
  await button('滚动阅读').click()
  await page.keyboard.press('Escape')
  await page.waitForFunction(()=>document.activeElement===document.querySelector('.book-paper'))
  await page.keyboard.press('PageDown')
  await page.waitForFunction(()=>document.querySelector('.book-paper').scrollTop>0)
  await toolbar('排版')
  await button('收起排版').click()
  await page.waitForFunction(()=>document.activeElement===document.querySelector('.book-paper'))
  await search('春夏秋冬')
  await highlighted('春夏')
  await page.getByText('已定位到匹配起点，其余文字在下一段。').waitFor()
  await toolbar('返回书架')
  await open(epub)
  await toolbar('目录')
  const toc=page.locator('.book-chapter-list')
  await toc.getByText('冬雪',{exact:true}).click()
  await page.waitForFunction(()=>document.querySelector('[data-anchor="雪"]')?.getBoundingClientRect().top<500)
  assert.equal(await page.locator('th').first().evaluate(el=>el.colSpan),2)
  await search('目标')
  await highlighted('目标')
  await toolbar('返回书架')
  const fail=route=>route.request().method()==='POST'?route.fulfill({status:503,json:{detail:'模拟偏好写入失败'}}):route.continue()
  await page.route('**/api/preferences',fail)
  await button('切换纯封面').click()
  await button('重试同步').waitFor()
  await rail('设置').click()
  await button('管理漫画').waitFor()
  await page.unroute('**/api/preferences',fail)
  await button('重试同步').click()
  await button('重试同步').waitFor({state:'hidden'})
  assert.equal((await api('/preferences')).items['inkdesk.shelf.view'],'cover')
  assert.deepEqual(problems,[])
  console.log('异常位置保留、分段检索、EPUB 目录与高亮、键盘焦点、偏好补交通过')
}

async function run(){
  const [, , origin, folder] = process.argv
  assert.match(origin,/^http:\/\/127\.0\.0\.1:\d+$/)
  assert(folder)
  const browser=await chromium.launch({channel:'msedge',headless:true})
  try{
    const page=await browser.newPage({viewport:{width:1366,height:768},locale:'zh-CN'})
    await page.route('**/*',route=>{
      const url=new URL(route.request().url())
      return url.origin===origin||['data:','blob:'].includes(url.protocol)?route.continue():route.abort()
    })
    await verify(page,origin,folder)
  }finally{await browser.close()}
}
module.exports={verify}
if(require.main===module)run().catch(e=>{console.error(e);process.exitCode=1})
