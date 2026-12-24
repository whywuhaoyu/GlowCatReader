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
    page.on('console',m=>{if(/Failed to resolve component: ArrowRight/.test(m.text()))problems.push('图标未解析')})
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
    // 最近页单独覆盖长来源、首读、百分比和已读完，不改写导入的书籍。
    await page.route('**/api/books',route=>route.fulfill({json:{items:books.map((b,i)=>i<6?{
      ...b,last_opened_at:'2026-12-20T12:00:0'+(9-i),source_name:i===1?'很长的网络书籍来源用于检查省略':'',
      progress:i===2?50:0,status:i===3?'read':'want'
    }:b)}}),{times:1})
    await page.goto(origin)
    await page.locator('.ink-row-books .reading-label').first().waitFor()
    for(const width of [831,1020,1022,1160,1280]){
      await page.setViewportSize({width,height:720})
      assert(await page.locator('.ink-row-books .reading-label').evaluateAll(rows=>rows.length===5&&rows.every(row=>{
        const status=row.lastElementChild
        return getComputedStyle(status).whiteSpace==='nowrap'&&status.getBoundingClientRect().right<=row.getBoundingClientRect().right+1&&row.scrollWidth<=row.clientWidth+1
      })))
    }
    const labels=await page.locator('.ink-row-books').innerText()
    assert(labels.includes('已开始')&&labels.includes('已读 50%')&&labels.includes('已读完'))
    await click('设置')
    await page.getByLabel('窗口外观').selectOption('dark')
    const manage=page.getByRole('button',{name:'管理漫画',exact:true})
    await manage.waitFor()
    assert.equal(await manage.locator('svg[aria-hidden=true]').count(),1)
    await manage.press('Enter')
    await page.locator('.cm-main').waitFor()
    const {generation}=await (await page.request.get(origin+'/api/bootstrap')).json()
    const created=await page.request.post(origin+'/api/books/categories',{data:{generation,name:'临时分拣'}})
    assert(created.ok())
    await click('书架')
    const result=page.locator('.shelf-total')
    await result.filter({hasText:'2001 本'}).waitFor()
    await option('书籍排序','书名')
    const cards=page.locator('.books-grid [data-book],.shelf-list [data-book]')
    const initial=await cards.first().getAttribute('data-book')
    const trial=async selector=>page.locator(selector).evaluate(async el=>{
      const t=performance.now()
      el.click()
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
      return Math.round(performance.now()-t)
    })
    const clear=[],reverse=[]
    for(let i=0;i<5;i++){
      await page.getByLabel('搜索书架').fill(books[0].title)
      await result.filter({hasText:/^1 本$/}).waitFor()
      clear.push(await trial('[aria-label="清空搜索"]'))
      await result.filter({hasText:'2001 本'}).waitFor()
      reverse.push(await trial('[aria-label="反转排序"]'))
      assert.equal((await cards.first().getAttribute('data-book'))===initial,i%2===1)
    }
    console.log('SHELF 2001 clear and reverse ms',clear,reverse)
    const counts=[]
    for(const mode of ['宫格','列表','表格','纯封面']){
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
    await click('切换宫格')
    await click('整理书架')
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
    await page.route('**/api/books/organize',async route=>{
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
    await page.keyboard.press('Escape')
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
    await page.setViewportSize({width:831,height:720})
    await page.locator('[data-book="'+middle+'"] .books-cover').first().click()
    await page.locator('.book-chapter').first().waitFor()
    await page.mouse.move(480,5)
    await click('返回书架')
    await page.locator('[data-book="'+middle+'"].shelf-just-read').waitFor()
    await page.setViewportSize({width:1280,height:720})
    await cards.first().locator('.books-cover').press('Home')
    await page.waitForFunction(()=>document.activeElement?.closest('[data-book]')===document.querySelector('[data-book]'))
    // 以下只替换浏览器中的列表响应，不把模拟进度、来源或书名写入样本库。
    const title='天光集',site='山海书院'
    const local=[
      {...books[0],title,format:'pdf',status:'reading',progress:100,chapter_count:1,state:{...books[0].state,page:1}},
      {...books[1],title:'海边的手稿 · Paper Boat 03 '.repeat(7),author:'佚名'.repeat(35),progress:99.99},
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
    await click('书架')
    await result.filter({hasText:/^4 本$/}).waitFor()
    await page.setViewportSize({width:830,height:580})
    const row=b=>page.locator('[data-book="'+b.id+'"]')
    await click('切换宫格')
    assert.equal(await row(local[0]).locator('.books-item-meta span:last-child').innerText(),'末页')
    assert.equal(await row(local[1]).locator('.books-item-meta span:last-child').innerText(),'>99%')
    assert.equal(await row(local[1]).locator('.books-item-meta span:last-child').getAttribute('title'),'阅读进度 >99.9%')
    await row(local[2]).scrollIntoViewIfNeeded()
    await row(local[2]).locator('svg.diagram').waitFor()
    const shelfSearch=page.getByLabel('搜索书架'),organize=page.getByRole('button',{name:'整理书架',exact:true})
    await shelfSearch.fill(site)
    await result.filter({hasText:/^1 本$/}).waitFor()
    assert(await organize.isDisabled(),'只有网书时不进入本地批量整理')
    await shelfSearch.fill('不存在的书名')
    await result.filter({hasText:/^0 本$/}).waitFor()
    assert(await organize.isDisabled())
    await page.locator('.shelf-no-results').getByRole('button',{name:'清空搜索'}).click()
    assert(await shelfSearch.evaluate(el=>el===document.activeElement))
    assert(await organize.isEnabled())
    await click('切换纯封面')
    assert.match(await row(local[0]).locator('.shelf-source-chip').innerText(),/本地.*PDF/)
    assert.equal(await row(local[1]).locator('.shelf-source-chip').count(),0,'混排时普通本地书也无需遮住封面')
    assert((await row(remote).locator('.shelf-source-chip').innerText()).includes(site))
    await click('切换列表')
    assert(await cards.evaluateAll(rows=>{
      const heights=rows.map(row=>row.getBoundingClientRect().height)
      return Math.max(...heights)-Math.min(...heights)<1&&rows.every(row=>row.scrollWidth<=row.clientWidth+1)
    }),'不同长度的书名和历史章节应保持等高且不挤出列表')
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
      await result.filter({hasText:/^4 本$/}).waitFor()
    }
    await click('整理书架')
    await remoteName.click()
    await page.locator('dialog.novel-detail[open]').waitFor()
    await click('关闭书籍详情')
    await click('完成整理')
    await page.locator('.shelf-filter>button').click()
    const sheet=page.locator('.filter-sheet:popover-open')
    await sheet.getByRole('tab',{name:'来源',exact:true}).click()
    for(const name of ['本地图书',site])await sheet.getByRole('checkbox',{name,exact:true}).click()
    await click('完成筛选')
    assert.equal(await page.locator('.shelf-sources [aria-pressed=true]').count(),2)
    remote.removed=true
    await click('设置')
    await click('书架')
    await result.filter({hasText:/^3 本$/}).waitFor()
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
