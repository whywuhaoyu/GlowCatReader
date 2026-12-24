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
  // 返回按钮要等异步写入成功才会离开。点击事件本身完成时，书库可能仍是上一章。
  const backToShelf=async()=>{
    await toolbar('返回书架')
    await page.locator('.books-grid').waitFor()
  }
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
  await backToShelf()
  await open(epub)
  await toolbar('目录')
  const toc=page.locator('.book-chapter-list')
  await toc.getByText('冬雪',{exact:true}).click()
  await page.waitForFunction(()=>document.querySelector('[data-anchor="雪"]')?.getBoundingClientRect().top<500)
  assert.equal(await page.locator('th').first().evaluate(el=>el.colSpan),2)
  await search('目标')
  await highlighted('目标')
  await backToShelf()

  // 使用真实 TXT 导入链。原文的 CRLF、补充平面字符和段首全角空白都应参与 UTF-16 定位。
  const passage='　　'+'甲'.repeat(34)+'𠮷🍂旧渡口，往北四里有旧渡口。ς\r\n　　南风过江。'
  const sample=resolve(folder,'原文定位.txt')
  fs.writeFileSync(sample,passage,{flag:'wx'})
  const file={path:sample,sha256:createHash('sha256').update(passage).digest('hex')}
  const id=(await api('/books/import',{generation,items:[file]})).items[0].book.id
  await page.reload()
  await rail('书架').click()
  const noFonts=route=>route.fulfill({status:503,json:{detail:'模拟导入字体列表读取失败'}})
  await page.route('**/api/books/fonts',noFonts)
  await open(id)
  await toolbar('排版')
  await page.locator('.reader-option-tabs').getByText('字体',{exact:true}).click()
  await page.unroute('**/api/books/fonts',noFonts)
  await button('重读字体列表').click()
  await button('重读字体列表').waitFor({state:'hidden'})
  assert(await page.locator('.book-reader-settings').evaluate(el=>el.contains(document.activeElement)))
  await button('收起排版').click()
  const source=paper.locator('.book-chapter-text')
  assert.equal(await source.textContent(),passage)
  assert.equal(await source.locator('p').first().evaluate(el=>getComputedStyle(el).textIndent),'0px')
  await toolbar('搜索')
  const query=page.getByLabel('搜索书中内容')
  await query.fill('旧渡口');await query.press('Enter')
  const results=page.locator('.book-result-list button')
  await results.nth(1).waitFor()
  const prefix=await results.nth(1).locator('mark').evaluate(el=>{
    const range=new Range()
    range.selectNodeContents(el.parentElement)
    range.setEndBefore(el)
    return range.toString()
  })
  assert.match(prefix,/四里有$/)
  await results.nth(1).click()
  await highlighted('旧渡口')
  assert.equal(await page.evaluate(()=>[...CSS.highlights.get('book-location')][0].startOffset),passage.lastIndexOf('旧渡口'))
  const collapse=button('收起书籍导航')
  if(await collapse.isVisible())await collapse.click()
  await search('σ')
  await highlighted('ς')
  if(await collapse.isVisible())await collapse.click()
  const quote='旧渡口。ς\r\n　　南风'
  await source.evaluate(root=>{
    const [first,last]=root.querySelectorAll('p')
    const range=new Range()
    range.setStart(first.firstChild,first.textContent.lastIndexOf('旧渡口'))
    range.setEnd(last.firstChild,last.textContent.indexOf('南风')+2)
    window.getSelection().removeAllRanges()
    window.getSelection().addRange(range)
    last.dispatchEvent(new MouseEvent('mouseup',{bubbles:true}))
  })
  await button('添加摘录').click()
  await button('保存摘录').click()
  await page.locator('.book-note-dialog[open]').waitFor({state:'hidden'})
  const [note]=(await api('/books/'+id)).annotations
  assert.equal(note.offset,passage.lastIndexOf('旧渡口'))
  assert.equal(note.quote,quote)
  await backToShelf()
  await open(id)
  await toolbar('摘录与笔记')
  await page.locator('.book-note-entry button').first().click()
  await highlighted(quote)
  await backToShelf()
  console.log('字库降级重读、段首留白、重复及异体大小写命中、跨段摘录复开通过')

  // 连续章题不能被自动跳过，提示也不能混入原文、进度或摘录。
  const dividers='第一章 小舟\r\n第二章 松林与长桥\r\n第三章 归途\r\n风过树梢。'
  const dividerPath=resolve(folder,'连续章题.txt')
  fs.writeFileSync(dividerPath,dividers,{flag:'wx'})
  const dividerFile={path:dividerPath,sha256:createHash('sha256').update(dividers).digest('hex')}
  const glideText=[1,10,2].map((lines,i)=>[
    '第'+(i+1)+'章 沿着堤岸',
    ...Array.from({length:lines},(_,j)=>'第'+(j+1)+'个路口，夜里传来船靠岸的声音。')
  ].join('\r\n')).join('\r\n')
  const glidePath=resolve(folder,'惯性滚动.txt')
  fs.writeFileSync(glidePath,glideText,{flag:'wx'})
  const glideFile={path:glidePath,sha256:createHash('sha256').update(glideText).digest('hex')}
  const [dividerId,glideId]=(await api('/books/import',{generation,items:[dividerFile,glideFile]})).items.map(row=>row.book.id)
  await page.reload()
  await rail('书架').click()

  // 同一次惯性滚动越过短章后，不能继续滚掉下一章的开头，更不能连跨两章。
  await resize({width:830,height:580})
  await open(glideId)
  await page.mouse.move(400,270)
  await page.waitForTimeout(300)
  for(const dy of [17,42,67,84,81,79,72,66,60,54,48,43,38,33,29,25,21,17,14,10,7,5,3,2,1]){
    await page.mouse.wheel(0,dy)
    await page.waitForTimeout(15)
  }
  const heading=paper.locator('.book-chapter h1')
  await heading.filter({hasText:'第2章 沿着堤岸'}).waitFor()
  assert(await paper.evaluate(el=>el.scrollHeight>el.clientHeight+2&&el.scrollTop<=1),'第二章应当可滚动，且停在章首')
  await paper.evaluate(el=>{el.scrollTop=el.scrollHeight})
  await page.waitForTimeout(300)
  await page.mouse.wheel(0,80)
  await heading.filter({hasText:'第3章 沿着堤岸'}).waitFor()
  await backToShelf()
  assert.equal((await api('/books/'+glideId)).state.chapter,2)
  await resize({width:1366,height:768})
  console.log('连续滚动只进入相邻章，新手势可再次跨章')

  await page.locator('[data-book="'+dividerId+'"] .books-cover').first().click()
  await paper.locator('.book-title-only').waitFor()
  for(const title of ['第一章 小舟','第二章 松林与长桥']){
    await paper.locator('.book-chapter h1').filter({hasText:title}).waitFor()
    assert.equal((await source.textContent()).trim(),'')
    await button('继续读下一章').click()
  }
  await source.getByText('风过树梢。',{exact:true}).waitFor()
  assert.equal(await paper.locator('.book-title-only').count(),0)
  await toolbar('排版')
  await page.locator('.reader-option-tabs').getByText('排版',{exact:true}).click()
  await button('分页翻页').click()
  await button('收起排版').click()
  await page.mouse.move(500,3)
  const track=page.getByLabel('全书阅读进度',{exact:true})
  await page.locator('.book-page-count').waitFor()
  const rect=await track.boundingBox()
  const pos=value=>rect.x+7.5+(rect.width-15)*value/100
  const mid=rect.y+rect.height/2
  await page.mouse.move(pos(Number(await track.inputValue())),mid)
  await page.mouse.down()
  await page.mouse.move(pos(45),mid)
  await page.locator('.book-seek-preview').filter({hasText:'松林与长桥'}).waitFor()
  assert(Math.abs((await track.boundingBox()).width-rect.width)<1,'拖动时不能因页数消失而改变轨道宽度')
  await page.mouse.up()
  await paper.locator('.book-chapter h1').filter({hasText:'松林与长桥'}).waitFor()
  await page.keyboard.press('Alt+ArrowLeft')
  await source.getByText('风过树梢。',{exact:true}).waitFor()
  await backToShelf()
  assert.equal((await api('/books/'+dividerId)).state.chapter,2)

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
