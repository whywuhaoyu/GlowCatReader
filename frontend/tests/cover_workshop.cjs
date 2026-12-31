// 仅对 scripts/cover_smoke.py 新建的独立演示库执行，不接受正式客户端或远端地址。
const assert = require('node:assert/strict')
const crypto = require('node:crypto')
const fs = require('node:fs')
const path = require('node:path')
const { chromium } = require('playwright-core')

const designKey = 'inkdesk.cover.design'
const hash = content => crypto.createHash('sha256').update(content).digest('hex')
const button = (scope, name) => scope.getByRole('button', { name, exact: true }).first()

async function test() {
  const [,, origin, folder] = process.argv
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
  const root = fs.realpathSync(folder)
  const source = path.join(root, 'examples', '雾港来信.txt')
  const picture = path.join(root, 'examples', '归岸', '01.png')
  const before = hash(fs.readFileSync(source))
  const imageHash = hash(fs.readFileSync(picture))
  const problems = []
  const browser = await chromium.launch({ channel: 'msedge', headless: true })
  try {
    // 每次 newPage 用新的浏览器上下文，避免同源 localStorage 掩盖书库同步问题。
    async function isolatedPage() {
      const page = await browser.newPage({ locale: 'zh-CN', viewport: { width: 1310, height: 780 } })
      page.setDefaultTimeout(10000)
      page.on('pageerror', error => problems.push(error.message))
      await page.route('**/*', route => {
        const url = new URL(route.request().url())
        if (url.origin === origin || ['data:', 'blob:'].includes(url.protocol)) return route.continue()
        problems.push('出现意外外部请求')
        return route.abort()
      })
      return page
    }
    let page = await isolatedPage()
    const read = async url => {
      const response = await page.request.get(origin + '/api/' + url)
      assert.equal(response.status(), 200)
      return response.json()
    }
    const preferences = async () => (await read('preferences')).items[designKey]
    const records = async () => (await read('books')).items
    assert.equal(fs.realpathSync((await read('bootstrap')).data_root), root)
    const books = await records()
    assert.equal(books.length, 12)
    const lead = books.find(b => b.title === '雾港来信' && b.author === '林屿')
    assert(lead && !lead.cover_url && lead.sha256 === before)
    assert.equal(await preferences(), undefined)

    const nav = name => button(page.locator('.folio-masthead'), name).click()
    const openGrid = async () => {
      await nav('书架')
      await button(page, '视图').click()
      await button(page, '切换宫格').click()
    }
    const defaults = async () => {
      await nav('设置')
      await page.locator('.pref-index nav button').filter({ hasText: '封面与装帧' }).click()
      await settings().waitFor()
    }
    const settings = () => page.locator('.cover-preferences')
    const chooseDefault = name => button(settings(), name).click()
    const applyDefault = async () => {
      await chooseDefault('应用默认装帧')
      await settings().getByRole('status').filter({ hasText: '已保存在本机' }).waitFor()
    }
    const card = () => page.locator('.books-grid .books-item[data-book="' + lead.id + '"]')
    const cover = () => card().locator('.books-cover .ink-book-cover')
    const work = () => page.locator('.cover-workshop[open]')
    const tap = name => button(work(), name).click()
    const save = async (name = '保存封面') => {
      await tap(name)
      if (name === '取消') await button(page.locator('.binding-discard[open]'), '放弃更改').click()
      await work().waitFor({ state: 'hidden' })
    }
    const single = async () => {
      await card().locator('.books-cover').click({ button: 'right' })
      await button(page.locator('.shelf-context'), '封面工坊').click()
      await work().waitFor()
    }
    const current = async () => (await records()).find(book => book.id === lead.id)
    const start = async () => {
      await page.goto(origin)
      assert.equal(await page.locator('.ink-lead h1').innerText(), lead.title)
      const series = await page.locator('.ink-lead .ink-book-cover').getAttribute('data-series')
      await openGrid()
      assert.equal(await cover().getAttribute('data-series'), series)
      return series
    }
    // 首屏先收到漫画、后收到本地书，不能让较早返回的封面临时占据「继续阅读」。
    let resume
    const pending = new Promise(resolve => { resume = resolve })
    await page.route(origin + '/api/books', async route => {
      await pending
      await route.continue()
    }, { times: 1 })
    try {
      await page.goto(origin)
      await page.locator('.list-status').filter({ hasText: '正在读取本地书列表…' }).waitFor()
      assert.equal(await page.locator('.ink-lead h1').count(), 0, '列表仍在合并时抢先展示了另一本书')
    } finally {
      resume()
    }
    await page.locator('.list-status').waitFor({ state: 'hidden' })
    assert.equal(await page.locator('.ink-lead h1').innerText(), lead.title)
    const initial = await start()
    assert(initial)
    await single()
    const catalog = work().locator('.press-samples.classics button')
    const names = await catalog.evaluateAll(rows => rows.map(row => row.getAttribute('aria-label')))
    assert(new Set(names).size >= 30)
    for (const name of ['海岸书房', '潮汐套印', '航海图志', '港湾构成', '海岸木刻', '芦花铜版', '地平线', '港町电车', '鲸跃星河', '对白小剧场', '逐格胶片']) {
      assert(names.includes(name))
    }
    for (const [index, name] of names.entries()) {
      await tap(name)
      assert.equal(await catalog.nth(index).getAttribute('aria-pressed'), 'true', name + ' 未选中')
      const covers = work().locator('.proof-turn .front .ink-book-cover')
      assert.equal(await covers.getAttribute('data-series'), await catalog.nth(index).locator('.ink-book-cover').getAttribute('data-series'))
    }
    await tap('对比装帧')
    const choices = work().getByRole('group', { name:'本书六款封面' }).locator('button')
    assert.equal(await choices.count(), 6)
    for (const sample of await choices.all()) {
      assert.equal(await sample.locator('.ink-cover-title').textContent(), lead.title)
      assert.equal(await sample.locator('.ink-cover-author').textContent(), lead.author)
    }
    await tap('蓝绿海岸木刻')
    assert.equal(await choices.locator('small').filter({hasText:'当前选中'}).count(), 1)
    assert.equal(await preferences(), undefined)
    await page.keyboard.press('Escape')
    await work().locator('.proof-turn .front [data-series="woodcut"]').waitFor()
    await tap('对比装帧')
    assert.equal(await choices.first().getAttribute('aria-pressed'), 'true')
    await tap('返回选款')
    await tap('松烟山水')
    await tap('紫檀')
    await work().locator('.proof-turn .front [data-series="wash"]').waitFor()
    await save('取消')
    assert.equal(await preferences(), undefined)
    assert.equal(await cover().getAttribute('data-series'), initial)

    // 展开书衣时使用同一张跨页照片，保留单独的正封校样，切换视角不落盘。
    await single()
    const mode = n => work().locator('[data-cover-edition="' + n + '"]').click()
    await mode(3)
    const spine = work().locator('details').filter({ hasText: '书脊与卷号' }).first()
    await spine.locator('summary').click()
    const spineTitle = spine.getByLabel('脊题')
    await spineTitle.fill('我的书脊')
    await mode(5)
    assert.equal(await spineTitle.inputValue(), '我的书脊')
    await mode(3)
    assert.equal(await spineTitle.inputValue(), '我的书脊')
    await tap('展开')
    await work().locator('.flat-jacket .endpaper').waitFor()
    const spread = work().locator('.flat-jacket')
    const loose = work().locator('.loose-proof')
    const texture = await spread.evaluate(sheet => {
      const paper = sheet.querySelector('.endpaper')
      const proof = sheet.parentElement.querySelector('.loose-proof')
      return {
        fiber: getComputedStyle(paper, '::before').backgroundImage,
        cloth: getComputedStyle(sheet.querySelector('.ink-book-cover'), '::before').backgroundImage,
        attached: sheet.querySelector('.edition-drawing').textContent,
        proof: proof.querySelector('.edition-drawing').textContent
      }
    })
    assert.notEqual(texture.fiber, 'none')
    assert.notEqual(texture.cloth, 'none')
    assert.notEqual(texture.fiber, texture.cloth)
    assert.equal(texture.proof, texture.attached)
    assert(texture.proof.includes(lead.title))
    await tap('精调书衣')
    await mode(4)
    await work().locator('.flat-jacket image').last().waitFor()
    const [front, back] = await work().locator('.flat-jacket image').evaluateAll(images =>
      images.map(image => ({ source: image.getAttribute('href'), start: Number(image.getAttribute('x')) })))
    assert(front.source && front.source === back.source && front.start === 0 && back.start < 0)
    assert.equal(await loose.locator('image').getAttribute('href'), front.source)
    const [coverBox, backBox] = await spread.evaluate(sheet =>
      [sheet.querySelector('.ink-book-cover'), sheet.lastElementChild].map(el => {
        const r = el.getBoundingClientRect()
        return [r.top, r.width, r.height]
      }))
    assert(Math.abs(coverBox[1] / coverBox[2] - .694) < .005)
    assert(coverBox.every((value, i) => Math.abs(value - backBox[i]) < 1))
    const material = work().getByRole('combobox', { name: '装帧材质' })
    const surface = target => target.evaluate(el => getComputedStyle(el, '::before').backgroundImage)
    const finishes = new Set([await surface(loose)])
    for (const value of ['cloth', 'hide']) {
      await material.click()
      await work().getByRole('option', { name: value === 'cloth' ? '亚麻布面' : '皮纹', exact: true }).click()
      const finish = await surface(loose)
      assert.notEqual(finish, 'none')
      assert.equal(await surface(spread.locator('.ink-book-cover')), finish)
      assert.equal(await surface(spread.locator(':scope > span:last-child')), finish)
      finishes.add(finish)
    }
    assert.equal(finishes.size, 3, '摄影纸、亚麻和皮纹应使用不同材质')
    const leather = await surface(loose)
    await tap('立体')
    for (const face of ['front', 'spine', 'back']) {
      assert.equal(await surface(work().locator('.proof-turn .' + face)), leather)
    }
    const sample = work().locator('.proof-turn')
    await sample.locator('.edge.side').waitFor()
    const bounds = await sample.evaluate(stage => {
      const area = stage.getBoundingClientRect()
      return [...stage.querySelectorAll('.bf, .edge')].every(face => {
        const box = face.getBoundingClientRect()
        return box.top >= area.top && box.bottom <= area.bottom && box.left >= area.left && box.right <= area.right
      })
    })
    assert(bounds, '摄影画册超出预览区')
    await tap('正封')
    await save('取消')
    assert.equal(await preferences(), undefined)

    // 本机写入失败时留在工坊保留草稿，恢复后可以直接重试。
    await single()
    await tap('松烟山水')
    await tap('紫檀')
    const block = await page.evaluateHandle(key => {
      const write = Storage.prototype.setItem
      Storage.prototype.setItem = function (k, v) {
        if (k === key) throw new DOMException('模拟存储空间已满', 'QuotaExceededError')
        return write.call(this, k, v)
      }
      return () => { Storage.prototype.setItem = write }
    }, designKey)
    try {
      await tap('保存封面')
      await work().getByRole('alert').filter({ hasText: '没有保存装帧' }).waitFor()
      assert.equal(await preferences(), undefined)
    } finally {
      await block.evaluate(restore => restore())
      await block.dispose()
    }
    await save()
    assert.deepEqual((await preferences()).books[lead.id], { series: 'wash', tone: 'plum' })
    await defaults()
    assert.equal(await settings().locator('[data-cover-edition]').count(), 8)
    await page.setViewportSize({ width: 830, height: 580 })
    await chooseDefault('东方线装与书函')
    const selectedPrint = settings().locator('.press-samples [aria-pressed=true]')
    const visiblePrint = () => selectedPrint.evaluate(el => {
      const rect = el.getBoundingClientRect()
      const bottom = el.closest('.cover-preferences').querySelector('footer').getBoundingClientRect().top
      return rect.top >= 0 && rect.bottom <= bottom
    })
    assert(await visiblePrint(), '选类后当前款不能被固定操作区遮住')
    const columns = () => selectedPrint.evaluate(el => getComputedStyle(el.parentElement).gridTemplateColumns.split(' ').length)
    const changeSize = async label => {
      const index = page.locator('.pref-index nav')
      await button(index, '软件外观').click()
      await button(page.getByRole('group', { name: '界面字号', exact: true }), label).click()
      await button(index, '封面与装帧').click()
    }
    assert.equal(await columns(), 6, '标准字号下六款可在一排完整显示')
    await changeSize('大')
    await chooseDefault('东方线装与书函')
    assert.equal(await columns(), 3, '最小窗大字时六款均衡分成两排')
    assert(await visiblePrint(), '大字下也应看到当前选款')
    assert.match(await settings().locator('header p').innerText(), /小说现用方案 · 自动搭配/)
    assert.match(await settings().locator('footer strong').innerText(), /预览 · 东方线装/)
    await chooseDefault('返回类别')
    const selectedClass = settings().locator('[data-cover-edition="5"]')
    assert(await selectedClass.evaluate(el => el === document.activeElement))
    await selectedClass.press('Enter')
    assert(await selectedPrint.evaluate(el => el === document.activeElement))
    assert(await visiblePrint())
    await changeSize('标准')
    await page.setViewportSize({ width: 1310, height: 780 })
    assert.equal(await settings().locator('.binding-results .ink-book-cover[data-edition="5"]').count(), 6)
    await chooseDefault('漫画')
    await chooseDefault('高级精装典藏')
    await applyDefault()
    assert.equal((await preferences()).defaults.comic[0].edition, 3)
    assert.equal((await preferences()).defaults.novel, undefined)
    await chooseDefault('小说')
    assert.equal(await settings().locator('.binding-results .ink-book-cover[data-edition="5"]').count(), 6)
    await applyDefault()
    assert.equal((await preferences()).defaults.novel[0].edition, 5)
    assert.deepEqual((await preferences()).books[lead.id], { series: 'wash', tone: 'plum' })
    const receipt=settings().getByRole('status')
    assert.match(await receipt.innerText(),/本次改变 [1-9]\d* 本，保留 \d+ 本/)
    assert(!await settings().getByText(/预计改变 0 本/).count())
    await chooseDefault('预览上次方案')
    assert.equal((await preferences()).defaults.novel[0].edition,5,'预览恢复不能直接应用')
    assert(await button(settings(),'确认恢复').evaluate(el=>el===document.activeElement))
    await chooseDefault('漫画')
    await chooseDefault('小说')
    await chooseDefault('放弃预览')
    assert.equal((await preferences()).defaults.novel[0].edition,5)
    await chooseDefault('预览上次方案')
    await chooseDefault('确认恢复')
    await receipt.filter({hasText:'已恢复上次方案'}).waitFor()
    assert.deepEqual((await preferences()).defaults.novel,[])
    await chooseDefault('混搭多款')
    await chooseDefault('古籍线装')
    await chooseDefault('漫画')
    await chooseDefault('小说')
    assert.equal(await button(settings(), '混搭多款').getAttribute('aria-pressed'), 'true')
    await chooseDefault('花卉图谱')
    await chooseDefault('极简文学文库')
    assert.equal(await settings().locator('.binding-types button>svg').count(), 1, '浏览不应冒充已加入混搭')
    await chooseDefault('中轴横排')
    await chooseDefault('漫画')
    await chooseDefault('小说')
    assert.equal(await settings().locator('.binding-types button>svg').count(), 2)
    assert.equal(await button(settings(), '极简文学文库').getAttribute('aria-pressed'), 'true')
    await chooseDefault('查看已选')
    const chosen = settings().locator('.binding-mix button[aria-pressed=true]')
    assert(await chosen.evaluate(el => el === document.activeElement))
    await chosen.press('Enter')
    assert(await button(settings(), '中轴横排').evaluate(el => el === document.activeElement))
    await chooseDefault('中轴横排')
    await chooseDefault('在书架中预览')
    await settings().locator('dialog[open] .bound-volume').first().waitFor()
    await chooseDefault('返回设置')
    await applyDefault()
    assert.deepEqual((await preferences()).defaults.novel.map(style => style.series), ['stitched', 'petal'])
    await page.close()
    page = await isolatedPage()
    assert.equal(await start(), 'wash')
    const others = page.locator('.books-item:not([data-book="' + lead.id + '"]) .books-cover .ink-book-cover')
    assert(await others.evaluateAll(nodes => nodes.length === 11 && nodes.every(e => ['stitched', 'petal'].includes(e.dataset.series))))
    await card().locator('.shelf-detail-trigger').click()
    const detail = page.locator('.shelf-detail[open]')
    await detail.locator('.detail-cover [data-series="wash"]').waitFor()
    await button(detail, '关闭书籍详情').click()

    // 只模拟本地文件选择器。预览、校验、保存副本和重新加载均走服务。
    async function preview() {
      await single()
      await page.evaluate(file => {
        window.__TAURI__ = { core: { invoke: async command => {
          if (command !== 'pick_book_cover') throw new Error('未预期的桌面调用')
          return file
        } } }
      }, picture)
      try {
        await tap('使用本地图片')
        await work().getByAltText('所选本地图片预览').evaluate(img => img.decode())
      } finally {
        await page.evaluate(() => { delete window.__TAURI__ })
      }
    }
    await preview()
    await save('取消')
    assert.equal((await current()).cover_url, null)
    await preview()
    await save()
    await cover().locator('img').evaluate(img => img.decode())
    assert.equal((await current()).cover_sha256, imageHash)
    assert.equal((await preferences()).books[lead.id], undefined)
    // 取景后跨类回来再微调，临时看一下原图不能回退到第一次离开时的焦点。
    await single()
    await mode(4)
    await work().getByLabel('原图取景').check()
    const focus = work().getByLabel('水平焦点')
    await focus.press('End')
    await mode(5)
    await mode(4)
    await focus.press('Home')
    await tap('使用原有图片')
    await mode(4)
    assert.equal(await focus.inputValue(), '0')
    await save('取消')
    assert.equal((await current()).cover_sha256, imageHash)
    await single()
    await tap('竹林剑影')
    await save()
    assert.equal(await cover().getAttribute('data-series'), 'bamboo')
    assert.equal((await preferences()).books[lead.id].insteadOf, imageHash)
    assert.equal((await current()).cover_sha256, imageHash)
    await single()
    await tap('使用原有图片')
    await save()
    await cover().locator('img').evaluate(img => img.decode())

    const grid = page.locator('.books-grid .books-item')
    assert.equal(await grid.first().getAttribute('data-book'), lead.id)
    await grid.first().locator('.books-cover').click({ modifiers: ['Control'] })
    await grid.nth(2).locator('.books-cover').click({ modifiers: ['Shift'] })
    const batch = page.locator('.books-batch-toolbar').filter({ hasText: '已选 3 本' })
    await button(batch, '封面工坊').click()
    await work().getByRole('status').filter({ hasText: '保留 1 张图片封面' }).waitFor()
    await tap('远征城堡')
    await tap('书架预览')
    assert.equal(await work().locator('.binding-wall [data-series="citadel"]').count(), 2)
    {
      // 偏好已写到本机、书库还未应答时，试装册数和两侧封面均保持提交前的样子。
      const pairState = () => work().locator('.wall-pair').evaluateAll(pairs =>
        pairs.map(pair => [...pair.querySelectorAll('.ink-book-cover')].map(el => [el.dataset.series, el.dataset.edition])))
      const pairBefore = await pairState()
      assert.equal(pairBefore.length, 2)
      assert(pairBefore.every(pair => pair.length === 2))
      let resume
      const held = new Promise(resolve => { resume = resolve })
      const target = origin + '/api/preferences'
      const delayCover = async route => {
        if (route.request().method() !== 'GET' && route.request().postData()?.includes(designKey)) await held
        await route.continue()
      }
      await page.route(target, delayCover)
      try {
        const sent = page.waitForRequest(r => r.url() === target && r.method() !== 'GET' && r.postData()?.includes(designKey))
        await tap('应用到 2 本')
        await sent
        await button(work(), '正在处理…').waitFor()
        await page.keyboard.press('Escape')
        assert.deepEqual(await pairState(), pairBefore)
        assert.match(await work().locator('.binding-title').innerText(), /批量 2 本/)
        assert.match(await work().getByRole('status').innerText(), /保留 1 张图片封面.*本次可调整 2 本/)
      } finally {
        resume()
        await page.unroute(target, delayCover)
      }
      await work().waitFor({ state: 'hidden' })
    }
    const overrides = (await preferences()).books
    assert.equal(overrides[lead.id], undefined)
    assert.equal(Object.values(overrides).filter(choice => choice.series === 'citadel').length, 2)
    const managed = await current()
    assert.equal(managed.cover_sha256, imageHash)
    assert.equal(hash(await (await page.request.get(origin + managed.cover_url)).body()), imageHash)
    assert.equal(hash(fs.readFileSync(source)), before)
    assert.equal(hash(fs.readFileSync(picture)), imageHash)

    // 先撤销整批并恢复，再修改其中一册。第二次撤销只应作用于未被单独改过的另一册。
    await button(batch, '封面工坊').click()
    await save('撤销 2 本')
    assert.deepEqual((await preferences()).books, {})
    await button(batch, '封面工坊').click()
    await save('撤销 2 本')
    assert.deepEqual((await preferences()).books, overrides)
    await page.keyboard.press('Escape')
    await batch.waitFor({ state: 'hidden' })
    const manual = await grid.nth(1).getAttribute('data-book')
    await grid.nth(1).locator('.books-cover').click({ button: 'right' })
    await button(page.locator('.shelf-context'), '封面工坊').click()
    await tap('松烟山水')
    await save()
    await grid.first().locator('.books-cover').click({ modifiers: ['Control'] })
    await grid.nth(2).locator('.books-cover').click({ modifiers: ['Shift'] })
    await button(batch, '封面工坊').click()
    await save('撤销 1 本')
    const after = (await preferences()).books
    assert.deepEqual(Object.keys(after), [manual])
    assert.equal(after[manual].series, 'wash')
    assert.equal((await current()).cover_sha256, imageHash)
    await button(batch, '封面工坊').click()
    await tap('保护明细')
    const selected = work().locator('.press-audit label').filter({hasText: '单独选款'})
    await selected.locator('input').check()
    await tap('继续设计 2 本')
    await tap('按各书重新搭配')
    await tap('预览 2 本')
    await save('应用到 2 本')
    assert.deepEqual((await preferences()).books, {})
    await page.keyboard.press('Escape')
    await batch.waitFor({ state: 'hidden' })
    await defaults()
    await chooseDefault('自动搭配')
    await applyDefault()
    assert.deepEqual((await preferences()).defaults.novel, [])
    assert.equal((await preferences()).defaults.comic[0].edition, 3)
    assert.deepEqual((await preferences()).books, {})
    assert.deepEqual((await preferences()).favorites, [])

    // 工坊已保存的是图片。短暂取图失败只回退画面，不替换记录；换一个上下文后应能再次看到图片。
    await page.close()
    page = await isolatedPage()
    const paint = origin + managed.cover_url
    let failed = 0
    await page.route(paint, route => {
      failed++
      return route.fulfill({ status: 404, body: '' })
    })
    await page.goto(origin)
    await page.locator('.ink-lead .ink-book-cover[data-series="' + initial + '"]').waitFor()
    await openGrid()
    await card().locator('.ink-book-cover[data-series="' + initial + '"]').waitFor()
    assert(failed > 0)
    assert.equal((await current()).cover_sha256, imageHash)
    assert.deepEqual((await preferences()).books, {})
    assert.deepEqual((await preferences()).favorites, [])
    await page.close()
    page = await isolatedPage()
    await page.goto(origin)
    await page.locator('.ink-lead .ink-book-cover img').evaluate(img => img.decode())

    // 书库隐私设置在首屏生效，隐藏的封面不发起取图，也不把真实标题写入图案。
    await page.close()
    page = await isolatedPage()
    let coverRequests = 0
    page.on('request', request => {
      if (new URL(request.url()).pathname === '/api/books/' + lead.id + '/cover') coverRequests++
    })
    await page.route('**/api/preferences', async route => {
      if (route.request().method() !== 'GET') return route.continue()
      const response = await route.fetch()
      const data = await response.json()
      data.items['inkdesk.privacy'] = { works: { [lead.id]: { hideCover: true } } }
      await route.fulfill({ response, json: data })
    })
    await page.goto(origin)
    await page.locator('.ink-lead .bound-private').waitFor()
    assert.equal(await page.locator('.ink-lead .lead-cover img,.ink-lead .lead-cover svg').count(), 0)
    await openGrid()
    await cover().locator('.cover-hidden').waitFor()
    assert.equal(await cover().locator('text,img').count(), 0)
    assert.equal(coverRequests, 0)
    assert.deepEqual(problems, [])
    console.log('封面工坊通过，已验取消、失败重试、跨上下文同步、混合选款、缺图回退、图片恢复、批量保护和隐藏封面。')
  } finally {
    await browser.close()
  }
}

test().catch(error => { console.error(error); process.exitCode = 1 })
