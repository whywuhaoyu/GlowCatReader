// 在候选前端上使用受控响应。所有 API 均为内存样本，禁止访问阅读站点。
const {chromium} = require('playwright-core')
const assert = require('node:assert/strict')
const origin = process.argv[2]
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
const generation='ad8403ff-6c83-403c-807d-a2f7ef802c27'
const sources=['甲站','乙站'].map((name,i)=>({
  id:'site-'+i,name,host:'site'+i+'.example.org',url:'https://site'+i+'.example.org/',
  enabled:true,kind:'legado',paged:true,rating:'general',language:'简体中文',discovery:'search',builtin:false,allow_download:true,exportable:true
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
  chapter_count:4,progress:50,chapters:['见山','故里','潮汐','故里'].map((s,i)=>chapter(i,s,false,i===2)),
  state:{...book.state,chapter:2,offset:2}}
// 用成品手机页和受控接收端验证批量发送。测试不开放局域网端口，也不使用真实配对信息。
async function checkPhoneQueue(browser){
  const phone=await browser.newPage({isMobile:true,hasTouch:true,viewport:{width:320,height:620},locale:'zh-CN'})
  const sent=[],problems=[]
  let busy=true,checks=0
  phone.on('pageerror',e=>problems.push(e.name))
  await phone.route('**/*',route=>{
    const u=new URL(route.request().url())
    if(u.origin!==origin){problems.push('手机页意外联网');return route.abort()}
    if(u.pathname==='/pair')return route.fulfill({json:{key:require('node:crypto').randomUUID()}})
    if(u.pathname==='/check'){
      checks++
      return route.fulfill({json:{ok:true,busy}})
    }
    if(u.pathname==='/send'){
      sent.push(decodeURIComponent(route.request().headers()['x-book-name']))
      return route.fulfill({status:busy?409:200,json:{message:busy?'上一份文件还在处理':'已入架'}})
    }
    if(u.pathname==='/send.html'||u.pathname==='/sender.js')return route.continue()
    return route.fulfill({status:404})
  })
  await phone.goto(origin+'/send.html')
  await phone.locator('#code').fill('0'.repeat(8))
  await phone.locator('#pair button').click()
  await phone.locator('#choose').waitFor()
  assert(await phone.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  await phone.locator('#files').setInputFiles(['甲.txt','乙.txt','丙.txt'].map(name=>({name,mimeType:'text/plain',buffer:Buffer.from('第一章')})))
  await phone.getByText('等待电脑',{exact:true}).waitFor()
  const first=checks
  for(let i=0;i<70&&checks===first;++i)await phone.waitForTimeout(100)
  assert(checks>first)
  assert.deepEqual(sent,['甲.txt'])
  await phone.locator('#queue article').nth(1).getByText('取消').click()
  busy=false
  await phone.locator('#queue article').last().getByText('✓ 已入架').waitFor({timeout:8000})
  assert.deepEqual(sent,['甲.txt','甲.txt','丙.txt'])
  assert.equal(await phone.locator('#queue .bad').count(),1)
  assert.equal(await phone.getByText('已取消',{exact:true}).count(),1)
  await phone.route('**/send',route=>route.abort('failed'),{times:1})
  await phone.locator('#files').setInputFiles({name:'中断样本.txt',mimeType:'text/plain',buffer:Buffer.from('虚构片段')})
  const interrupted=phone.locator('#queue article').last()
  await interrupted.getByText('待核对',{exact:true}).waitFor()
  assert.match(await interrupted.innerText(),/先在电脑上核对/)
  await phone.getByText('已连接',{exact:true}).waitFor()
  assert.equal(sent.includes('中断样本.txt'),false)
  await interrupted.getByText('重试',{exact:true}).click()
  await phone.locator('#queue article').last().getByText(/已入架/).waitFor()
  assert.equal(sent.filter(n=>n==='中断样本.txt').length,1)
  await phone.reload()
  await phone.getByText(/请在电脑上停止接收/).waitFor()
  // 竖屏、横屏与软键盘挤占高度，系统默认字号放大一倍。
  const input=phone.locator('#code')
  const font=()=>input.evaluate(el=>parseFloat(getComputedStyle(el).fontSize))
  const baseline=await font()
  await phone.addStyleTag({content:'html{font-size:200%}'})
  assert(await font()>baseline)
  const fits=()=>phone.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)
  for(const [width,height] of [[320,620],[740,320],[320,245],[740,195]]){
    await phone.setViewportSize({width,height})
    await input.focus()
    await input.fill('0'.repeat(8))
    await phone.keyboard.press('Tab')
    assert(await phone.locator('#pair button').evaluate(b=>document.activeElement===b))
    assert(await fits())
  }
  await phone.route('**/pair',r=>r.fulfill({status:503,body:'<p>Busy</p>'}),{times:1})
  await phone.keyboard.press('Enter')
  await phone.getByText(/无法连接电脑/).waitFor()
  assert(!/Unexpected|JSON|<p>/.test(await phone.locator('#message').innerText()))
  await phone.setViewportSize({width:320,height:620})
  await phone.emulateMedia({colorScheme:'dark'})
  await phone.goto(origin+'/send.html?scan#'+require('node:crypto').randomUUID().replaceAll('-',''))
  await phone.locator('#choose').waitFor()
  assert(!new URL(phone.url()).hash)
  await phone.addStyleTag({content:'html{font-size:200%}'})
  await phone.locator('#comic').check()
  const kinds=[]
  await phone.route('**/send',route=>{
    kinds.push(route.request().headers()['x-book-as'])
    return route.fulfill(kinds.length===1?{json:{message:'已在书架，未重复添加'}}:
      {status:507,json:{message:'电脑存储空间不足。'}})
  },{times:2})
  const upload=name=>({name,mimeType:'application/octet-stream',buffer:Buffer.from('虚构内容')})
  await phone.locator('#files').setInputFiles(['长书名'.repeat(20)+'.pdf','短篇.txt','错误.png'].map(upload))
  await phone.getByText('电脑存储空间不足。').waitFor()
  assert.deepEqual(kinds,['comic','book'])
  await phone.getByText('不支持这种格式').waitFor()
  await phone.getByText('已在书架',{exact:true}).waitFor()
  assert.equal(await phone.locator('.state').nth(1).innerText(),'未入架')
  assert(await fits())
  await phone.route('**/send',r=>r.fulfill({status:410,json:{message:'接收已结束。'}}),{times:1})
  await phone.getByText('重试',{exact:true}).tap()
  await phone.getByText('连接已断开').waitFor()
  assert(await phone.locator('#picker').isHidden())
  assert.equal(await phone.locator('#queue button:visible').count(),0)
  assert.deepEqual(problems,[])
  await phone.close()
  console.log('手机传书忙时排队、取消、恢复顺序和刷新提示通过')
}
async function test(){
  const browser=await chromium.launch({channel:'msedge',headless:true})
  try{
    const page=await browser.newPage({viewport:{width:1280,height:800},locale:'zh-CN',serviceWorkers:'block'})
    const problems=[],calls=[],searches=[],tests=[]
    const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms))
    let downloads=0,checking=0,checks=0,active=0,peak=0,comicChecks=0,bookReads=0
    let detailFailure=false,listUnavailable=false
    let holdRestoredList=false,restoredListWaiting=false,releaseRestoredList
    const restoredListGate=new Promise(resolve=>{releaseRestoredList=resolve})
    let queueEnabled=false,previewOnly=false,tasteSample=false
    // 只为乙站续页中的这一部新书保存状态，离线重开必须沿用前一轮阅读实际提交的章节。
    const serial={...book,id:'web-serial',title:'书目48',source_id:'site-1',source_name:'乙站',source_builtin:false,
      sha256:'b'.repeat(64),allow_download:true,downloaded:0,follow:false,last_opened_at:null,duration_seconds:0,annotations:[],
      chapters:[chapter(0,'岸边'),chapter(1,'灯塔')],chapter_count:2,current_title:'岸边',latest:'灯塔',
      state:{...book.state,updated_at:null}}
    const serialPath='/online-books/'+serial.id,serialReads=[]
    let serialAdded=false
    const actions=[],checkedBooks=[]
    const queue=['done','failed','running','paused'].map((status,i)=>({chapter_id:'ch-'+i,book_id:'web-other',source_name:'乙站',
      title:'样书',chapter:'第'+(i+1)+'章 '+['见山','故里','潮汐','故里'][i],status,can_retry:true,error:status==='failed'?'模拟连接中断':''}))
    let failOnce=true,failPage=true,finishSecond
    const pendingReply=new Promise(resolve=>{finishSecond=resolve})
    let releasePage
    const pendingPage=new Promise(resolve=>{releasePage=resolve})
    let firstChapter='测试正文',insertBefore=false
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
      if(path==='/preferences/confirm')return send({ok:true})
      if(path==='/preferences')return send({generation,items:{},invalid:[],restored:false})
      if(['/books','/books/notes','/books/trash','/books/groups','/books/fonts'].includes(path))return send({items:[]})
      if(path==='/books/index/control'&&body.action==='status')return send({indexed:[],running:false,paused:false,cancelling:false})
      if(path==='/books/settings')return send({settings:{},global_settings:{}})
      if(['/books/categories','/workbench/writing/projects','/source-feeds','/comics/updates'].includes(path))return send([])
      if(path==='/comics')return send({items:previewOnly?[{id:'comic-web',title:'远方的图册',author:'测试',source:'network',
        tags:'',count:1,read_count:0,current_title:null,created_at:'2026-12-01',progress:{}}]:[],folders:{category:[],group_name:[]}})
      if(path==='/online-books'){
        if(holdRestoredList){restoredListWaiting=true;await restoredListGate}
        if(listUnavailable)return send({detail:'书架列表不可用'},503)
        if(checking===2){checking=0;return send({detail:'无法刷新'},503)}
        const items=previewOnly?[book,other].map(v=>({...v,cover_url:'/api/test-network-cover'})):[book,other]
        if(serialAdded)items.push(serial)
        return send({items,scheduled:false})
      }
      if(listUnavailable&&['/online-books/web-main','/online-books/web-other'].includes(path))return send({detail:'网书详情暂不可用'},503)
      if(body?.source===serial.source_id&&body.item?.url==='site-1-48'){
        if(path==='/novel-sources/detail')return send({...serial,id:null})
        if(path==='/novel-sources/trial'&&body.chapter_id===serial.chapters[0].id)
          return send({...serial.chapters[0],text:'岸边的试读正文'})
        if(path==='/online-books/add'){serialAdded=true;return send(serial)}
      }
      if(serialAdded&&path===serialPath)return send(serial)
      if(serialAdded&&path===serialPath+'/follow'){serial.follow=body.enabled;return send({ok:true})}
      if(serialAdded&&path==='/online-books/downloads/queue'&&body.book_id===serial.id&&body.scope==='selected'&&
        body.ids?.length===1&&body.ids[0]===serial.chapters[1].id){
        serial.chapters[1].downloaded=true;serial.downloaded=1
        return send({queued:1})
      }
      if(serialAdded&&path===serialPath+'/state'){
        const ch=serial.chapters[body.chapter]
        if(!ch||body.chapter_id!==ch.id)return send({detail:'章节身份不匹配'},409)
        serial.state={...serial.state,chapter:ch.index,offset:body.offset,updated_at:new Date().toISOString()}
        serial.current_title=ch.title
        return send(serial.state)
      }
      if(serialAdded&&path.startsWith(serialPath+'/chapters/')){
        const ch=serial.chapters[Number(path.split('/').at(-1))]
        serialReads.push([serial.source_enabled,u.searchParams.get('chapter_id')])
        if(!ch||u.searchParams.get('chapter_id')!==ch.id||(!serial.source_enabled&&!ch.downloaded))
          return send({detail:'没有本章的离线正文'},409)
        const text=ch.title+'的正式正文'
        return send({...ch,text,html:'<p>'+text+'</p>'})
      }
      if(path==='/online-books/web-main')return send(book)
      if(path==='/online-books/web-other'&&detailFailure){detailFailure=false;return send({detail:'模拟详情读取失败'},503)}
      if(path==='/online-books/web-other')return send(other)
      if(path==='/online-books/web-other/visibility'){
        other.removed=false;other.follow=false;detailFailure=true;holdRestoredList=true
        return send({ok:true})
      }
      if(path==='/online-books/updates/check'){
        checkedBooks.push(body.book_id);checks++;await delay(180)
        if(checks===1)return send({detail:'当前检查被拒绝'},400)
        book.checked='2026-12-11T08:10:00Z'
        book.error='模拟目录错误';checking=2;return send({added:1,errors:['甲站 · 模拟目录错误']})
      }
      if(path==='/online-books/downloads/action'){
        actions.push([body.book_id,body.chapter_id,body.action])
        queue.find(t=>t.chapter_id===body.chapter_id).status=body.action==='pause'?'paused':'waiting'
        return send({changed:1})
      }
      if(path==='/online-books/downloads'){
        if(queueEnabled)return send(queue)
        downloads++;active++;peak=Math.max(active,peak)
        if(downloads===2)await delay(1750)
        active--
        return downloads===1?send({detail:'队列暂不可用'},503):send([])
      }
      if(path==='/online-books/web-main/search')return send({items:[{chapter_id:'chapter-1',offset:0,quote:'测试正文'}]})
      if(path.includes('/chapters/')){
        const i=Number(path.split('/').at(-1)),target=path.includes('web-main')?book:other
        bookReads++
        const text=target===book&&target.chapters[i].id==='chapter-0'?firstChapter:'测试正文'
        return send({id:target.chapters[i].id,index:i,title:target.chapters[i].title,html:'<p>'+text+'</p>',text})
      }
      if(path.endsWith('/open')||path.endsWith('/state'))return send({ok:true})
      if(path.endsWith('/finish')){
        assert.equal(body.catalog_id,book.catalog_id)
        book.catalog_id='2'.repeat(64)
        book.chapters.splice(insertBefore?0:1,0,{...chapter(1,'更新章'),id:'new'})
        book.chapters.forEach((ch,i)=>{ch.index=i})
        book.chapter_count=insertBefore?3:2
        return send({detail:{code:'catalog_changed',message:'目录已变化'}},409)
      }
      if(path==='/novel-sources'||path==='/comics/sources/rules')return send(sources)
      if(path==='/novel-sources/search'){
        searches.push(body)
        if(body.source==='site-1'&&body.query==='仅失败站'&&failOnce){failOnce=false;return send({detail:'模拟书源故障'},503)}
        if(body.source==='site-1'&&body.query==='半途打开')await pendingReply
        const target=body.source==='site-0'?book:other
        const item={source:body.source,source_name:target.source_name,title:book.title,author:book.author,
          url:body.source,book_id:target.id,removed:!!target.removed}
        if(tasteSample){
          const hit=(title,genre)=>({...item,book_id:null,removed:false,title,genres:[genre],url:body.source+'-'+title,has_next:false})
          return send([hit('古城演义','古典'),hit('星海边缘','科幻'),hit('星海','科幻')])
        }
        if(body.query==='分批书目'){
          const chunk=(start,count,has_next)=>Array.from({length:count},(_,i)=>({
            ...item,title:'书目'+(start+i),url:body.source+'-'+(start+i),book_id:null,removed:false,has_next
          }))
          if(target===book)return send(chunk(0,48,false))
          if(body.page===1)return send(chunk(0,1,true))
          if(failPage){failPage=false;return send({detail:'续页暂时失败'},503)}
          await delay(120)
          return send(chunk(48,9,false))
        }
        if(body.query==='暂停翻页'){
          if(target!==book)return send([])
          if(body.page===1)return send([item])
          const first=searches.filter(s=>s.query===body.query&&s.page===2).length===1
          if(first)await pendingPage
          return send([{...item,url:'continued',title:first?'迟到作品':'恢复后的作品',has_next:false}])
        }
        if(body.query==='筛选续取')return send([{...item,title:target.source_name+body.page,url:body.source+'-'+body.page,
          author:body.page===2?'乙作者':'甲作者',has_next:body.page<3}])
        if(body.query==='重复尾页')return send([item])
        if(body.query==='同源不同版本')return send(target===book?[item,{...item,url:item.url+'-2',book_id:null}]:[])
        if(body.page===2)return send([{...item,url:body.source+'-next',title:'下一辑',book_id:null}])
        if(body.query==='跨页查阅'){
          const extras=Array.from({length:24},(_,n)=>({...item,title:'选读'+n,url:body.source+'-'+n,book_id:null,removed:false}))
          return send([...extras,item])
        }
        return send([item])
      }
      if(path.endsWith('/rules/preview'))return send([0,1].map(index=>({index,name:'示例'+index,rule:{name:'规则'+index,url:'https://source'+index+'.example.org'},error:''})))
      if(path.endsWith('/rules/test')||path.endsWith('/rules/try')){
        tests.push(body.query);await delay(200)
        if(tests.length===3)return send({detail:'连接已断开，虚构回显'},503)
        return send({level:'readable',stage:'完成',error:''})
      }
      if(path==='/comics/sources/search'){
        if(body.query==='漫画空页'){
          searches.push(body)
          const more=body.source==='site-1'&&body.page===1
          const found=body.source==='site-1'&&body.page===2
          return route.fulfill({headers:{'X-GlowCat-Continue':more?'1':'0'},
            json:{items:found?[{title:'画集第二页',url:'comic-2',mode:'series',source:body.source}]:[]}})
        }
        return send({items:[]})
      }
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
    const nav=n=>click(n,page.locator('.folio-masthead'))
    const discovery=page.locator('.discovery-page')
    const versions=page.locator('.find-compare[open] .find-versions')
    const compare=()=>click('2 个版本',discovery)
    const novel=n=>n==='下载管理'?nav(n):click(n)
    const center=page.locator('.source-center')
    await page.goto(origin)
    await nav('来源中心');await click('添加来源',center)
    await click(/导入小说书源/,page.locator('.add-methods'));await click('粘贴文本')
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
    await click('编辑文本')
    await editor.fill('[{}]');await text('输入已修改')
    assert(await button('导入选中项').count()===0||await button('导入选中项').isDisabled())
    await click('网址导入');await click('放弃预览并切换');await text('下载并读取规则')
    await field('规则链接').fill('https://sample.example.org/rules')
    await click('返回管理');await click('放弃并离开')
    await click('小说',center.locator('.type-options'));await click('批量管理',center)
    await field('选择 甲站').check();await field('选择 乙站').check()
    await field('搜索来源').fill('甲站')
    await field('选择 乙站').waitFor({state:'hidden'})
    assert.equal(await center.locator('.source-check:checked').count(),1,'切换筛选应保留已选并显示隐藏项数量')
    assert(await button('检测所选',center).isDisabled())
    await click('排除筛选外 1 个',center)
    assert(await field('选择 甲站').isChecked())
    assert(await button('检测所选',center).isEnabled())
    await click('检测所选');await click('取消')
    assert.equal(tests.length,2)
    await click('检测所选');await click('开始检测')
    await text('已完成 1 项')
    assert.match(await center.locator('.center-status').innerText(),/1 项异常/)
    assert.deepEqual(tests,['城','城',''])
    await center.getByRole('switch',{name:'停用 甲站'}).click()
    await text('关联追更 1 部');await text('进度会保留');await click('取消')
    assert(!calls.includes('/novel-sources/rules/change'))
    await click('来源检测',center)
    await click('异常',center.locator('.health-phases'))
    const problemSource=center.locator('.health-row.source-item').filter({hasText:'甲站'})
    await click('详情',problemSource)
    await page.evaluate(()=>Object.defineProperty(navigator,'clipboard',{
      configurable:true,value:{writeText:async value=>{window.diagnostic=value}}
    }))
    await click('复制脱敏诊断')
    await text('已复制脱敏诊断')
    const message=await page.evaluate(()=>window.diagnostic)
    assert.match(message,/HTTP 503/)
    assert.doesNotMatch(message,/虚构回显|甲站|site-0|example[.]org|https?:/)
    await page.evaluate(()=>{delete navigator.clipboard;delete window.diagnostic})
    console.log('BENCH 048 049 067 080 087 105 passed')
    await nav('发现');await field('搜索小说').fill('甲')
    await click('搜索',discovery);await compare()
    await text('回收站 · 查看')
    await click('回收站 · 查看')
    try{
      await click('恢复到书架')
      await text('操作已完成，详情刷新失败')
      assert.equal(await button('恢复到书架').count(),0)
      await button('加入追更').waitFor()
      await click('仅刷新详情')
      await page.getByText('操作已完成，详情刷新失败',{exact:false}).waitFor({state:'hidden'})
      assert.equal(calls.filter(s=>s==='/online-books/web-other/visibility').length,1)
      await click('关闭书籍详情')
      assert(restoredListWaiting,'恢复后的书架列表应仍在等待返回')
      await compare()
      assert.equal(await page.getByRole('button',{name:'已入架 · 查看'}).count(),2)
      const restored=versions.filter({hasText:'乙站'})
      assert.equal(await restored.getByText('追更中').count(),0)
      assert.equal(await versions.filter({hasText:'甲站'}).getByText('追更中').count(),1)
      await click('继续阅读',restored)
      await page.locator('.book-paper .book-chapter-text').waitFor()
      assert(calls.includes('/online-books/web-other/chapters/2'),'应直接打开刚恢复的乙站版本并沿用原进度')
    }finally{holdRestoredList=false;releaseRestoredList()}
    await page.mouse.move(525,4);await click('返回找书')
    await field('搜索小说').waitFor()
    const readsAfterRestore=bookReads
    assert.equal(readsAfterRestore,1)
    await field('搜索小说').fill('乙');await click('搜索',discovery);await text('2 个来源已返回')
    assert(searches.every(s=>s.page===1))
    await click('加载更多作品');await text('下一辑')
    assert(searches.slice(-2).every(s=>s.page===2&&s.query==='乙'))
    await novel('我的追更');await click('检查追更')
    await text('当前检查被拒绝')
    assert.equal(await page.getByText('正在检查目录…').count(),0)
    await click('检查追更');await text('列表刷新失败');await text('有 1 本检查未完成');await text('已确认新增 1 章')
    await click('仅刷新列表');await page.getByText('仅刷新列表').waitFor({state:'hidden'})
    assert.deepEqual(checkedBooks,['web-main','web-main']);await text('模拟目录错误');await button('重试检查').waitFor()
    await novel('下载管理');await text('队列暂不可用')
    assert.equal(await page.getByText('暂无下载任务').count(),0)
    await click('刷新');await text('暂无下载任务');await delay(1900)
    assert(downloads>=3&&peak===1)
    await novel('我的追更')
    const count=downloads
    await delay(1750);assert.equal(downloads,count)
    console.log('BENCH 071 078 083 084 passed')
    await click('目录');await text('已下载的章节仍可阅读，新章节暂不支持下载。');await text('旧章笔记')
    await click('查看其他来源');await click('搜索',discovery)
    const alternate=discovery.locator('.find-results .find-work').filter({hasText:'乙站'})
    await alternate.locator('.find-title').click()
    assert.equal(await discovery.locator('.find-results .find-work').count(),1,'换源时应排除原书来源')
    await click('换源续读')
    await text('请选择续读位置')
    await text('目录第 2 项，前一章 见山');await text('目录第 4 项，前一章 潮汐')
    assert.equal(await page.locator('.novel-toc button').filter({hasText:'潮汐'}).filter({hasText:'已下载'}).count(),1)
    await click('沿用原书位置');await text('新来源有 2 个同名章节')
    await field('查找章节').fill('故里')
    await text('目录第 2 项，前一章 见山');await text('目录第 4 项，前一章 潮汐')
    assert.equal(bookReads,readsAfterRestore)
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
    assert.equal(bookReads,readsAfterRestore+1)
    await page.mouse.move(525,4);await click('返回追更')
    console.log('BENCH 016 046 060 086 107 passed')
    // 在另一章查阅时原站删改了正文。返回时先匹配原句，不能用查阅历史再覆盖校正过的位置。
    await page.locator('.book-reader').waitFor({state:'hidden'})
    firstChapter='甲'.repeat(540)+'旧城里，船只靠岸了。夕阳越过十二级台阶，落在孩子的手边。'+'乙'.repeat(180)
    book.state.offset=550
    await page.reload();await nav('发现');await novel('我的追更');await click('继续阅读')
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
    await page.mouse.move(525,4);await click('返回追更')
    console.log('网络小说原句回跳及越界恢复通过')
    await novel('发现小说')
    const keyword=field('搜索小说'),results=page.locator('.find-results')
    await keyword.fill('跨页查阅')
    await keyword.press('Enter')
    await text('2 个来源已返回')
    await click('筛选作品');await field('作者').fill('作者甲')
    await click('筛选作品');await click('快速下一页')
    const currentPage=discovery.locator('.find-turn>span')
    assert.equal(await currentPage.innerText(),'已载入 2 / 2 页')
    assert.equal(await discovery.locator('.pager-total').innerText(),'已载入 2 页')
    assert.equal(await results.locator('article:visible').count(),1)
    await compare();await versions.first().waitFor();assert.equal(await versions.count(),2)
    await click('关闭版本比较')
    const requestsBefore=searches.length
    await results.locator('.find-work').first().hover();await click('继续阅读',results)
    await paper.locator('.book-chapter-text').waitFor()
    await page.mouse.move(525,4);await click('返回找书')
    assert.equal(await currentPage.innerText(),'已载入 2 / 2 页')
    assert.equal(await keyword.inputValue(),'跨页查阅')
    await click('筛选作品');assert.equal(await field('作者').inputValue(),'作者甲');await click('筛选作品')
    assert.equal(await results.locator('article:visible').count(),1)
    await compare();await versions.first().waitFor();assert.equal(await versions.count(),2)
    await click('关闭版本比较')
    assert.equal(searches.length,requestsBefore,'返回不重发网络请求')
    // 48 项已取得的结果先在本地翻页；只有乙站声明还有下一页。续页失败后只重试乙站的第 2 页。
    await keyword.fill('分批书目');await keyword.press('Enter')
    await text('已取得 48 项')
    const more=discovery.locator('.find-more'),pager=discovery.locator('.result-pager')
    const beforeMore=searches.length
    assert.equal(await more.count(),0)
    await click('下一页',pager);await text('25–48')
    assert.equal(searches.length,beforeMore)
    await field('作品排序').selectOption('title')
    await click('快速下一页')
    await click('加载更多作品',more);await text('重试 1 个失败来源')
    assert.equal(await results.locator('article').count(),24)
    await click('重试 1 个失败来源',more)
    await text('已取得 57 项');await text('49–57')
    await results.locator('.find-first-new').filter({hasText:'书目48'}).waitFor()
    assert.equal(await results.locator('article').count(),9)
    assert.deepEqual(searches.slice(beforeMore).map(s=>[s.source,s.page]),[['site-1',2],['site-1',2]])
    assert.equal(await button('加载更多作品',more).count(),0)
    assert(await button('下一页',pager).isDisabled())
    await field('每页数量').selectOption('12');await text('5 / 5')
    assert.equal(await results.locator('article').count(),9)
    await field('每页数量').selectOption('24')
    // 从重试取得的第 49 项接着试读、追更和按章下载，避免拿已入架样本代替首次体验。
    const newWork=results.getByRole('article',{name:serial.title,exact:true})
    const details=page.getByRole('dialog',{name:'书籍详情'}),trial=page.getByRole('dialog',{name:'临时试读'})
    const startSerial=calls.length
    await click(serial.title,newWork);await click('试读首章',details)
    await trial.getByText('岸边的试读正文',{exact:true}).waitFor()
    assert.equal(serialAdded,false)
    assert.equal(serial.follow,false)
    assert.equal(serial.downloaded,0)
    await click('加入书架',trial);await click('加入追更',details)
    await details.getByText('追更中',{exact:true}).waitFor()
    await click('离线下载',details)
    await details.getByLabel('选择 灯塔',{exact:true}).check()
    await click('下载所选 1 章',details)
    await details.getByText('已下载 1 章',{exact:true}).waitFor()
    await Promise.all([page.waitForResponse(r=>r.url().endsWith(serialPath+'/open')),click(/灯塔.*已下载/,details)])
    await paper.getByText('灯塔的正式正文',{exact:true}).waitFor()
    await page.mouse.move(525,4);await click('返回找书');await newWork.waitFor()
    assert.equal(serial.state.chapter,1,'退出阅读时应保存第二章')
    assert.equal(await currentPage.innerText(),'3 / 3')
    serial.source_enabled=false
    await click(serial.title,newWork)
    await details.getByText('来源已停用',{exact:true}).waitFor()
    await details.getByText('上次位置 · 灯塔',{exact:true}).waitFor()
    await details.getByText('已下载 1 章',{exact:true}).waitFor()
    await details.getByText('追更中',{exact:true}).waitFor()
    assert(await button('岸边',details).isDisabled(),'停用来源后，未下载的首章不能打开')
    assert(await button(/灯塔.*已下载/,details).isEnabled())
    await click('继续阅读',details)
    await paper.getByText('灯塔的正式正文',{exact:true}).waitFor()
    await page.mouse.move(525,4);await click('返回找书');await newWork.waitFor()
    assert.equal(await currentPage.innerText(),'3 / 3')
    assert.equal(await keyword.inputValue(),'分批书目')
    assert.deepEqual(serialReads,[[true,'chapter-1'],[false,'chapter-1']])
    assert.deepEqual(calls.slice(startSerial).filter(p=>p.startsWith('/novel-sources/')||
      ['/online-books/add',serialPath+'/follow','/online-books/downloads/queue'].includes(p)),
      ['/novel-sources/detail','/novel-sources/trial','/online-books/add',serialPath+'/follow','/online-books/downloads/queue'])
    serialAdded=false
    console.log('续页重试后试读、入架、追更、选章下载和模拟停用来源后续读通过')
    await keyword.fill('重复尾页');await keyword.press('Enter')
    await click('加载更多作品',more);await text('没有更多新作品')
    assert.equal(await results.locator('article').count(),1)
    assert.equal(await button('加载更多作品',more).count(),0)
    await keyword.fill('筛选续取');await keyword.press('Enter');await text('已取得 2 项')
    await click('筛选作品',discovery);await field('作者').fill('甲作者')
    await discovery.locator('.find-filters select').first().selectOption('novel:site-0')
    await click('筛选作品',discovery)
    await click('加载更多作品',more);await text('本次没有可显示的新作品')
    assert(await button('下一页',pager).isDisabled(),'本地最后一页不能触发下一次来源查询')
    await click('加载更多作品',more);await text('甲站3')
    assert.equal(await button('加载更多作品',more).count(),0)
    assert.deepEqual(searches.filter(s=>s.query==='筛选续取'&&s.page>1).map(s=>[s.source,s.page]),[['site-0',2],['site-0',3]])
    await click('清除 2 项筛选',discovery);await button('加载更多作品',more).waitFor()
    await keyword.fill('暂停翻页');await keyword.press('Enter');await text('已取得 1 项')
    await button('加载更多作品',more).waitFor()
    const secondPage=page.waitForRequest(r=>r.url().endsWith('/novel-sources/search')&&r.postDataJSON().page===2)
    await button('加载更多作品',more).evaluate(el=>{el.click();el.click()})
    await secondPage
    try{
      await click('停止加载',more);await click('继续查询',more);await text('恢复后的作品')
    }finally{releasePage()}
    assert.deepEqual(searches.filter(s=>s.query==='暂停翻页'&&s.page>1).map(s=>s.page),[2,2])
    assert.equal(await results.getByText('迟到作品').count(),0)
    console.log('本地分页、续页定位、筛选、快速连按、中断恢复、重试与去重通过')
    // 两个来源含有相同作品。兴趣只处理普通浏览，手动按书名查询要保留结果并按相关度排序。
    tasteSample=true
    const topics=discovery.locator('.taste-topics'),interest=discovery.locator('.taste-dialog')
    const names=()=>results.locator('.find-title').allTextContents()
    await click('兴趣优先',topics)
    await text('已取得 3 项');await text('2 个来源已返回')
    assert.deepEqual(await names(),['星海边缘','星海','古城演义'])
    const requested=searches.length
    await click('科幻',topics)
    assert.deepEqual(await names(),['星海边缘','星海'])
    await click('男频后宫',topics)
    await text('站内匹配 0 项')
    await discovery.locator('.taste-cards strong').filter({hasText:'陆地键仙'}).waitFor()
    assert.equal(searches.length,requested)
    const recommendations=discovery.locator('.taste-cards')
    assert.equal(await recommendations.locator('small').filter({hasText:'后宫文'}).count(),2)
    assert.equal(await recommendations.locator('small').filter({hasText:'多女主'}).count(),2)
    // 截获浏览器交接地址，确保点击前不访问官网，点击后使用具体作品地址和用户原词。
    await page.evaluate(()=>{
      window.originalOpen=window.open
      window.testOpened=[]
      window.open=url=>{window.testOpened.push(url);return null}
    })
    await keyword.fill('男频后宫文');await keyword.press('Enter')
    await text('“男频后宫文”');await text('2 个来源已返回')
    assert.deepEqual(searches.slice(requested).map(r=>r.query),['男频后宫文','男频后宫文'])
    assert.deepEqual(await page.evaluate(()=>window.testOpened),[])
    await recommendations.locator('button').filter({hasText:'乱世大乾'}).click()
    await click('纵横中文网',discovery.locator('.taste-sites'))
    assert.deepEqual(await page.evaluate(()=>window.testOpened),[
      'https://www.zongheng.com/detail/1474214','https://search.zongheng.com/s?keyword='+encodeURIComponent('男频后宫文')])
    await keyword.fill('陆地键仙');await keyword.press('Enter')
    await text('“陆地键仙”');await text('2 个来源已返回')
    assert.deepEqual(await recommendations.locator('strong').allTextContents(),['陆地键仙'])
    await page.evaluate(()=>{window.open=window.originalOpen;delete window.originalOpen;delete window.testOpened})
    await click('科幻',topics);await text('2 个来源已返回')
    const picked=results.locator('.find-work').last()
    await picked.hover();await click('星海 的更多操作',picked);await click('不再推荐',picked)
    assert.deepEqual(await names(),['星海边缘'])
    await keyword.fill('星海');await keyword.press('Enter')
    await text('已取得 3 项');await text('2 个来源已返回')
    assert.deepEqual(await names(),['星海','星海边缘','古城演义'])
    assert.equal(await recommendations.count(),0)
    await click('兴趣优先',topics);await text('已取得 2 项');await text('2 个来源已返回')
    await click('兴趣偏好',discovery)
    await click(/恢复忽略的/,interest)
    await field('自定义兴趣').fill('constructor')
    await click('添加',interest)
    await field('不感兴趣的词').fill('古典')
    await click('保存偏好',interest)
    await button('constructor',topics).waitFor()
    assert.deepEqual(await names(),['星海边缘','星海'])
    await click('全部',topics)
    assert.deepEqual(await names(),['古城演义','星海边缘','星海'])
    await click('兴趣偏好',discovery);await click('恢复默认',interest);await click('保存偏好',interest)
    await click('无痕搜索',discovery);await topics.waitFor({state:'hidden'})
    await click('无痕搜索',discovery);await topics.waitFor()
    tasteSample=false
    console.log('兴趣匹配、官网区分、跨来源忽略与恢复、显式搜索、偏好自定义及无痕模式通过')
    await keyword.fill('同源不同版本');await keyword.press('Enter')
    await compare()
    assert.equal(await versions.filter({hasText:'甲站'}).count(),2)
    assert.equal(await versions.filter({hasText:'乙站'}).count(),0)
    await click('关闭版本比较')
    // 书架列表失败的降级路径，快开网书失败也要在当前页面提示，且可原地重新打开。
    listUnavailable=true
    await nav('最近');await nav('发现')
    await keyword.fill('重试打开')
    await keyword.press('Enter')
    await text('2 个来源已返回')
    await results.locator('.find-work').first().hover();await click('继续阅读',results)
    await page.locator('.books-alert').filter({hasText:'网书详情暂不可用'}).waitFor()
    assert.equal(await keyword.inputValue(),'重试打开')
    listUnavailable=false
    await results.locator('.find-work').first().hover();await click('继续阅读',results)
    await paper.locator('.book-chapter-text').waitFor()
    await page.mouse.move(525,4);await click('返回找书')
    await keyword.waitFor()
    assert.equal(await page.locator('.books-alert').count(),0)
    console.log('跨版本查阅、查找返回、书架降级及详情重读通过')
    // 来源失败时仅重试该站。部分结果在阅读返回后仍在，未完成的来源需手动继续。
    await keyword.fill('仅失败站')
    await keyword.press('Enter')
    await click('1 个异常');await button('仅重试失败来源').waitFor()
    const sent=searches.length
    await click('仅重试失败来源')
    await text('2 个来源已返回')
    assert.equal(searches.length,sent+1)
    assert.equal(searches.at(-1).source,'site-1')
    await keyword.fill('半途打开')
    await keyword.press('Enter')
    await text('1 个查询中')
    await results.locator('.find-work').first().hover();await click('继续阅读',results)
    await paper.locator('.book-chapter-text').waitFor()
    const reqs=searches.length
    finishSecond()
    await page.mouse.move(525,4);await click('返回找书')
    await button(/继续查询/).waitFor()
    assert.equal(searches.length,reqs)
    await click(/继续查询/)
    await text('2 个来源已返回')
    assert.equal(searches.length,reqs+1)
    assert.equal(searches.at(-1).source,'site-1')
    // 重试、暂停和继续应始终针对同一章节。
    queueEnabled=true
    await novel('下载管理')
    await page.getByRole('complementary',{name:'下载明细'}).waitFor()
    assert.match(await page.locator('.transfer-detail h3').innerText(),/样书/)
    const jobs=page.locator('.novel-jobs')
    // 让旧快照在重试提交后才返回。旧快照不应覆盖新的等待状态或解除操作锁。
    const oldQueue=structuredClone(queue)
    let releaseQueue
    const slowQueue=new Promise(resolve=>{releaseQueue=resolve})
    await page.route('**/online-books/downloads',async r=>{
      await slowQueue
      await r.fulfill({json:oldQueue}).catch(()=>{})
    },{times:1})
    await page.waitForRequest(r=>r.url().endsWith('/online-books/downloads'))
    await Promise.all([page.waitForResponse(r=>r.url().endsWith('/online-books/downloads/action')),
      button('重试',jobs).evaluate(el=>{el.click();el.click()})])
    releaseQueue()
    const row=jobs.locator('article').filter({hasText:'第2章'})
    await row.getByText('等待中').waitFor()
    await click('暂停',row);await row.getByText('已暂停').waitFor()
    await click('继续',row);await row.getByText('等待中').waitFor()
    assert.deepEqual(actions,[['web-other','ch-1','retry'],['web-other','ch-1','pause'],['web-other','ch-1','resume']])
    queueEnabled=false
    // 两个同名站点不能丢掉版本身份，查看详情后恢复原有样本。
    book.last_opened_at=other.last_opened_at=new Date().toISOString()
    other.source_name=sources[1].name='甲站'
    await novel('发现小说')
    await keyword.fill('重名副本');await keyword.press('Enter')
    await compare()
    await versions.getByText('甲站 · site-0',{exact:true}).waitFor()
    await versions.getByText('甲站 · site-1',{exact:true}).waitFor()
    await versions.filter({hasText:'site-1'}).getByRole('button',{name:'已入架 · 查看'}).click()
    await page.locator('dialog[open]').getByText('甲站 · site-1',{exact:false}).first().waitFor()
    await click('关闭书籍详情')
    await nav('最近')
    await page.locator('.ink-byline').getByText(/甲站 · site-/).waitFor()
    await page.locator('.reading-queue').getByText(/甲站 · site-/).waitFor()
    await nav('书架')
    await click('视图');await click('切换宫格')
    const twin=page.locator('[data-book="web-other"]')
    await twin.locator('.shelf-detail-trigger').click()
    await page.locator('dialog[open]').getByText('甲站 · site-1',{exact:false}).first().waitFor()
    await click('关闭书籍详情')
    // Ctrl+K 从书架查找不会为预览向漫画站或网书站取图。
    previewOnly=true
    await page.keyboard.press('Control+k')
    const hits=page.locator('#found-books')
    await hits.locator('.hit-copy').getByText('远方的图册',{exact:true}).waitFor()
    for(const name of ['甲站 · site-0','甲站 · site-1'])await hits.getByText(name,{exact:false}).waitFor()
    assert.equal(await hits.locator('img').count(),0)
    const findBook=page.getByRole('combobox',{name:'搜索藏书',exact:true})
    const imeActive=await findBook.getAttribute('aria-activedescendant')
    for(const key of ['ArrowDown','ArrowUp','Enter']){
      assert(await findBook.evaluate((el,key)=>el.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true,isComposing:true})),key))
      assert.equal(await findBook.getAttribute('aria-activedescendant'),imeActive)
    }
    await findBook.fill('site-1')
    assert.equal(await hits.locator('[role=option]').count(),1)
    await page.keyboard.press('Escape')
    // 首页也只使用本地封面，在读的网络书和网络漫画不应触发取图。
    await nav('最近')
    const recent=page.locator('.ink-home')
    await recent.getByText('远方的图册',{exact:true}).first().waitFor()
    assert.equal(await recent.locator('img[src*="test-network-cover"],img[src*="/comics/cover/"]').count(),0)
    previewOnly=false
    other.source_name=sources[1].name='乙站'
    console.log('部分搜索重试、中断恢复、分章下载和同名来源区分通过')
    await nav('来源中心');await click(/^已启用/,center)
    await click('漫画',center.locator('.type-options'));await field('搜索来源').fill('site0.example.org')
    await center.locator('.source-item').first().waitFor();assert.equal(await center.locator('.source-item').count(),1)
    assert(!calls.includes('/comics/sources/search'))
    await nav('发现');await click('发现漫画',discovery)
    const comicWord=field('搜索漫画')
    await comicWord.fill('漫画空页');await comicWord.press('Enter')
    await click('加载更多作品',more);await text('画集第二页')
    assert.equal(await button('加载更多作品',more).count(),0)
    assert.deepEqual(searches.filter(s=>s.query==='漫画空页'&&s.page>1).map(s=>[s.source,s.page]),[['site-1',2]])
    await click('官方平台',discovery)
    await click('日漫',page.locator('.platform-list .online-filter'));await field('搜索平台名称或域名').fill('日文')
    await page.locator('.platform-grid article:visible').first().waitFor()
    await click('添加平台');await field('平台名称').fill('测试漫画');await field('官网域名').fill('sample.example.org')
    await click('添加平台',page.locator('dialog[open]'))
    await text('已添加到我的平台');await text('测试漫画')
    await nav('来源中心');await click('添加来源',center);await click(/连接私人书库/,page.locator('.add-methods'))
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
    const discard=page.getByRole('dialog',{name:'放弃未保存的漫画源设置？'})
    await click('继续编辑',discard)
    assert.equal(await search.inputValue(),'/json?key={query}')
    await page.keyboard.press('Escape')
    await click('放弃修改',discard)
    await popup.waitFor({state:'hidden'})
    await click('添加来源',center);await click(/连接私人书库/,page.locator('.add-methods'))
    assert.equal(await popup.getByLabel('名称',{exact:true}).inputValue(),'')
    await click('取消',popup)
    await popup.waitFor({state:'hidden'})
    // 查找时沿用原书的章节身份。原站在它之前插入新章，旧序号不能再作为返回位置。
    insertBefore=true
    book.chapters=[chapter(0,'故里',false,true),chapter(1,'船已开走',false,true)]
    book.state.chapter=book.state.offset=0
    book.downloaded=book.chapter_count=2
    firstChapter='在山腰，四处无人。'
    await page.reload();await nav('发现');await novel('我的追更');await click('继续阅读')
    const original=page.locator('.book-chapter-text').getByText(firstChapter)
    await original.waitFor()
    await page.keyboard.press('Control+f')
    const inside=field('搜索书中内容')
    await inside.fill('测试正文');await inside.press('Enter')
    await page.locator('.book-result-list button').first().click()
    await page.locator('.book-chapter-text').getByText('测试正文').waitFor()
    await page.mouse.move(525,260);await page.mouse.move(525,4)
    await click('标为已读');await click('确认读完')
    await text('目录已更新');await text('更新章')
    await page.keyboard.press('Control+f');await click('回到查找前');await original.waitFor()
    assert.deepEqual(problems,[])
    console.log('BENCH 079 081 082 085 passed')
    await checkPhoneQueue(browser)
  }finally{await browser.close()}
}
test().catch(e=>{console.error(e);process.exitCode=1})
