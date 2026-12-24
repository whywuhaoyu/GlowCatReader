// 在候选前端上使用受控响应。所有 API 均为内存样本，禁止访问阅读站点。
const {chromium} = require('playwright-core')
const assert = require('node:assert/strict')
const origin = process.argv[2]
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
const generation='ad8403ff-6c83-403c-807d-a2f7ef802c27'
const sources=['甲站','乙站'].map((name,i)=>({
  id:'site-'+i,name,host:'site'+i+'.example.org',url:'https://site'+i+'.example.org/',
  enabled:true,kind:'legado',builtin:false,allow_download:true,exportable:true
}))
const chapter=(index,title,missing=false,downloaded=false)=>({index,title,id:'chapter-'+index,missing,downloaded})
const book={
  id:'web-main',source_id:'site-0',source_name:'甲站',source_enabled:true,source_builtin:true,allow_download:false,
  title:'样书',author:'作者甲',format:'web',category_id:null,group_ids:[],status:'reading',sha256:'a'.repeat(64),
  updated_at:'2026-12-10T10:00:00Z',created_at:'2026-12-10T10:00:00Z',last_opened_at:'2026-12-10T10:00:00Z',
  state:{chapter:0,offset:0,page:1,zoom:1,scroll:0,updated_at:'2026-12-10T10:00:00Z'},chapter_count:1,progress:0,
  current_title:'故里',catalog_id:'1'.repeat(64),latest:'故里',duration_seconds:5,downloaded:1,follow:true,fresh:0,
  chapters:[chapter(0,'故里'),chapter(1,'旧章',true),chapter(2,'存档',true,true)],
  annotations:[{chapter:1,quote:'旧章摘录',body:'旧章笔记',id:'note-1',offset:0}],bookmarks:[]
}
const other={...book,id:'web-other',source_id:'site-1',source_name:'乙站',current_title:'潮汐',removed:true,
  chapter_count:4,chapters:['见山','故里','潮汐','故里'].map((s,i)=>chapter(i,s)),
  state:{...book.state,chapter:2,offset:2}}
