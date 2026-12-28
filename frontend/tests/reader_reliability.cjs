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
  const rail=name=>page.locator('.folio-masthead').getByRole('button',{name,exact:true})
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
    await page.waitForFunction(()=>document.activeElement===document.querySelector('.book-search-form input'))
    await input.fill(query);await input.press('Enter')
    await page.locator('.book-result-list button').first().click()
  }
  const highlighted=text=>page.waitForFunction(q=>[...(CSS.highlights.get('book-location')||[])].some(r=>r.toString()===q),text)
  await page.goto(origin)
  await page.evaluate(([k,value])=>localStorage.setItem(k,JSON.stringify(value)),[key,invalid])
  await resize({width:1021,height:720})
  // 首页按钮会先挂载再启用。press 不等待 enabled，过早按键会发给 body。
  const openLibrary=rail('搜索藏书').and(page.locator(':enabled'))
  await openLibrary.waitFor()
  await openLibrary.focus()
  assert(await openLibrary.evaluate(node=>node===document.activeElement))
  await openLibrary.press('Enter')
  await resize({width:1020,height:720})
  const libraryInput=page.getByRole('combobox',{name:'搜索藏书'})
  await libraryInput.waitFor()
  assert(await libraryInput.evaluate(node=>document.activeElement===node))
  await page.keyboard.press('Escape')
  await page.waitForFunction(()=>document.activeElement===document.querySelector('.folio-masthead .quick-search'))
  await resize({width:1366,height:768})
  await rail('书架').click()
  await button('视图').click()
  await button('切换宫格').click()
  await page.locator('.books-grid').waitFor()
  // 网络书晚于本地列表返回，重新排序后回车仍应选中原来的书。
  {
    const local=(await api('/books')).items
    const extra={...local[0],id:'web-late',title:'晚到的结果',format:'web',cover_url:'/api/online-books/web-late/cover',last_opened_at:'2099-01-01T00:00:00Z'}
    let release
    const gate=new Promise(resolve=>{release=resolve})
    const late=async route=>{await gate;await route.fulfill({json:{items:[extra]}})}
    const cover='**/api/online-books/web-late/cover'
    let requests=0
    const blocked=route=>{requests++;return route.abort()}
    await page.route(cover,blocked)
    await page.route('**/api/online-books',late)
    try{
      await page.keyboard.press('Control+k')
      const rows=page.locator('#found-books [role=option]')
      await rows.nth(1).waitFor()
      await libraryInput.press('ArrowDown')
      const selection=page.locator('#found-books [aria-selected=true] strong')
      const selected=await selection.textContent()
      release()
      await rows.nth(2).waitFor()
      assert.equal(await rows.first().locator('strong').textContent(),extra.title)
      assert.equal(await selection.textContent(),selected)
      await rows.first().locator('.ink-book-cover.generated>svg').waitFor()
      assert.equal(requests,0,'仅搜索本地藏书不应触发网书封面请求')
      await libraryInput.press('Escape')
    }finally{release();await page.unroute('**/api/online-books',late);await page.unroute(cover,blocked)}
  }
  await open(txt)
  assert.equal((await api('/books/'+txt)).state.offset,2)
  assert.deepEqual(await page.evaluate(k=>[localStorage.getItem(k),JSON.parse(localStorage.getItem(k+'.invalid')).offset],key),[null,500000])
  const before=await api('/books/settings?book_id='+txt)
  await page.mouse.move(500,300)
  await page.locator('.book-margin-tools [aria-label="阅读排版"]').click()
  const options=page.locator('.reader-options')
  await options.locator('.reader-quick-themes').waitFor()
  const setting=name=>options.getByRole('button',{name,exact:true})
  assert.equal(await options.locator('.reader-quick-themes button').count(),4)
  assert(await options.evaluate(pane=>{
    const text=document.querySelector('.book-chapter-text').getBoundingClientRect()
    const space=pane.getBoundingClientRect().left-text.right
    return !document.querySelector('.book-reader.drawer-open')&&space>=24&&Math.abs(text.left-space)<64
  }),'排版面板和正文之间应有足够空隙')
  await setting('仅本书').click()
  await options.locator('.reader-option-scope button[aria-pressed="true"]').filter({hasText:'仅本书'}).waitFor()
  const faces=options.getByRole('group',{name:'常用字体'})
  const chapterText=paper.locator('.book-chapter-text')
  assert.equal(await chapterText.evaluate(el=>getComputedStyle(el.parentElement.querySelector('h1')).textAlign),'start')
  for(const [label,family] of [['楷体','KaiTi'],['黑体','SimHei'],['宋体','SimSun']]){
    const face=faces.getByRole('button',{name:label,exact:true})
    await face.click()
    assert.equal(await face.getAttribute('aria-pressed'),'true')
    assert(await chapterText.evaluate((el,font)=>getComputedStyle(el).fontFamily.includes(font),family))
  }
  await setting('1.6').click()
  assert(await chapterText.evaluate(el=>{
    const style=getComputedStyle(el)
    return Math.abs(parseFloat(style.lineHeight)/parseFloat(style.fontSize)-1.6)<.01
  }),'调整行距后应采用实际字号计算')
  await setting('黑夜').click()
  assert.equal(await chapterText.evaluate(el=>getComputedStyle(el.parentElement.querySelector('h1')).textAlign),'center')
  await setting('增大字号').click()
  await setting('1.7').click()
  assert.equal(await setting('黑夜').getAttribute('aria-pressed'),'true')
  assert.equal(await setting('1.7').getAttribute('aria-pressed'),'true')
  const typography=options.locator('summary').filter({hasText:'高级排版'})
  await typography.click()
  await options.getByRole('group',{name:'正文字重'}).getByText('半粗',{exact:true}).click()
  const styleSaved=page.waitForResponse(res=>{
    if(!res.url().endsWith('/api/books/settings')||res.request().method()!=='POST'||!res.ok())return false
    const {book_id,settings}=res.request().postDataJSON()
    return book_id===txt&&settings.fontWeight===600&&settings.verticalMargin==='wide'
  })
  await options.getByRole('group',{name:'上下留白'}).getByText('宽松',{exact:true}).click()
  await styleSaved
  assert.equal(await paper.locator('.book-chapter-text').evaluate(el=>getComputedStyle(el).fontWeight),'600')
  assert(await paper.evaluate(el=>el.classList.contains('vertical-wide')&&!el.classList.contains('margin-wide')))
  const bookStyle=await api('/books/settings?book_id='+txt)
  assert.equal(bookStyle.book_settings.fontWeight,600)
  assert.equal(bookStyle.book_settings.verticalMargin,'wide')
  assert.deepEqual(bookStyle.global_settings,before.global_settings,'仅本书调整不能改变全局偏好')
  await typography.click()
  // 初次启用单书样式，再撤销回空配置。延迟最后一次写入，验证退出保护。
  {
    let release
    const gate=new Promise(resolve=>{release=resolve})
    const hold=async route=>{
      const req=route.request()
      if(req.method()==='POST'&&req.postDataJSON().book_id===txt&&!Object.keys(req.postDataJSON().settings).length)await gate
      await route.continue()
    }
    await page.route('**/api/books/settings',hold)
    try{
      const pending=page.waitForRequest(req=>req.url().endsWith('/api/books/settings')&&req.method()==='POST'&&
        req.postDataJSON().book_id===txt&&!Object.keys(req.postDataJSON().settings).length)
      await setting('恢复本次调整').click()
      await pending
      const firstText=await paper.locator('.book-chapter-text').textContent()
      await toolbar('下一章')
      await page.getByText('正在调整排版，请稍后再跳转。',{exact:true}).waitFor()
      assert.equal(await paper.locator('.book-chapter-text').textContent(),firstText)
      await toolbar('返回书架')
      await page.getByText('正在切换或恢复排版，请稍后再离开。',{exact:true}).waitFor()
      assert(await paper.isVisible())
      await button('关闭错误提示').click()
    }finally{release();await page.unroute('**/api/books/settings',hold)}
  }
  await page.waitForFunction(()=>document.querySelector('.reader-options .book-settings-content[aria-busy="false"]')&&
    document.querySelector('.reader-options [aria-label="恢复本次调整"]')?.disabled)
  const after=await api('/books/settings?book_id='+txt)
  assert.deepEqual(after.book_settings,before.book_settings,'撤销初次单书设置后仍应继承全局')
  assert.deepEqual(after.global_settings,before.global_settings)
  await setting('滚动阅读').click()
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
  const results=page.locator('.book-result-list button')
  const pager=page.locator('.book-search-pager')
  // 在请求返回前换词，旧结果不能冒充新词的命中。改回原词可继续查阅。
  {
    const start='**/api/books/'+id+'/search/start'
    let release
    const gate=new Promise(resolve=>{release=resolve})
    const hold=async route=>{await gate;await route.continue()}
    await page.route(start,hold)
    try{
      await query.fill('旧渡口');await query.press('Enter')
      await page.locator('.book-search-form + [role="status"]').waitFor()
      await query.fill('南风')
      release()
      await page.locator('.book-search-form > button[aria-label="搜索"]:enabled').waitFor()
      assert.equal(await results.count(),0)
      assert.equal(await pager.count(),0)
    }finally{release();await page.unroute(start,hold)}
  }
  await query.fill(' 旧渡口 ')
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
  if(!await query.isVisible())await toolbar('搜索')
  await query.fill('')
  const returnToOrigin=pager.getByRole('button',{name:'回到查找前'})
  await returnToOrigin.waitFor()
  assert.equal(await results.count(),0)
  assert.equal(await pager.locator('span,button[aria-label]').count(),0)
  await query.fill('旧渡口')
  assert.equal(await results.nth(1).getAttribute('aria-current'),'location')
  await query.fill('南风')
  await returnToOrigin.click()
  await query.waitFor({state:'hidden'})
  // 本章搜索直接使用正文，前缀中的扩展字、表情符号不应改写定位。
  await toolbar('搜索')
  await query.fill('旧渡口')
  await button('本章').click()
  await results.nth(1).waitFor()
  assert.equal(await results.count(),2)
  await results.first().click()
  await highlighted('旧渡口')
  assert.equal(await page.evaluate(()=>[...CSS.highlights.get('book-location')][0].startOffset),passage.indexOf('旧渡口'))
  await page.keyboard.press('F3')
  await page.waitForFunction(i=>[...(CSS.highlights.get('book-location')||[])][0]?.startOffset===i,passage.lastIndexOf('旧渡口'))
  await page.keyboard.press('Shift+F3')
  await page.waitForFunction(i=>[...(CSS.highlights.get('book-location')||[])][0]?.startOffset===i,passage.indexOf('旧渡口'))
  if(!await query.isVisible())await toolbar('搜索')
  await query.fill('不存在的命中')
  await query.press('Enter')
  assert.equal(await page.evaluate(()=>CSS.highlights.has('book-location')), false)
  await returnToOrigin.click()
  await query.waitFor({state:'hidden'})
  await toolbar('搜索')
  await query.fill('')
  await button('全书').click()
  await collapse.click()
  await search('σ')
  await highlighted('ς')
  if(await collapse.isVisible())await collapse.click()
  // 明确返回正文后重开查找，可以继续使用命中列表，但不应再把旧位置当成新查找的起点。
  await page.keyboard.press('Alt+ArrowLeft')
  await page.waitForFunction(()=>!CSS.highlights.has('book-location'))
  await toolbar('搜索')
  await results.first().waitFor()
  assert.equal(await returnToOrigin.count(),0)
  assert.equal(await page.locator('.book-result-list button[aria-current]').count(),0)
  await collapse.click()
  const quote='旧渡口。ς\r\n　　南风'
  const selectQuote=()=>source.evaluate(root=>{
    const [first,last]=root.querySelectorAll('p')
    const range=new Range()
    range.setStart(first.firstChild,first.textContent.lastIndexOf('旧渡口'))
    range.setEnd(last.firstChild,last.textContent.indexOf('南风')+2)
    window.getSelection().removeAllRanges()
    window.getSelection().addRange(range)
    last.dispatchEvent(new MouseEvent('mouseup',{bubbles:true}))
  })
  await selectQuote()
  await button('快速摘录').click()
  await page.locator('.book-selection-actions').waitFor({state:'detached'})
  assert.equal(await page.locator('.book-note-dialog[open]').count(),0,'快速摘录不应打开心得对话框')
  const [note]=(await api('/books/'+id)).annotations
  assert.equal(note.offset,passage.lastIndexOf('旧渡口'))
  assert.equal(note.quote,quote)
  await selectQuote()
  await button('写心得').click()
  const draft=page.locator('.book-note-dialog[open] textarea')
  await draft.fill('保留这段心得')
  await draft.press('Escape')
  await button('继续编辑').click()
  assert.equal(await draft.inputValue(),'保留这段心得')
  await button('保存摘录').click()
  await page.locator('.book-note-dialog[open]').waitFor({state:'hidden'})
  const edited=(await api('/books/'+id)).annotations
  assert.equal(edited.length,1,'重复选中同一位置的原句不能另建摘录')
  assert.equal(edited[0].id,note.id)
  assert.equal(edited[0].body,'保留这段心得')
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
  const glideText=[1,32,2].map((lines,i)=>[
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
  // 让页首停在第三行字的中间，确认残字被收起，翻过一屏仍能接上上一行。
  await paper.evaluate(el=>{
    const target=el.querySelectorAll('.book-chapter-text p')[2],range=new Range()
    range.selectNodeContents(target)
    const box=range.getBoundingClientRect()
    el.scrollTop=box.top+box.height/2-el.getBoundingClientRect().top
  })
  await page.waitForFunction(()=>document.querySelector('.book-clipped-line.at-start')?.offsetHeight>0)
  const visibleRows=()=>paper.evaluate(el=>{
    const [end,start]=el.parentElement.querySelectorAll('.book-clipped-line')
    const from=start.getBoundingClientRect().bottom,to=end.getBoundingClientRect().top
    const range=new Range()
    return [...el.querySelectorAll('.book-chapter-text p')].map((p,i)=>{
      range.selectNodeContents(p)
      const box=range.getBoundingClientRect()
      return box.top>=from-.5&&box.bottom<=to+.5?i:-1
    }).filter(i=>i>=0)
  })
  const firstScreen=await visibleRows()
  assert.equal(firstScreen[0],3)
  const y=await paper.evaluate(el=>el.scrollTop)
  await page.keyboard.press('PageDown')
  await page.waitForFunction(y=>document.querySelector('.book-paper').scrollTop>y,y)
  const secondScreen=await visibleRows()
  assert(secondScreen[0]<=firstScreen.at(-1)+1&&secondScreen.at(-1)>firstScreen.at(-1),'翻屏后必须连续显示完整正文行')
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
  await page.keyboard.press('Shift+F8')
  for(const title of ['第一章 小舟','第二章 松林与长桥']){
    await paper.locator('.book-chapter h1').filter({hasText:title}).waitFor()
    assert.equal((await source.textContent()).trim(),'')
    assert.equal(await page.locator('.line-guide').count(),0,'纯标题章不显示空尺')
    await button('继续读下一章').click()
  }
  await source.getByText('风过树梢。',{exact:true}).waitFor()
  assert.equal(await paper.locator('.book-title-only').count(),0)
  await page.locator('.line-guide').waitFor()
  await page.keyboard.press('F8')
  await page.locator('.line-guide').waitFor({state:'detached'})
  await toolbar('排版')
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

  // 检索其他书不清空原书架的筛选，再次打开能比较同名版本。显式关闭即忘记。
  {
    const filter=page.getByRole('textbox',{name:'搜索书架',exact:true})
    const target=(await api('/books/'+txt)).title
    await filter.fill('分节')
    await rail('搜索藏书').click()
    await libraryInput.fill(target)
    const hit=page.locator('#found-books [role=option]').filter({hasText:target}).first()
    await hit.waitFor()
    await libraryInput.press('Enter')
    await paper.locator('.book-chapter-text').waitFor()
    await page.waitForFunction(()=>document.activeElement===document.querySelector('.book-paper'))
    await backToShelf()
    assert.equal(await filter.inputValue(),'分节')
    await rail('搜索藏书').click()
    await hit.waitFor()
    assert.equal(await libraryInput.inputValue(),target)
    assert(await libraryInput.evaluate(el=>el.selectionStart===0&&el.selectionEnd===el.value.length))
    assert.equal(await hit.getAttribute('aria-selected'),'true')
    await libraryInput.press('Escape')
    await rail('搜索藏书').click()
    assert.equal(await libraryInput.inputValue(),'')
    await libraryInput.fill('这本书不在书架上')
    await button('找小说').waitFor()
    await button('找漫画').waitFor()
    assert((await page.locator('dialog.library-search footer').allInnerTexts()).every(text=>!text.includes('Enter')))
    await libraryInput.press('Escape')
    await filter.fill('')
  }
  const fail=route=>route.request().method()==='POST'?route.fulfill({status:503,json:{detail:'模拟偏好写入失败'}}):route.continue()
  await page.route('**/api/preferences',fail)
  await button('视图').click()
  await button('切换纯封面').click()
  await button('重试同步').waitFor()
  await rail('设置').click()
  await button('来源与网络').click()
  await page.locator('.content-prefs').getByRole('button',{name:'来源中心',exact:true}).waitFor()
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
