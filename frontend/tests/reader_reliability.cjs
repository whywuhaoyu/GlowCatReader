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
  await resize({width:1280,height:720})
  await toolbar('阅读助手')
  const companion=page.locator('.book-reader-assistant')
  await companion.waitFor()
  const selectionScope=companion.getByRole('button',{name:'选文',exact:true})
  await selectionScope.waitFor()
  assert(await selectionScope.isDisabled())
  assert.match(await selectionScope.getAttribute('title'),/选择文字/)
  assert(await selectionScope.evaluate(el=>getComputedStyle(el).opacity==='1'),'禁用范围仍应清晰可读')
  for(const [width,height] of [[1280,720],[830,580],[1366,768]]){
    await resize({width,height})
    await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done()))))
    assert(await companion.evaluate(pane=>{
      const content=document.querySelector('.book-chapter-text').getBoundingClientRect()
      const panel=pane.getBoundingClientRect()
      return !document.querySelector('.book-drawer-shade')&&content.left>=0&&content.right+16<=panel.left
    }),'阅读助手不能压住原文或把正文置灰，窗口宽度 '+width)
  }
  await toolbar('阅读助手')
  await companion.waitFor({state:'hidden'})
  await page.mouse.move(500,300)
  await page.locator('.book-margin-tools').waitFor()
  assert.equal(await page.locator('.book-reader-toolbar').getByRole('button').count(),0,'收起的工具栏不能重复进入可访问性树')
  const readingLabels=selector=>page.locator(selector+' button span:visible').allInnerTexts().then(labels=>
    labels.filter(name=>['目录','搜索','书签','笔记'].includes(name)))
  const edgeLabels=await readingLabels('.book-margin-tools')
  assert.deepEqual(edgeLabels,['目录','搜索','书签','笔记'])
  const marginFormat=page.locator('.book-margin-tools [aria-label="排版"]')
  const formatBox=await marginFormat.boundingBox()
  await marginFormat.click()
  const options=page.locator('.reader-options')
  await options.locator('.reader-quick-themes').waitFor()
  const formatOpened=page.locator('.book-window-tools [aria-label="排版"]')
  assert(await formatOpened.evaluate((el,box)=>el.contains(document.elementFromPoint(
    box.x+box.width/2,box.y+box.height/2)),formatBox),'点排版后，原位置仍应是排版')
  assert.deepEqual(await readingLabels('.book-quick-nav'),edgeLabels,'展开排版后仍可按原顺序找到笔记与搜索')
  const setting=name=>options.getByRole('button',{name,exact:true})
  assert.equal(await options.locator('.reader-quick-themes button').count(),4)
  for(const [width,height] of [[1440,900],[830,580],[1366,768]]){
    await resize({width,height})
    await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done()))))
    assert(await options.evaluate(pane=>{
      const scroller=pane.querySelector('.book-settings-content')
      const bottom=scroller.getBoundingClientRect().bottom
      const rows=pane.querySelectorAll('.reader-compose,.reader-mode-option,.reader-option-more summary')
      return [...rows].every(row=>{
        const box=row.getBoundingClientRect()
        return box.top>=bottom-3||box.bottom<=bottom+3
      })
    }),'排版首屏末尾的预设、翻页和高级排版须整行显示或滚动后显示，窗口宽度 '+width)
  }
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
  // 渐进滚动的首帧还没到落点。等翻页结束再记录切换工具前的位置。
  const beforeTools=await paper.evaluate(node=>new Promise(resolve=>{
    let last=node.scrollTop,stable=0
    const sample=()=>{
      stable=node.scrollTop===last?stable+1:0
      last=node.scrollTop
      if(stable>=4)resolve(last)
      else requestAnimationFrame(sample)
    }
    requestAnimationFrame(sample)
  }))
  for(const key of ['F6','Shift+F6']){
    await page.keyboard.press(key)
    await page.waitForFunction(()=>document.activeElement?.closest('.book-reader-toolbar'))
    await page.keyboard.press(key)
    assert(await paper.evaluate(node=>document.activeElement===node))
    assert.equal(await paper.evaluate(node=>node.scrollTop),beforeTools,'键盘切换阅读工具不移动正文')
  }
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
  const chapterInput=page.getByLabel('搜索章节',{exact:true})
  await chapterInput.fill('冬雪')
  for(const flags of [{isComposing:true},{keyCode:229}]){
    for(const key of ['Escape','ArrowDown','Enter']){
      const allowed=await chapterInput.evaluate((el,options)=>
        el.dispatchEvent(new KeyboardEvent('keydown',{...options,bubbles:true,cancelable:true})),{...flags,key})
      assert(allowed,'输入法组词时不能抢占目录按键')
      assert.equal(await chapterInput.inputValue(),'冬雪')
      assert(await chapterInput.evaluate(el=>el===document.activeElement))
    }
  }
  await chapterInput.press('Escape')
  assert.equal(await chapterInput.inputValue(),'')
  await toc.getByText('冬雪',{exact:true}).click()
  await page.waitForFunction(()=>document.querySelector('[data-anchor="雪"]')?.getBoundingClientRect().top<500)
  assert.equal(await page.locator('th').first().evaluate(el=>el.colSpan),2)
  await search('目标')
  await highlighted('目标')
  await backToShelf()

  // 使用真实 TXT 导入链。原文的 CRLF、补充平面字符和段首全角空白都应参与 UTF-16 定位。
  const passage='　　'+'甲'.repeat(34)+'𠮷🍂旧渡口，往北四里有旧渡口。ς\r\n　　南风过江。春灯，又见春灯，第三处春灯。'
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
  // 0、1、3 条命中时，鼠标和键盘使用相同的循环边界。
  const seeResult=async(name,index,count)=>{
    if(!await query.isVisible())await toolbar('搜索')
    if(name.includes('F3'))await page.keyboard.press(name)
    else await pager.getByRole('button',{name,exact:true}).click()
    if(!await query.isVisible())await toolbar('搜索')
    await pager.locator('span').filter({hasText:(index+1)+' / '+count}).waitFor()
    // 单条循环前后都是 1 / 1，必须等该次跳转写完进度、解除查找锁。
    await pager.locator('button[aria-label="下一个结果"]:enabled').waitFor()
    assert.equal(await results.nth(index).getAttribute('aria-current'),'location')
  }
  await query.fill('春灯');await query.press('Enter')
  await results.nth(2).waitFor()
  await seeResult('上一个结果',2,3)
  await seeResult('F3',0,3)
  await seeResult('Shift+F3',2,3)
  await seeResult('下一个结果',0,3)
  await query.fill('南风');await query.press('Enter')
  await results.first().waitFor()
  await seeResult('Shift+F3',0,1)
  await seeResult('下一个结果',0,1)
  await query.fill('不存在的命中')
  assert.equal(await page.evaluate(()=>CSS.highlights.has('book-location')),false,'编辑新词时隐藏旧命中')
  await query.press('Enter')
  await page.locator('.book-result-list .book-side-empty').filter({hasText:'没有找到匹配内容。'}).waitFor()
  assert.equal(await pager.locator('button[aria-label]').count(),0)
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
  await page.getByRole('dialog',{name:'编辑心得',exact:true}).waitFor()
  await draft.fill('保留这段心得')
  assert(await button('保存心得').isEnabled())
  await draft.press('Escape')
  await button('继续编辑').click()
  assert.equal(await draft.inputValue(),'保留这段心得')
  assert(await draft.evaluate(el=>el===document.activeElement),'继续编辑应返回原心得')
  await button('保存心得').click()
  await page.locator('.book-note-dialog[open]').waitFor({state:'hidden'})
  await page.mouse.move(340,230)
  await page.locator('.book-brief-status').waitFor({timeout:2000})
  const savedFooter=page.locator('.book-resting-footer')
  const footerPosition=()=>savedFooter.evaluate(el=>[...el.children].map(child=>{
    const box=child.getBoundingClientRect()
    return [box.left,box.top,box.width,box.height]
  }))
  const whileSaving=await footerPosition()
  const statusBox=await page.locator('.book-brief-status').boundingBox()
  assert(statusBox&&statusBox.x+statusBox.width<whileSaving[0][0],'保存反馈不得挡住进度与翻章')
  await page.locator('.book-brief-status').waitFor({state:'hidden'})
  assert.deepEqual(await footerPosition(),whileSaving,'短提示消失时页脚操作保持原位')
  const edited=(await api('/books/'+id)).annotations
  assert.equal(edited.length,1,'重复选中同一位置的原句不能另建摘录')
  assert.equal(edited[0].id,note.id)
  assert.equal(edited[0].body,'保留这段心得')
  await backToShelf()
  await open(id)
  await toolbar('摘录与笔记')
  await page.locator('.book-note-entry button').first().click()
  await highlighted(quote)
  const beforeReview=page.viewportSize()
  await page.setViewportSize({width:830,height:580})
  const exitBook=page.locator('.book-reader-identity button').first()
  assert.equal((await exitBook.innerText()).trim(),'返回书架','回顾时须直接说明退出本书的去向')
  assert.equal(await page.locator('.book-note-mode').innerText(),'回顾 · 不改进度')
  await page.setViewportSize(beforeReview)
  await backToShelf()
  // 只把合成书目插到真实测试书之前，正文检索、位置跳转和笔记都走隔离服务。
  {
    const local=(await api('/books')).items.find(row=>row.id===id)
    const extras=Array.from({length:100},(_,i)=>({...local,id:'web-'+i,title:'虚构前册'+i,
      format:'web',cover_url:null,last_opened_at:'2099-01-01T00:00:00Z'}))
    const extra=route=>route.fulfill({json:{items:extras}})
    await page.route('**/api/online-books',extra)
    try{
      await rail('搜索藏书').click()
      const panel=page.locator('dialog.library-search')
      await panel.getByRole('button',{name:'书名',exact:true}).click()
      await libraryInput.fill(local.title)
      await button('只在本书中查找').click()
      assert.equal(await libraryInput.inputValue(),local.title)
      const range=panel.getByRole('combobox',{name:'选择检索书架',exact:true})
      assert((await range.innerText()).includes(local.title),'单书选择必须包括排序第 101 位以后的书')
      await panel.getByRole('button',{name:'正文',exact:true}).click()
      await libraryInput.fill('春灯')
      await button('管理正文索引').click()
      await button('建立索引').click()
      const hits=page.locator('#found-books [role=option]')
      await hits.nth(2).waitFor()
      await hits.nth(2).click()
      await source.waitFor()
      await toolbar('返回搜索结果')
      await hits.nth(2).waitFor()
      await page.waitForFunction(()=>document.querySelectorAll('#found-books [role=option]')[2]?.getAttribute('aria-selected')==='true')
      assert.equal(await panel.getByText('原结果不在当前范围内。',{exact:true}).count(),0)
      assert.equal(await libraryInput.inputValue(),'春灯')
      assert.equal(await hits.nth(2).getAttribute('aria-selected'),'true')
      assert((await range.innerText()).includes(local.title))
      await libraryInput.press('Escape')
    }finally{await page.unroute('**/api/online-books',extra)}
  }
  {
    await rail('搜索藏书').click()
    await button('笔记中心').click()
    const notes=page.locator('.note-section')
    const find=notes.getByLabel('搜索笔记与书签',{exact:true})
    await find.fill('保留这段心得')
    const item=notes.locator('.note-entry')
    await item.click()
    await button('编辑笔记').click()
    const text=notes.getByLabel('我的感想',{exact:true})
    await text.fill('未确认的修改')
    await notes.getByRole('button',{name:'取消',exact:true}).click()
    await button('继续编辑').click()
    assert.equal(await text.inputValue(),'未确认的修改')
    assert(await text.evaluate(el=>el===document.activeElement),'取消放弃后应回到笔记编辑框')
    await text.press('Escape')
    await button('放弃更改').click()
    await notes.waitFor({state:'hidden'})
    await rail('搜索藏书').click()
    await button('笔记中心').click()
    await find.fill('保留这段心得')
    await item.click()
    await button('编辑笔记').click()
    await text.fill('保留这段心得，另补一行')
    const tag=notes.getByLabel('标签',{exact:true})
    await tag.fill('渡口')
    await page.mouse.click(2,2)
    await button('继续编辑').click()
    assert(await tag.evaluate(el=>el===document.activeElement))
    let edits=0
    const observe=r=>{if(r.url().includes('/annotations/')&&r.url().endsWith('/edit'))edits++}
    page.on('request',observe)
    await page.evaluate(()=>{
      const set=Storage.prototype.setItem
      Storage.prototype.setItem=function(key,value){
        if(key==='inkdesk.notebook.v1'){
          Storage.prototype.setItem=set
          throw new DOMException('模拟本机标签存储已满','QuotaExceededError')
        }
        return set.call(this,key,value)
      }
    })
    await button('保存更改').click()
    await notes.getByRole('alert').filter({hasText:'感想已保存，标签未保存'}).waitFor()
    assert.equal((await api('/books/'+id)).annotations[0].body,'保留这段心得，另补一行')
    assert.equal(await tag.inputValue(),'渡口')
    await button('保存更改').click()
    await item.filter({hasText:'渡口'}).waitFor()
    page.off('request',observe)
    assert.equal(edits,1,'标签失败重试不能重复写已保存的正文')
    const original=(await api('/books/'+id)).state
    const activePage=()=>page.locator('.folio-masthead [aria-current=page]').getAttribute('aria-label')
    const before=await activePage()
    await button('从此处续读').waitFor()
    await button('回到原文').click()
    await highlighted(quote)
    const progress=page.locator('.book-progress-slider')
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))
    // 单侧滚动条会挤偏文字列。上下两条窄遮边都必须按真实文字边线对齐。
    const clipped=await page.locator('.book-clipped-line').evaluateAll(edges=>{
      const frame=document.querySelector('.book-chapter-text').getBoundingClientRect()
      return edges.map(edge=>{
        const box=edge.getBoundingClientRect()
        return box.left<=frame.left&&box.right>=frame.right&&Math.abs(box.left+box.right-frame.left-frame.right)<1
      })
    })
    assert.deepEqual(clipped,[true,true])
    const onQuote=await progress.getAttribute('aria-valuetext')
    await page.getByLabel('书籍正文',{exact:true}).evaluate(el=>el.dispatchEvent(new Event('scroll')))
    assert.equal(await progress.getAttribute('aria-valuetext'),onQuote,'对齐完成后迟到的滚动事件不能改变摘录的正文偏移')
    await toolbar('返回笔记中心')
    await item.waitFor()
    assert.equal(await activePage(),before,'笔记后方原工作区保持不变')
    assert.deepEqual((await api('/books/'+id)).state,original,'只回看引文不更新书库进度')
    assert.equal(await find.inputValue(),'保留这段心得')
    assert.equal(await item.getAttribute('aria-pressed'),'true')
    // 再次回看后改为续读。反馈要在正文下方，不能盖住末行、进度或翻章。
    await button('回到原文').click()
    await highlighted(quote)
    await page.mouse.move(340,230)
    await savedFooter.getByRole('button',{name:'从此处续读'}).click()
    const resumed=page.locator('.book-brief-status').filter({hasText:'已从此处续读'})
    await resumed.waitFor({timeout:2500})
    const box=await resumed.boundingBox(),body=await paper.boundingBox()
    assert(box&&body&&box.y>=body.y+body.height-1&&box.x+box.width<(await footerPosition())[0][0],'续读提示不得压住正文或进度')
    await toolbar('返回笔记中心')
    await item.waitFor()
    await button('关闭笔记中心').click()
  }
  // 延迟本机保存的回执，确认导出范围取点击时的完整结果，独立于当前渲染上限。
  {
    const route='**/api/books/notebook'
    const fixture=Array.from({length:120},(_,i)=>({
      family:'novel',kind:'annotation',id:'sample-'+i,book_id:id,chapter:0,offset:i,
      created_at:'2026-12-29T04:00:00Z',quote:'海边的第'+(i+1)+'枚贝壳',body:'片段'+(i+1)
    }))
    const respond=r=>r.fulfill({json:{items:fixture,more:false}})
    await page.route(route,respond)
    try{
      await rail('搜索藏书').click()
      await button('笔记中心').click()
      const notes=page.locator('.note-section')
      await notes.locator('.note-entry').nth(89).waitFor()
      assert.equal(await notes.locator('.note-entry').count(),90)
      await page.evaluate(()=>{
        window.__TAURI__={core:{invoke:(name,options)=>new Promise(resolve=>{
          if(name!=='save_markdown_export')throw Error('非预期的本机调用')
          window.noteExport={...options,resolve}
        })}}
      })
      await button('导出筛选结果为 Markdown').click()
      await page.waitForFunction(()=>!!window.noteExport)
      await notes.getByLabel('搜索笔记与书签',{exact:true}).fill('第120枚')
      await notes.getByText('海边的第120枚贝壳',{exact:true}).first().waitFor()
      assert.equal(await notes.locator('.note-entry').count(),1)
      const body=await page.evaluate(()=>{const x=window.noteExport;x.resolve(x.filename);return x.body})
      assert.equal(body.split('\n## ').length-1,120)
      assert(fixture.every(n=>body.includes(n.quote)))
      await notes.getByText('已按点击时的筛选导出 120 条阅读手记。',{exact:true}).waitFor()
      await button('关闭笔记中心').click()
      console.log('120 条笔记首屏 90 条，修改筛选后导出仍保留原 120 条及对应反馈')
    }finally{
      await page.evaluate(()=>{delete window.__TAURI__;delete window.noteExport})
      await page.unroute(route,respond)
    }
  }
  console.log('字库降级重读、段首留白、循环查找、跨段摘录、单书索引及笔记返回通过')

  // 连续章题不能被自动跳过，提示也不能混入原文、进度或摘录。
  const dividers='第一章 小舟\r\n第二章 松林与长桥\r\n第三章 归途\r\n风过树梢。'
  const dividerPath=resolve(folder,'连续章题.txt')
  fs.writeFileSync(dividerPath,dividers,{flag:'wx'})
  const dividerFile={path:dividerPath,sha256:createHash('sha256').update(dividers).digest('hex')}
  const glideText=[1,32,2].map((lines,i)=>[
    '第'+(i+1)+'章 沿着堤岸',
    ...Array.from({length:lines},(_,j)=>j===16?'抵岸。':'第'+(j+1)+'个路口，夜里传来船靠岸的声音。')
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
  // 视线落在短段右侧时浏览器返回段尾。重开仍应留出一行上文，不能把段尾当成下一段的开头。
  const edgeOffset=await paper.evaluate(el=>{
    const body=el.querySelector('.book-chapter-text'),p=[...body.querySelectorAll('p')].find(row=>row.textContent==='抵岸。')
    const range=new Range()
    range.selectNodeContents(p)
    const row=range.getBoundingClientRect()
    el.scrollTop+=row.top+row.height/2-el.getBoundingClientRect().top-90
    range.setStart(body,0)
    return range.toString().length
  })
  await page.waitForTimeout(350)
  await backToShelf()
  assert.equal((await api('/books/'+glideId)).state.offset,edgeOffset,'短段末尾的偏移不能被忽略')
  await open(glideId)
  await heading.filter({hasText:'第2章 沿着堤岸'}).waitFor()
  await page.waitForTimeout(260)
  const landed=await paper.evaluate(el=>{
    const row=new Range()
    row.selectNodeContents([...el.querySelectorAll('.book-chapter-text p')].find(p=>p.textContent==='抵岸。'))
    return row.getBoundingClientRect().top-el.getBoundingClientRect().top
  })
  assert(landed>=22&&landed<130,'短段末尾重开后仍应看到完整原句，实际距页首 '+landed)
  console.log('短段末尾重开后仍在原句')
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
    const filter=page.getByLabel('搜索书架',{exact:true})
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