async function test(){
  const browser=await chromium.launch({channel:'msedge',headless:true})
  try{
    const page=await browser.newPage({viewport:{width:1280,height:800},locale:'zh-CN',serviceWorkers:'block'})
    const problems=[],calls=[],searches=[],tests=[]
    const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms))
    let downloads=0,checking=0,checks=0,active=0,peak=0,comicChecks=0,bookReads=0
    let firstChapter='测试正文'
    page.setDefaultTimeout(5500)
    page.on('pageerror',e=>problems.push(e.message))
    await page.route('**/*',async route=>{
      const u=new URL(route.request().url())
      if(u.origin!==origin){problems.push('出现意外外部请求');return route.abort()}
      if(!u.pathname.startsWith('/api/'))return route.continue()
      const path=u.pathname.slice(4)
      const body=route.request().postDataJSON()
      calls.push(path)
      const send=(json,status=200)=>route.fulfill({status,json}).catch(()=>{})
      if(path==='/bootstrap')return send({generation,data_root:'C:\\IsolatedSample'})
      if(path==='/preferences')return send({generation,items:{},invalid:[],restored:false})
      if(['/books','/books/trash','/books/groups','/books/fonts'].includes(path))return send({items:[]})
      if(path==='/books/settings')return send({settings:{},global_settings:{}})
      if(path==='/books/categories'||path==='/workbench/writing/projects')return send([])
      if(path==='/comics')return send({items:[],folders:{category:[],group_name:[]}})
      if(path==='/online-books'){
        if(checking===2){checking=0;return send({detail:'无法刷新'},503)}
        return send({items:[book,other],scheduled:false})
      }
      if(path==='/online-books/web-main')return send(book)
      if(path==='/online-books/web-other')return send(other)
      if(path==='/online-books/web-other/visibility'){other.removed=false;return send({ok:true})}
      if(path==='/online-books/updates/check'){
        checks++;await delay(180)
        if(checks===1)return send({detail:'当前检查被拒绝'},400)
        checking=2;return send({added:1,errors:['乙站 · 目录错误']})
      }
      if(path==='/online-books/downloads'){
        downloads++;active++;peak=Math.max(active,peak)
        if(downloads===2)await delay(1750)
        active--
        return downloads===1?send({detail:'队列暂不可用'},503):send([])
      }
      if(path.includes('/chapters/')){
        const i=Number(path.split('/').at(-1)),target=path.includes('web-main')?book:other
        bookReads++
        const text=target===book&&i===0?firstChapter:'测试正文'
        return send({id:target.chapters[i].id,index:i,title:target.chapters[i].title,html:'<p>'+text+'</p>',text})
      }
      if(path.endsWith('/open')||path.endsWith('/state'))return send({ok:true})
      if(path.endsWith('/finish')){
        assert.equal(body.catalog_id,book.catalog_id)
        book.catalog_id='2'.repeat(64)
        book.chapters.splice(1,0,{...chapter(1,'更新章'),id:'new'})
        book.chapters.forEach((ch,i)=>{ch.index=i})
        book.chapter_count=2
        return send({detail:{code:'catalog_changed',message:'目录已变化'}},409)
      }
      if(path==='/novel-sources'||path==='/comics/sources/rules')return send(sources)
      if(path==='/novel-sources/search'){
        searches.push(body)
        const target=body.source==='site-0'?book:other
        return send([{source:body.source,source_name:target.source_name,title:book.title,author:book.author,
          url:body.source,book_id:target.id,removed:!!target.removed}])
      }
      if(path.endsWith('/rules/preview'))return send([0,1].map(index=>({index,name:'示例'+index,rule:{name:'规则'+index,url:'https://source'+index+'.example.org'},error:''})))
      if(path.endsWith('/rules/test')||path.endsWith('/rules/try')){
        tests.push(body.query);await delay(200);return send({level:'readable',stage:'完成',error:''})
      }
      if(path==='/comics/sources/search')return send({items:[]})
      if(path==='/comics/sources/check-rule'){
        comicChecks++
        return comicChecks===1?send({message:'本轮命中 1 项'}):send({detail:'本轮失败'},400)
      }
      problems.push('未覆盖接口 '+path)
      return send({detail:'未覆盖'},400)
    })
    const button=(name,root=page)=>root.getByRole('button',{name,exact:typeof name==='string'}).first()
    const click=(name,root)=>button(name,root).click()
    const field=name=>page.getByLabel(name,{exact:true}).first()
    const text=s=>page.getByText(s,{exact:false}).first().waitFor()
    const nav=n=>click(n,page.locator('.nav-rail'))
    const novel=n=>click(n,page.locator('.novel-nav'))
    const comic=n=>click(n,page.locator('.cm-top'))
    await page.goto(origin)
    await nav('书架');await novel('书源管理');await click('批量导入');await click('粘贴文本')
    const editor=field('规则 JSON')
    await editor.fill('[{},{}]')
    for(const key of ['Control+1','Control+Alt+1','Control+Shift+1'])await editor.press(key)
    await editor.dispatchEvent('keydown',{ctrlKey:true,key:'1',isComposing:true})
    assert.equal(await editor.inputValue(),'[{},{}]')
    await nav('最近');await click('留在此处')
    assert(await editor.evaluate(el=>el===document.activeElement))
    await click('读取规则');await text('示例1')
    const selection=page.locator('.rule-results tbody input:checked')
    assert.equal(await selection.count(),2)
    await click('粘贴文本');await button('粘贴文本').press('Enter')
    await click('网址导入');await click('留在此处')
    assert.equal(await selection.count(),2)
    await field('检测关键词').fill('  城  ')
    await click('检测选中项')
    assert(await field('检测关键词').isDisabled())
    await text('检测结束')
    assert.deepEqual(tests,['城','城'])
    await editor.fill('[{}]');await text('输入已修改')
    assert(await button('导入选中项').isDisabled())
    await click('网址导入');await text('下载并读取规则')
    await click('返回管理');await click('放弃并离开')
    await field('选择 甲站').check();await field('选择 乙站').check()
    await field('搜索来源或域名').fill('甲站')
    await text('其中 1 项不在当前列表')
    await click('检测选中项');await click('取消')
    assert.equal(tests.length,2)
    await click('检测选中项');await click(/仅操作当前可见项/)
    await text('本轮 1 个来源')
    assert.deepEqual(tests,['城','城',''])
    await click('停用',page.locator('.source-manager tbody'))
    await text('将取消 1 本书的追更');await click('取消')
    assert(!calls.includes('/novel-sources/rules/change'))
    console.log('BENCH 048 049 067 080 087 105 passed')
    await novel('发现小说');await field('搜索网络小说').fill('甲')
    await click('搜索',page.locator('.novels'));await click(/2 个来源/)
    await text('回收站 · 查看')
    await click('回收站 · 查看');await click('恢复到书架');await click('关闭书籍详情')
    assert.equal(await page.getByRole('button',{name:'已入架 · 查看'}).count(),2)
    await field('搜索网络小说').fill('乙');await click('搜索新关键词');await text('2 个来源')
    assert(searches.every(s=>s.page===1))
    await click('下一页');await text('第 2 页')
    assert(searches.slice(-2).every(s=>s.page===2&&s.query==='乙'))
    await novel('我的追更');await click('检查追更')
    await text('当前检查被拒绝')
    assert.equal(await page.getByText('正在检查目录…').count(),0)
    await click('检查追更');await text('列表刷新失败');await text('乙站 · 目录错误')
    await click('仅刷新列表');await page.getByText('仅刷新列表').waitFor({state:'hidden'})
    assert.equal(checks,2)
    await novel('下载管理');await text('队列暂不可用')
    assert.equal(await page.getByText('暂无下载任务').count(),0)
    await click('刷新');await text('暂无下载任务');await delay(1900)
    assert(downloads>=3&&peak===1)
    await novel('我的追更')
    const count=downloads
    await delay(1750);assert.equal(downloads,count)
    console.log('BENCH 071 078 083 084 passed')
    await click('目录');await text('此内置书源仅支持在线阅读。');await text('旧章笔记')
    await click('查看其他来源');await click('已入架 · 查看');await click('换源续读')
    await text('请选择续读位置');await click('沿用原书位置');await text('新来源有 2 个同名章节')
    await field('查找章节').fill('故里')
    await text('目录第 2 项，前一章 见山');await text('目录第 4 项，前一章 潮汐')
    assert.equal(bookReads,0)
    await click('关闭书籍详情')
    await novel('我的追更');await click('继续阅读')
    await page.locator('.book-chapter').waitFor()
    const {checkPageEdge,rejectBrokenEdges}=require('./reader_edge.cjs')
    const cdp=await page.context().newCDPSession(page)
    for(const theme of ['浅色','黑夜']){
      if(theme==='黑夜'){
        await page.mouse.move(525,4);await click('排版');await click('黑夜');await click('收起排版')
      }
      for(const dpr of [1,1.25,1.5]){
        await cdp.send('Emulation.setDeviceMetricsOverride',{width:1280,height:800,deviceScaleFactor:dpr,mobile:false})
        const options={engine:'Edge headless',theme}
        const edge=await checkPageEdge(page,options)
        assert.equal(edge.dpr,dpr)
        await rejectBrokenEdges(page,options)
      }
    }
    await cdp.send('Emulation.clearDeviceMetricsOverride')
    await page.mouse.move(525,4);await click('排版')
    const shadow=page.getByRole('checkbox',{name:'书页阴影'})
    await shadow.uncheck()
    await checkPageEdge(page,{engine:'Edge headless',theme:'黑夜',shadow:false})
    await shadow.check();await click('收起排版')
    console.log('BENCH 112 scale checks passed')
    await page.mouse.move(525,4);await click('标为已读');await click('确认读完')
    await text('目录已更新');await text('更新章')
    assert.equal(bookReads,1)
    await page.mouse.move(525,4);await click('返回书架')
    console.log('BENCH 016 046 060 086 107 passed')
    // 在另一章查阅时原站删改了正文。返回时先匹配原句，不能用查阅历史再覆盖校正过的位置。
    await page.locator('.book-reader').waitFor({state:'hidden'})
    firstChapter='甲'.repeat(540)+'旧城里，船只靠岸了。夕阳越过十二级台阶，落在孩子的手边。'+'乙'.repeat(180)
    book.state.offset=550
    await page.reload();await nav('书架');await novel('我的追更');await click('继续阅读')
    const paper=page.locator('.book-paper')
    await text('旧城里')
    for(const expected of [50,0]){
      await page.mouse.move(450,4);await click('目录',page.locator('.book-reader-toolbar'))
      await page.locator('.book-chapter-list button').filter({hasText:'更新章'}).click()
      await paper.getByText('测试正文').waitFor()
      if(await button('收起书籍导航').isVisible())await click('收起书籍导航')
      firstChapter=expected?firstChapter.slice(500):'原句已删去。'
      const saved=page.waitForRequest(r=>r.url().endsWith('/web-main/state')&&r.postDataJSON().chapter===0)
      await paper.focus();await page.keyboard.press('Alt+ArrowLeft')
      assert.equal((await saved).postDataJSON().offset,expected)
      assert(!await page.evaluate(()=>Object.entries(localStorage).some(([k,v])=>k.startsWith('inkdesk.reader.return.')&&v.includes('旧城里'))))
    }
    await page.mouse.move(525,4);await click('返回书架')
    console.log('网络小说原句回跳及越界恢复通过')
    await nav('漫画');await comic('发现漫画');await click('已启用来源')
    await field('筛选已启用来源').fill('site0.example.org');await click('筛选已启用来源')
    assert.equal(await page.locator('.source-row').count(),1)
    assert(!calls.includes('/comics/sources/search'))
    await click('官方阅读')
    for(const [label,value] of [['地区','日漫'],['语言','日文']]){
      await page.getByRole('combobox',{name:label}).click()
      await page.getByRole('option',{name:value,exact:true}).click()
    }
    await click('添加平台');await field('平台名称').fill('测试漫画');await field('官网域名').fill('sample.example.org')
    await click('添加平台',page.locator('dialog[open]'))
    await text('已添加到我的平台');await text('测试漫画')
    await comic('漫画源管理');await click('添加来源')
    const popup=page.locator('[aria-label="漫画网络设置"]')
    await popup.getByRole('combobox',{name:'来源类型'}).click()
    await page.getByRole('option',{name:'自定义站点'}).click()
    await popup.getByLabel('名称',{exact:true}).fill('待测站')
    await popup.getByLabel('来源地址').fill('https://sample.example.org')
    await click('测试站点');await text('本轮命中 1 项')
    await popup.getByLabel('额外图片域名').fill('cdn.example.org')
    assert.equal(await page.getByText('本轮命中 1 项').count(),0)
    await click('测试站点');await text('本轮失败')
    await click('2 搜索')
    const search=popup.getByLabel(/搜索地址/)
    await search.fill('/html?q={query}');await click('1 站点');await click('JSON 接口')
    await click('2 搜索');await search.fill('/json?key={query}');await click('1 站点')
    await click('HTML 网页');await click('HTML 网页');await click('2 搜索')
    assert.equal(await search.inputValue(),'/html?q={query}')
    await click('1 站点');await click('JSON 接口');await click('2 搜索')
    assert.equal(await search.inputValue(),'/json?key={query}')
    await click('取消',popup)
    assert.deepEqual(problems,[])
    console.log('BENCH 079 081 082 085 passed')
  }finally{await browser.close()}
}
test().catch(e=>{console.error(e);process.exitCode=1})
