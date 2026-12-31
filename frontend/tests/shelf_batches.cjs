// 仅在新建的隔离库运行，预置 2001 本不重复的合成 TXT。
const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')

async function test(){
  const [, ,origin,folder]=process.argv
  assert(folder && require('node:path').isAbsolute(folder),'需要显式传入独立样本库目录')
  assert.match(origin,/^http:\/\/127\.0\.0\.1:\d+$/)
  const browser=await chromium.launch({channel:'msedge',headless:true})
  try{
    const page=await browser.newPage({viewport:{width:1280,height:720},deviceScaleFactor:1.25,locale:'zh-CN'})
    page.setDefaultTimeout(9000)
    const problems=[],sent=[]
    page.on('pageerror',e=>problems.push(e.message))
    page.on('console',m=>{if(/Failed to resolve component: Arrow(?:Up)?Right/.test(m.text()))problems.push('图标未解析')})
    await page.route('**/*',route=>{
      const url=new URL(route.request().url())
      if(url.origin===origin||['data:','blob:'].includes(url.protocol))return route.continue()
      problems.push('意外外部请求')
      return route.abort()
    })
    const click=name=>page.getByRole('button',{name,exact:true}).first().click()
    const option=async(label,name)=>{
      await page.getByRole('combobox',{name:label,exact:true}).click()
      await page.getByRole('option',{name,exact:true}).click()
    }
    const list=async()=> (await (await page.request.get(origin+'/api/books')).json()).items
    const bootstrap=await (await page.request.get(origin+'/api/bootstrap')).json()
    const {realpathSync}=require('node:fs')
    assert(bootstrap.generation && realpathSync(folder)===realpathSync(bootstrap.data_root),'书库目录与测试样本不一致')
    const books=await list()
    assert.equal(books.length,2001)
    assert(books.every(b=>b.title.includes('海边随笔')&&b.status==='want'&&!b.source_id))
    const ids=new Set(books.map(b=>b.id))
    const statusCount=async()=> (await list()).filter(b=>b.status==='reading').length
    // 恰好五本时，首页为一主四次。逐本检查标题和进度，预览不能打开阅读器。
    await page.route('**/api/books',route=>route.fulfill({json:{items:books.slice(0,5)}}),{times:1})
    await page.goto(origin)
    const queue=page.locator('.reading-queue')
    await queue.locator('.recent-line').nth(3).waitFor()
    for(const width of [830,1366]){
      await page.setViewportSize({width,height:width===830?580:768})
      assert(await queue.evaluate(el=>{
        const title=el.querySelector('h2')
        return title.scrollWidth<=title.clientWidth+1&&[...el.querySelectorAll('.ink-return')].every(row=>
          row.querySelector('strong').clientWidth>70&&row.scrollWidth<=row.clientWidth+1)
      }),'队列内的四个书名及进度都应可见')
    }
    // 最近页单独覆盖长来源、首读、百分比和手动标为已读，不改写导入的书籍。
    await page.route('**/api/books',route=>route.fulfill({json:{items:books.map((b,i)=>i<6?{
      ...b,last_opened_at:'2026-12-20T12:00:0'+(9-i),source_name:i===1?'很长的网络书籍来源用于检查省略':'',
      progress:i===2?50:i===3?25:i===4?87.5:0,status:i===3?'read':'want'
    }:b)}}),{times:1})
    await page.goto(origin)
    await page.locator('.ink-row-books .reading-label').first().waitFor()
    for(const width of [831,1020,1022,1160,1280]){
      await page.setViewportSize({width,height:720})
      assert(await page.locator('.ink-row-books .reading-label').evaluateAll(rows=>rows.length===12&&rows.every(row=>{
        const status=row.lastElementChild
        return getComputedStyle(status).whiteSpace==='nowrap'&&status.getBoundingClientRect().right<=row.getBoundingClientRect().right+1&&row.scrollWidth<=row.clientWidth+1
      })))
    }
    const labels=await page.locator('.reading-queue').innerText()
    assert(labels.includes('已开始')&&labels.includes('50%'))
    const recentCard=i=>page.locator('.reading-queue [data-resume="book-'+books[i].id+'"]')
    assert.equal(await recentCard(4).locator('.reading-label>span').last().innerText(),'87.5%','书卡进度与正文精度一致')
    assert.equal(await recentCard(3).locator('.reading-label>span').last().innerText(),'已读')
    assert.equal(await recentCard(3).locator('.ink-meter').count(),0,'手动已读后不再展示旧的四分之一进度线')
    assert.equal(await recentCard(2).locator('.ink-meter i').evaluate(el=>el.style.width),'50%')
    assert.equal(await page.locator('.reading-queue .recent-line').count(),6)
    assert.deepEqual(await page.locator('.ink-row-books').evaluateAll(rows=>rows.map(row=>row.children.length)),[6,6])
    const homeIds=await page.locator('.home-book .peek').evaluateAll(buttons=>buttons.map(b=>b.dataset.inspect))
    assert.equal(new Set(homeIds).size,12,'首页不可重复陈列相同书籍')
    const firstTitle=await page.locator('.reading-queue strong').first().textContent()
    await page.locator('.reading-queue .recent-line').first().hover()
    await page.locator('.reading-queue .preview').first().click()
    assert.equal(await page.locator('.ink-lead h1').textContent(),firstTitle)
    assert.equal(await page.locator('.ink-sample').count(),0,'章首不应补入未读正文')
    await page.keyboard.press('Control+k')
    const search=page.getByRole('combobox',{name:'搜索藏书'})
    await search.fill('海边随笔')
    assert.equal(await page.locator('#found-books [role=option]').count(),30)
    await page.keyboard.press('Escape')
    await click('设置')
    await click('软件外观')
    await page.getByRole('combobox',{name:'窗口外观',exact:true}).click()
    await page.getByRole('option',{name:'暗墨深色',exact:true}).click()
    await click('来源与网络')
    const manage=page.locator('.content-prefs').getByRole('button',{name:'来源中心',exact:true})
    await manage.waitFor()
    assert.equal(await manage.locator('svg[aria-hidden=true]').count(),1)
    await manage.press('Enter')
    const comicCategory=page.getByRole('group',{name:'来源种类'}).getByRole('button',{name:'漫画',exact:true})
    await comicCategory.click()
    assert.equal(await comicCategory.getAttribute('aria-pressed'),'true')
    await page.locator('.source-item').first().waitFor()
    await page.locator('.folio-masthead').getByRole('button',{name:'漫画',exact:true}).press('Enter')
    await page.locator('.cm-main').waitFor()
    const {generation}=await (await page.request.get(origin+'/api/bootstrap')).json()
    const created=await page.request.post(origin+'/api/books/categories',{data:{generation,name:'临时分拣'}})
    assert(created.ok())
    await click('书架')
    await click('视图')
    await click('切换宫格')
    // 浏览与整理共用分类标题，筛选数量随结果变化，勾选数量只看底部整理栏。
    const study=page.locator('.study-bar')
    const expectBooks=async count=>{
      const suffix=' · '+count+' 本，管理分类与分组'
      const heading=study.locator('.study-title[title$="'+suffix+'"]')
      await heading.waitFor()
      assert((await heading.getAttribute('title')).endsWith(suffix))
      if(!count)await page.locator('.shelf-no-results').waitFor()
    }
    const menu=study.locator('.study-small-menu:popover-open')
    const sortBooks=async name=>{
      await study.getByRole('button',{name:'排序',exact:true}).click()
      await menu.getByRole('button',{name,exact:true}).click()
    }
    await expectBooks(2001)
    const folderPanel=page.locator('#book-folders')
    assert.equal(await page.locator('.novel-nav,.discovery-page nav[aria-label="内容发现"]').count(),0,'书架中不重复展示找书导航')
    assert(!(await folderPanel.isVisible()),'日常浏览不常驻分类树')
    await sortBooks('书名')
    const cards=page.locator('.books-grid [data-book],.shelf-list [data-book]')
    const initial=await cards.first().getAttribute('data-book')
    const trial=async target=>target.evaluate(async el=>{
      const t=performance.now()
      el.click()
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
      return Math.round(performance.now()-t)
    })
    const clear=[],reverse=[]
    for(let i=0;i<5;i++){
      await page.getByLabel('搜索书架').fill(books[0].title)
      await expectBooks(1)
      clear.push(await trial(study.getByRole('button',{name:'清空搜索',exact:true})))
      await expectBooks(2001)
      await study.getByRole('button',{name:'排序',exact:true}).click()
      reverse.push(await trial(menu.getByRole('button',{name:i%2?'切换为升序':'切换为降序',exact:true})))
      assert.equal((await cards.first().getAttribute('data-book'))===initial,i%2===1)
    }
    console.log('SHELF 2001 clear and reverse ms',clear,reverse)
    const counts=[]
    for(const mode of ['宫格','列表','表格','纯封面']){
      await click('视图')
      await click('切换'+mode)
      await cards.first().waitFor()
      const entry=mode==='表格'?cards.first():cards.first().locator('.books-cover')
      counts.push(await cards.count())
      assert(counts.at(-1)>0&&counts.at(-1)<100)
      await entry.press('End')
      await page.waitForFunction(id=>document.activeElement?.closest('[data-book]')?.dataset.book===id,initial)
      assert(await cards.last().evaluate(el=>el.getBoundingClientRect().bottom<=el.closest('.books-grid,.shelf-list').getBoundingClientRect().bottom+2))
      if(mode==='纯封面'){
        assert.equal(await page.locator('.shelf-source-chip').count(),0,'全本地书架不重复标注本地')
        assert(await cards.last().evaluate(row=>{
          const cover=row.querySelector('.books-cover'),caption=row.querySelector('.shelf-cover-caption')
          return getComputedStyle(caption).opacity==='1'&&caption.innerText===cover.title&&
            cover.querySelector('svg.diagram').getBoundingClientRect().width>=cover.clientWidth-1
        }),'键盘定位后应看见原尺寸封面和书名')
      }
      await page.keyboard.press('Home')
      await page.waitForFunction(()=>document.activeElement?.closest('[data-book]')===document.querySelector('[data-book]'))
    }
    console.log('SHELF mounted',counts)
    await click('视图')
    await click('切换宫格')
    // 只看目录不写入阅读进度。关闭抽屉后焦点仍在原书，键盘可以继续浏览。
    const first=cards.first(),titleTrigger=first.locator('.shelf-detail-trigger')
    const bookPath=origin+'/api/books/'+await first.getAttribute('data-book')
    const snapshot=await (await page.request.get(bookPath)).json()
    await titleTrigger.press('Enter')
    const detail=page.locator('dialog.shelf-detail[open]')
    await detail.getByRole('button',{name:'目录',exact:true}).click()
    const lookup=detail.locator('.detail-search input'),chapter=detail.locator('.detail-chapter')
    await chapter.first().waitFor()
    await lookup.fill('不存在的章节名')
    await detail.getByText(/没有匹配的章节/).waitFor()
    await lookup.fill('1')
    await chapter.first().waitFor()
    assert.equal((await chapter.first().locator('.chapter-name').innerText()).trim(),snapshot.chapters[0].title)
    await lookup.press('Escape')
    assert.equal(await lookup.inputValue(),'')
    await page.keyboard.press('Escape')
    await detail.waitFor({state:'hidden'})
    assert(await titleTrigger.evaluate(el=>el===document.activeElement))
    assert.equal(await page.locator('.book-reader').count(),0)
    const afterDetail=await (await page.request.get(bookPath)).json()
    assert.deepEqual(afterDetail.state,snapshot.state)
    assert.equal(afterDetail.last_opened_at,snapshot.last_opened_at)
    const more=study.getByRole('button',{name:'更多操作',exact:true})
    const firstBox=await first.boundingBox()
    await click('整理书架')
    await study.getByRole('button',{name:'完成整理',exact:true}).waitFor()
    assert(!await folderPanel.isVisible(),'开始整理不应自行展开分类或挪动书卡')
    assert.deepEqual(await first.boundingBox(),firstBox)
    for(const [scope,count] of [['在读',0],['想读',2001],['收藏',0],['已读',0],['全部',2001]]){
      await more.click()
      const button=menu.getByRole('button',{name:scope,exact:true})
      await button.click()
      await menu.waitFor({state:'hidden'})
      await expectBooks(count)
      await more.click()
      assert.equal(await button.getAttribute('aria-pressed'),'true')
      await page.keyboard.press('Escape')
      await menu.waitFor({state:'hidden'})
    }
    await click('分类与分组')
    await folderPanel.waitFor({state:'visible'})
    await cards.first().locator('.books-cover').click()
    await page.keyboard.press('End')
    await cards.last().locator('.books-cover').click({modifiers:['Shift']})
    const bar=page.locator('.books-batch-toolbar')
    await bar.filter({hasText:'已选 2001 本'}).waitFor()
    await click('取消全选')
    await click('全选结果')
    await bar.filter({hasText:'已选 2001 本'}).waitFor()
    await cards.first().locator('.books-cover').dragTo(page.locator('.library-nav .books-category').filter({hasText:'临时分拣'}).first())
    const drag=page.getByRole('dialog',{name:'移动到分类'})
    await drag.waitFor()
    assert.match(await drag.innerText(),/已选择 2001 本书/)
    await drag.getByRole('button',{name:'取消'}).click()
    await bar.getByRole('button',{name:'阅读状态'}).click()
    await option('阅读状态','在读')
    const dialog=page.locator('dialog.shelf-assign')
    assert.match(await dialog.innerText(),/分 2 批处理/)
    const busyLabels=[]
    await page.route('**/api/books/organize',async route=>{
      busyLabels.push(await dialog.locator('footer .primary').evaluate(el=>[el.disabled,el.ariaBusy,el.textContent.trim()]))
      const bookIds=route.request().postDataJSON().book_ids
      assert(bookIds.every(id=>ids.has(id)))
      sent.push(bookIds)
      if(sent.length===2)return route.fulfill({status:503,json:{detail:'模拟本批未能保存'}})
      return route.continue()
    })
    await click('确认第 1 批')
    await dialog.getByText(/已处理 2000 本，剩余 1 本待确认/).waitFor()
    assert.equal(await statusCount(),2000)
    await click('确认第 2 批')
    await dialog.getByRole('alert').waitFor()
    assert.equal(await statusCount(),2000)
    await click('重新核对并重试本批')
    await dialog.waitFor({state:'hidden'})
    assert.equal(await statusCount(),2001)
    await page.locator('.shelf-notice').filter({hasText:'已设为「在读」'}).waitFor()
    assert.deepEqual(busyLabels,Array(3).fill([true,'true','处理中…']))
    assert.deepEqual(sent.map(values=>values.length),[2000,1,1])
    assert.deepEqual(sent[1],sent[2])
    assert.equal(new Set([...sent[0],...sent[1]]).size,2001)
    await click('撤销第 2 批 1 本')
    await page.locator('.shelf-notice').filter({hasText:'已撤销第 2 批'}).waitFor()
    assert.equal(await statusCount(),2000)
    // 模拟服务端限额临时降低，禁止将选择数组或原始校验文本展开到界面。
    await page.route('**/api/books/organize',route=>route.fulfill({status:422,json:{detail:[{
      type:'too_long',loc:['body','book_ids'],ctx:{max_length:1999},input:route.request().postDataJSON().book_ids
    }]}}),{times:1})
    await bar.getByRole('button',{name:'阅读状态'}).click()
    await option('阅读状态','已读')
    await click('确认第 1 批')
    const limited=await dialog.getByRole('alert').innerText()
    assert(limited.includes('1999')&&limited.includes('2000')&&limited.length<80)
    await click('停止整理')
    await dialog.waitFor({state:'hidden'})
    await page.keyboard.press('Escape')
    await bar.waitFor({state:'hidden'})
    assert(await folderPanel.isVisible(),'退出整理要保留先前手动展开的分类')
    await page.keyboard.press('Escape')
    await folderPanel.waitFor({state:'hidden'})
    await page.locator('.books-grid').evaluate(el=>{el.scrollTop=el.scrollHeight*.53})
    // 等 scroll 事件提交新窗口，不能把上一屏尚未卸下的缓冲行当成当前第一本。
    await page.waitForFunction(()=>{
      const panel=document.querySelector('.books-grid')
      const before=parseFloat(getComputedStyle(panel,'::before').height)
      return before>panel.scrollHeight*.48&&before<panel.scrollHeight*.55
    })
    const middle=await cards.evaluateAll(rows=>{
      const viewport=rows[0].parentElement.getBoundingClientRect()
      return rows.find(row=>row.getBoundingClientRect().bottom>viewport.top+64)?.dataset.book
    })
    assert(middle)
    for(const [name,view] of [['列表','rows'],['表格','table'],['纯封面','cover'],['宫格','grid']]){
      await click('视图')
      await click('切换'+name)
      await page.waitForFunction(({id,view})=>{
        const gallery=document.querySelector(view==='table'?'.shelf-list':'.books-grid[data-view="'+view+'"]')
        const item=gallery?.querySelector('[data-book="'+CSS.escape(id)+'"]')
        if(!gallery||!item)return false
        const bounds=gallery.getBoundingClientRect(),box=item.getBoundingClientRect()
        const header=gallery.querySelector('thead th')?.getBoundingClientRect().bottom||bounds.top
        return box.bottom>header+12&&box.top<bounds.bottom-12
      },{id:middle,view})
    }
    await page.setViewportSize({width:831,height:720})
    await page.locator('[data-book="'+middle+'"] .books-cover').first().click()
    await page.locator('.book-chapter').first().waitFor()
    await page.mouse.move(480,5)
    await click('返回书架')
    await page.locator('[data-book="'+middle+'"].shelf-just-read').waitFor()
    await page.setViewportSize({width:1280,height:720})
    await cards.first().locator('.books-cover').press('Home')
    await page.waitForFunction(()=>document.activeElement?.closest('[data-book]')===document.querySelector('[data-book]'))
    // 最近阅读会把刚打开的书排到首位。返回时保留同屏邻书与像素位置，主动定位才跳到第一本。
    await sortBooks('最近阅读')
    const grid=page.locator('.books-grid[data-view=grid]')
    await grid.evaluate(panel=>{
      const row=panel.querySelector('[data-book]')
      const stride=row.getBoundingClientRect().height+parseFloat(getComputedStyle(panel).rowGap)
      panel.scrollTop=Math.floor(panel.scrollHeight*.42/stride)*stride
    })
    await page.waitForFunction(()=>{
      const panel=document.querySelector('.books-grid')
      return parseFloat(getComputedStyle(panel,'::before').height)>panel.scrollHeight*.36
    })
    const sample=await grid.evaluate(panel=>{
      const area=panel.getBoundingClientRect()
      const rows=Array.from(panel.querySelectorAll('[data-book]')).filter(row=>{
        const box=row.getBoundingClientRect()
        return box.top>=area.top&&box.bottom<=area.bottom
      })
      return {anchor:rows[0].dataset.book,offset:rows[0].getBoundingClientRect().top-area.top,opened:rows[1].dataset.book}
    })
    const openedResponse=page.waitForResponse(response=>response.url()===origin+'/api/books/'+sample.opened+'/open')
    await grid.locator('[data-book="'+sample.opened+'"] .books-cover').press('Enter')
    assert((await openedResponse).ok())
    await page.mouse.move(480,5)
    await page.getByRole('button',{name:'返回书架',exact:true}).first().press('Enter')
    await page.waitForFunction(({anchor,offset})=>{
      const panel=document.querySelector('.books-grid')
      const row=panel?.querySelector('[data-book="'+CSS.escape(anchor)+'"]')
      return row&&panel.scrollTop>panel.scrollHeight*.36&&Math.abs(row.getBoundingClientRect().top-panel.getBoundingClientRect().top-offset)<3
    },sample)
    const locate=menu.getByRole('button',{name:'定位上本书',exact:true})
    const checkReturnFocus=async action=>{
      const focused=await page.waitForFunction(()=>document.activeElement?.matches('.study-bar [aria-label="更多操作"]'),null,{timeout:1500}).then(()=>true,()=>false)
      if(!focused)problems.push(action+'返回后未聚焦定位入口')
    }
    await checkReturnFocus('最近阅读')
    await more.press('Enter')
    await locate.press('Enter')
    await grid.locator('[data-book="'+sample.opened+'"].shelf-just-read').waitFor()
    assert.equal(await cards.first().getAttribute('data-book'),sample.opened)
    await sortBooks('书名')
    // 排序框已经收起，Ctrl+K 可从首屏查阅远处图书，返回不应擅自跳到检索结果。
    await grid.evaluate(panel=>{panel.scrollTop=0})
    await page.keyboard.press('Control+k')
    await search.fill('海边随笔1000')
    await page.getByRole('option').filter({hasText:'海边随笔1000'}).waitFor()
    await search.press('Enter')
    await page.locator('.book-chapter').first().waitFor()
    await page.mouse.move(480,5)
    await click('返回书架')
    await checkReturnFocus('全库搜索')
    assert.equal(await grid.evaluate(panel=>panel.scrollTop),0)
    await page.keyboard.press('Control+k')
    await search.waitFor()
    assert.equal(await search.inputValue(),'海边随笔1000')
    await search.press('Escape')
    await more.click()
    await locate.click()
    await grid.locator('.shelf-just-read').filter({hasText:'海边随笔1000'}).waitFor()
    assert(await grid.evaluate(panel=>panel.scrollTop>panel.scrollHeight*.4))
    // 以下只替换浏览器中的列表响应，不把模拟进度、来源或书名写入样本库。
    const title='天光集',site='山海书院'
    const local=[
      {...books[0],title,format:'pdf',status:'reading',progress:100,chapter_count:1,state:{...books[0].state,page:1}},
      {...books[1],title:'海边的手稿 · Paper Boat 03 '.repeat(7),author:'佚名'.repeat(35),progress:99.99,
        status:'reading',last_opened_at:'2026-12-20T12:00:00',current_title:'归航'},
      {...books[2],title:'夜航',cover_url:'/api/test-missing-cover'}
    ]
    const remote={...books[3],id:'web-shelf-test',source_id:'ui-source',source_name:site,format:'web',
      title,current_title:'旧版章节'.repeat(60),current_missing:true,last_opened_at:'2026-12-20T12:00:00'}
    await page.route('**/api/books',route=>route.fulfill({json:{items:local}}))
    await page.route('**/api/online-books',route=>route.fulfill({json:{items:[remote]}}))
    // 只核对打开了哪个界面。模拟网书止于本地拦截的详情请求，不读取远端正文。
    await page.route('**/api/online-books/'+remote.id,route=>route.fulfill({status:404,json:{detail:'模拟网书不含正文'}}))
    await page.route('**/api/test-missing-cover',route=>route.fulfill({status:404,body:''}))
    await click('设置')
    await click('返回')
    await expectBooks(4)
    await page.setViewportSize({width:830,height:580})
    const row=b=>page.locator('[data-book="'+b.id+'"]')
    await click('视图')
    await click('切换宫格')
    assert.equal(await row(local[0]).locator('.books-item-meta span:last-child').innerText(),'末页')
    assert.equal(await row(local[1]).locator('.books-item-meta span:last-child').innerText(),'>99.9%')
    assert.equal(await row(local[1]).locator('.books-item-meta span:last-child').getAttribute('title'),'归航 · 阅读进度 >99.9%')
    await row(local[2]).scrollIntoViewIfNeeded()
    await row(local[2]).locator('svg.diagram').waitFor()
    const shelfSearch=page.getByLabel('搜索书架'),organize=page.getByRole('button',{name:'整理书架',exact:true})
    await shelfSearch.fill(site)
    await expectBooks(1)
    assert(await organize.isDisabled(),'只有网书时不进入本地批量整理')
    await shelfSearch.fill('不存在的书名')
    await expectBooks(0)
    assert(await organize.isDisabled())
    await page.locator('.shelf-no-results').getByRole('button',{name:'清空搜索'}).click()
    if(!await shelfSearch.evaluate(el=>el===document.activeElement))problems.push('清空无结果搜索后未回焦书架搜索框')
    assert(await organize.isEnabled())
    await click('视图')
    await click('切换纯封面')
    assert.match(await row(local[0]).locator('.shelf-source-chip').innerText(),/本地.*PDF/)
    assert.equal(await row(local[1]).locator('.shelf-source-chip').count(),0,'混排时普通本地书也无需遮住封面')
    assert((await row(remote).locator('.shelf-source-chip').innerText()).includes(site))
    await click('视图')
    await click('切换列表')
    assert(await cards.evaluateAll(rows=>{
      const heights=rows.map(row=>row.getBoundingClientRect().height)
      return Math.max(...heights)-Math.min(...heights)<1&&rows.every(row=>row.scrollWidth<=row.clientWidth+1)
    }),'不同长度的书名和历史章节应保持等高且不挤出列表')
    await click('视图')
    await click('切换表格')
    assert(await page.locator('.shelf-list').evaluate(list=>list.scrollWidth<=list.clientWidth+1))
    assert(await row(remote).locator('td:last-child button').isVisible())
    const remoteName=row(remote).locator('td:nth-child(2)')
    for(const fromLocal of [false,true]){
      if(fromLocal)await row(local[0]).locator('td:nth-child(2)').click()
      await remoteName.click()
      assert(await row(remote).evaluate(el=>el===document.activeElement),'网书单击定位，不打开详情或阅读器')
      assert.equal(await page.locator('.books-batch-toolbar').count(),0)
    }
    for(const action of ['double','enter']){
      if(action==='double')await remoteName.dblclick()
      else await row(remote).press('Enter')
      await page.locator('.book-reader .books-alert').waitFor()
      await page.mouse.move(480,5)
      await click('返回书架')
      await expectBooks(4)
    }
    await click('整理书架')
    await page.locator('.shelf-mixed-hint').filter({hasText:'网络 1 本单独管理'}).waitFor()
    await row(local[0]).locator('td:nth-child(2)').click()
    await bar.filter({hasText:'已选 1 本'}).waitFor()
    await remoteName.click()
    await page.locator('.shelf-notice').filter({hasText:'网络书籍需单独管理'}).waitFor()
    assert.equal(await page.locator('dialog.novel-detail[open]').count(),0)
    assert.match(await bar.innerText(),/已选 1 本/)
    await row(remote).locator('.shelf-web-details').click()
    await page.locator('dialog.novel-detail[open]').waitFor()
    await click('关闭书籍详情')
    await click('完成整理')
    await page.locator('.shelf-filter>button').click()
    const sheet=page.locator('.filter-sheet:popover-open')
    await sheet.getByRole('tab',{name:'来源',exact:true}).click()
    for(const name of ['本地图书',site])await sheet.getByRole('checkbox',{name,exact:true}).click()
    await click('完成筛选')
    await click('分类与分组')
    await folderPanel.waitFor({state:'visible'})
    assert.equal(await page.locator('.shelf-sources [aria-pressed=true]').count(),2)
    remote.removed=true
    await click('设置')
    await click('返回')
    await expectBooks(3)
    assert(await folderPanel.isVisible(),'从设置返回后应保留展开的分类面板')
    await page.locator('.library-nav .books-category').filter({hasText:'回收站'}).click()
    assert(await page.getByRole('button',{name:'批量选择',exact:true}).isDisabled())
    await remoteName.click()
    await page.locator('dialog.novel-detail[open]').waitFor()
    await click('关闭书籍详情')
    assert.equal(await page.locator('.book-reader').count(),0)
    assert.deepEqual(problems,[])
    console.log('SHELF selected 2001, changed 2000, failed 1, retried 1, undone 1, verified 2000')
  }finally{
    await browser.close()
  }
}
test().catch(e=>{console.error(e);process.exitCode=1})
