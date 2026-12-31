// 只允许 smoke.py 启动的独立空库。真实导入和写入，末段通过替换目录元数据模拟来源撤下。
const assert = require('node:assert/strict')
const fs = require('node:fs')
const { resolve, join } = require('node:path')
const { chromium } = require('playwright-core')

async function run() {
  const [, , origin, root] = process.argv
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
  assert(root && resolve(root) === fs.realpathSync(root))
  const browser = await chromium.launch({ channel: 'msedge', headless: true })
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, locale: 'zh-CN' })
    const errors = []
    page.setDefaultTimeout(10000)
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/*', route => {
      const url = new URL(route.request().url())
      return url.origin === origin || ['data:', 'blob:'].includes(url.protocol) ? route.continue() : route.abort()
    })
    const api = async (path, data) => {
      const result = await page.request.fetch(origin + '/api' + path, {
        method: data ? 'POST' : 'GET', data, headers: { Origin: origin }
      })
      assert(result.ok(), path + ' ' + result.status())
      return result.json()
    }
    const boot = await api('/bootstrap')
    assert.equal(resolve(boot.data_root), resolve(root))
    assert.equal((await api('/comics')).items.length, 0)
    assert.equal((await api('/books')).items.length, 0)
    const work = fs.mkdtempSync(join(root, 'comic-fixture-'))
    const button = name => page.getByRole('button', { name, exact: true }).first()
    const go = async () => {
      await page.goto(origin)
      await page.locator('.folio-masthead').getByRole('button', { name: '漫画', exact: true }).click()
      await button('视图').click()
      await button('切换宫格').click()
      await page.locator('.cm-main').waitFor()
    }
    const close = async () => {
      await page.mouse.move(600, 5)
      await button('返回漫画空间').click()
      await page.locator('.cm-grid').waitFor()
    }
    await go()
    const importer = button('导入漫画')
    await importer.press('Enter')
    const dialog = page.getByRole('dialog', { name: '导入漫画' })
    await dialog.waitFor()
    assert(await button('选择文件').evaluate(el => document.activeElement === el))
    for (const key of ['Tab', 'Shift+Tab']) {
      for (let i = 0; i < 16; i++) {
        await page.keyboard.press(key)
        assert(await dialog.evaluate(el => el.contains(document.activeElement)))
      }
    }
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'hidden' })
    assert(await importer.evaluate(el => el === document.activeElement))

    async function fixture(group, strip = false, wide = false) {
      const folder = join(work, '编号画册' + group)
      fs.mkdirSync(folder)
      for (let chapter = 1; chapter <= (strip ? 1 : 3); chapter++) {
        const path = join(folder, '第' + chapter + '话')
        fs.mkdirSync(path)
        const pages = await page.evaluate(({ group, chapter, strip, wide }) => {
          const canvas = document.createElement('canvas')
          canvas.width = wide ? 880 : strip ? 720 : 300
          canvas.height = strip ? 5400 : 440
          const ctx = canvas.getContext('2d')
          return Array.from({ length: strip ? 4 : 7 }, (_, i) => {
            ctx.fillStyle = 'rgb(' + [group * 40, chapter * 60, (i + 1) * 30].join(',') + ')'
            ctx.fillRect(0, 0, canvas.width, canvas.height)
            if (wide) {
              ctx.fillStyle = '#b24328'
              ctx.fillRect(canvas.width / 2, 0, canvas.width / 2, canvas.height)
            }
            ctx.fillStyle = 'white'
            ctx.font = 'bold 44px sans-serif'
            ctx.fillText(chapter + ' / ' + (i + 1), 30, 100)
            return canvas.toDataURL('image/png').split(',')[1]
          })
        }, { group, chapter, strip, wide })
        pages.forEach((data, i) => fs.writeFileSync(join(path, (i + 1) + '.png'), Buffer.from(data, 'base64'), { flag: 'wx' }))
      }
      const preview = await api('/comics/import/preview', { paths: [folder] })
      assert.equal(preview.items.length, 1)
      const { ids } = await api('/comics/import/confirm', { token: preview.token, mode: 'link', items: preview.items })
      assert.equal(ids.length, 1)
      const detail = () => api('/comics/detail/' + ids[0])
      const open = async () => {
        await go()
        await page.locator('.cm-grid [data-comic="' + ids[0] + '"] .cm-cover').click()
      }
      return { id: ids[0], open, detail }
    }
    async function image(group, chapter, number) {
      const key = (chapter - 1) + '-' + (number - 1)
      const selector = '.cr-image[data-key="' + key + '"] img'
      await page.waitForFunction(s => {
        const img = document.querySelector(s)
        if (!img?.complete || !img.naturalWidth || getComputedStyle(img).visibility !== 'visible') return false
        const rect = img.closest('.cr-image').getBoundingClientRect()
        return rect.bottom > 0 && rect.top < innerHeight && rect.left < innerWidth && rect.right > 0
      }, selector)
      const marker = await page.locator(selector).first().evaluate(img => {
        const ctx = document.createElement('canvas').getContext('2d')
        ctx.drawImage(img, 0, 0)
        return [...ctx.getImageData(5, 5, 1, 1).data]
      })
      assert.deepEqual(marker, [group * 40, chapter * 60, number * 30, 255])
    }

    const holdImageLoad = key => page.evaluate(key => {
      function hold(event) {
        const image = event.target
        if (!(image instanceof HTMLImageElement) || image.dataset.page !== key) return
        event.stopImmediatePropagation()
        document.removeEventListener('load', hold, true)
      }
      document.addEventListener('load', hold, true)
    }, key)
    const progressPath = '**/api/comics/progress'
    for (const group of [1, 2, 3]) {
      const { id, open, detail } = await fixture(group)
      const batches = new Map()
      let dropped
      const observe = request => {
        if (!request.url().endsWith('/api/comics/progress')) return
        const body = request.postDataJSON()
        if (body.id !== id) return
        assert.equal(body.generation, boot.generation)
        assert(body.request_id)
        if (batches.has(body.request_id)) assert.deepEqual(body, batches.get(body.request_id))
        batches.set(body.request_id, body)
      }
      page.on('request', observe)
      if (group > 1) {
        await page.route(progressPath, async route => {
          const body = route.request().postDataJSON()
          if (!body.finished || dropped) return route.continue()
          dropped = body
          if (group === 3) assert((await route.fetch()).ok())
          await route.abort()
        })
      }
      await open()
      await image(group, 1, 1)
      await page.keyboard.press('End')
      await image(group, 1, 7)
      if (group > 1) await page.waitForTimeout(1150)
      await page.keyboard.press('ArrowRight')
      await image(group, 2, 1)
      if (group > 1) {
        const retry = button('进度保存失败，点击重试')
        await retry.waitFor()
        assert(dropped.finished)
        const replay = page.waitForRequest(r => r.url().endsWith('/api/comics/progress') && r.postDataJSON().request_id === dropped.request_id)
        await retry.click()
        assert.deepEqual((await replay).postDataJSON(), dropped)
        await retry.waitFor({ state: 'hidden' })
        await page.unroute(progressPath)
      }
      await close()
      const second = await detail()
      assert.equal(second.chapters[0].is_read, 1)
      assert.deepEqual([second.progress.chapter_id, second.progress.page], [second.chapters[1].id, 0])
      assert.equal(second.seconds, [...batches.values()].reduce((sum, batch) => sum + batch.seconds, 0))
      page.off('request', observe)
      await open()
      await image(group, 2, 1)
      for (const n of [2, 3, 4]) {
        await page.keyboard.press('ArrowRight')
        await image(group, 2, n)
      }
      if (group === 1) {
        assert.equal(await button('返回原处').count(), 0, '普通翻页不建立查阅记录')
        await page.mouse.move(650, 5)
        await button('书签').click()
        await page.getByLabel('书签备注', { exact: true }).fill('保留灯塔的记号')
        await button('添加书签').click()
        await button('移除书签').click()
        const remove = page.getByRole('dialog', { name: '移除书签和备注？' })
        await remove.waitFor()
        assert(await remove.getByRole('button', { name: '取消' }).evaluate(el => el === document.activeElement))
        await page.keyboard.press('Escape')
        assert.equal((await detail()).bookmarks[0].note, '保留灯塔的记号')
      }
      await close()
      const saved = await detail()
      assert.deepEqual([saved.progress.chapter_id, saved.progress.page], [saved.chapters[1].id, 3])
      await open()
      await image(group, 2, 4)
      await close()

      if (group === 1) {
        // 从主封面选话，命中已在读的同一话必须恢复到原页。
        const lead = page.locator('.cm-grid .cm-lead')
        const chooseChapter = lead.getByRole('button', { name: '选话', exact: true })
        await chooseChapter.press('Enter')
        const chapterSearch = page.locator('.cd-search input')
        await chapterSearch.fill('第')
        const matches = page.locator('.cd-chapters > button')
        assert.equal(await matches.count(), 3)
        await chapterSearch.press('Shift+F3')
        assert(await matches.last().evaluate(el => el === document.activeElement))
        await page.keyboard.press('F3')
        assert(await matches.first().evaluate(el => el === document.activeElement), '目录循环定位只移动焦点，不跳转漫画')
        await chapterSearch.fill('２')
        assert.equal(await page.locator('.cd-chapters > button').count(), 1)
        await chapterSearch.dispatchEvent('keydown', { key: 'Enter', isComposing: true })
        assert(await chapterSearch.isVisible())
        await chapterSearch.press('Enter')
        await image(1, 2, 4)
        assert.equal(await page.locator('.cr-pages').innerText(), '4 / 7 页')
        const quickMode = page.getByLabel('切换阅读模式', { exact: true })
        await quickMode.selectOption('single')
        await button('阅读设置').click()
        assert.equal(await button('单页').getAttribute('aria-pressed'), 'true')
        await button('关闭阅读设置').click()
        await page.keyboard.press('Control+g')
        const input = page.getByLabel('输入页码', { exact: true })
        await input.fill('8')
        await input.press('Enter')
        await page.getByText('请输入 1 至 7 之间的页码', { exact: true }).waitFor()
        await input.press('Escape')
        assert.equal(await page.locator('.cr-pages').innerText(), '4 / 7 页')
        await button('跳转到指定页').click()
        await input.fill('６')
        await input.press('Enter')
        await image(1, 2, 6)
        const revisit = button('返回原处')
        const leave = page.locator('.cr-nav button').first()
        assert.equal((await leave.innerText()).trim(), await leave.getAttribute('aria-label'), '退出漫画与查阅返回不能都是无字箭头')
        await revisit.click()
        await image(1, 2, 4)
        assert.equal(await revisit.count(), 0, '返回点仅使用一次')
        await button('切换双页').click()
        await image(1, 2, 4)
        await image(1, 2, 5)
        assert.equal(await page.locator('.cr-pages').innerText(), '4–5 / 7 页')
        assert(await page.locator('.cr-viewport').evaluate(box => {
          const viewport = box.getBoundingClientRect()
          const pages = [...box.querySelectorAll('.cr-image')].map(node => node.getBoundingClientRect())
          return pages.length === 2 && pages[0].right <= pages[1].left + 1 &&
            pages.every(r => Math.abs(r.width / r.height - 300 / 440) < .005 &&
              r.left >= viewport.left - 1 && r.top >= viewport.top - 1 &&
              r.right <= viewport.right + 1 && r.bottom <= viewport.bottom + 1)
        }), '整页双页模式保留原图比例，两页都在工具栏之间')
        await button('切换翻页方向').click()
        await page.waitForFunction(() => {
          const pages = document.querySelectorAll('.cr-viewport.cr-reversed .cr-image')
          return pages.length === 2 && pages[0].getBoundingClientRect().left > pages[1].getBoundingClientRect().left
        })
        await button('切换翻页方向').click()
        await button('适宽').click()
        assert.equal(await button('适宽').getAttribute('aria-pressed'), 'true')
        await button('适宽').click()
        assert.equal(await button('适宽').getAttribute('aria-pressed'), 'false')
        await button('切换单页').click()
        assert.equal(await quickMode.inputValue(), 'single')
        await quickMode.selectOption('spread')
        await button('目录').click()
        await button('本话缩略图').click()
        await button('跳至第 6 页').click()
        await image(1, 2, 6)
        await page.keyboard.press('Alt+ArrowLeft')
        await image(1, 2, 4)
        await quickMode.selectOption('single')
        await image(1, 2, 4)
        // 命中过预载的第 6 页，像素已显示，但 load 通知还未到组件时立刻跨话查阅。
        await holdImageLoad('1-5')
        await page.keyboard.press('Control+g')
        await input.fill('6')
        await input.press('Enter')
        await image(1, 2, 6)
        assert.equal(await page.locator('.cr-image[data-key="1-5"] .cr-placeholder').count(), 1)
        await page.keyboard.press('Control+f')
        const search = page.locator('.cr-search input')
        await search.fill('第')
        await search.press('F3')
        const results = page.locator('.cr-episodes > button')
        assert(await results.first().evaluate(el => el === document.activeElement))
        await page.keyboard.press('Shift+F3')
        assert(await results.last().evaluate(el => el === document.activeElement))
        await page.keyboard.press('ArrowUp')
        assert(await results.nth(1).evaluate(el => el === document.activeElement))
        await search.fill('＃３')
        assert.equal(await page.locator('.cr-episodes > button').count(), 1)
        await search.press('Enter')
        await image(1, 3, 1)
        assert(await page.locator('.cr-viewport').evaluate(el => el === document.activeElement), '选话后应将键盘焦点交回漫画画面')
        await page.keyboard.press('ArrowRight')
        await image(1, 3, 2)
        await page.keyboard.press('Alt+ArrowLeft')
        await image(1, 2, 6)
        await page.mouse.move(600, 5)
        await button('书签').click()
        await page.locator('.cr-mark-row button:first-child').click()
        await image(1, 2, 4)
        assert.equal(await page.locator('.cr-top .quiet-label').innerText(), '回顾')
        assert(await button('从此处续读').isVisible())
        await revisit.click()
        await image(1, 2, 6)
        assert.equal(await page.locator('.cr-top .quiet-label').count(), 0, '回到查阅前的位置应恢复正常续读')
        await button('书签').click()
        await button('添加书签').click()
        const noNote = page.locator('.cr-mark-row').filter({ hasText: '第 6 页' })
        const remove = noNote.getByRole('button', { name: '移除书签' })
        await remove.click()
        const confirm = page.getByRole('dialog', { name: '移除书签？', exact: true })
        await confirm.waitFor()
        await page.keyboard.press('Escape')
        assert.equal((await detail()).bookmarks.length, 2, '取消删除后无备注书签仍保留')
        await remove.click()
        await confirm.getByRole('button', { name: '确认移除' }).click()
        await noNote.waitFor({ state: 'detached' })
        assert.equal((await detail()).bookmarks[0].note, '保留灯塔的记号')
        await page.keyboard.press('Control+f')
        await search.fill('#3')
        await search.press('Enter')
        await image(1, 3, 1)
        await page.mouse.move(600, 5)
        await button('返回漫画空间').click()
        await chapterSearch.waitFor()
        await button('返回漫画空间').click()
        await lead.waitFor()
        await page.waitForFunction(() => document.activeElement === document.querySelector('.cm-lead .cm-choose') && document.activeElement !== document.body)
        assert(await chooseChapter.evaluate(el => el === document.activeElement), '键盘进入详情再返回应保留选话按钮焦点')
        const jumped = await detail()
        assert.deepEqual([jumped.progress.chapter_id, jumped.progress.page], [jumped.chapters[2].id, 0])
      }
    }
    const strip = await fixture(4, true)
    await strip.open()
    await image(4, 1, 1)
    const stripTop = () => page.waitForFunction(() => Math.abs(document.querySelector('.cr-viewport').scrollTop - 560) < 2)
    await page.locator('.cr-viewport').evaluate(async el => {
      await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))
      el.scrollTop = 560
    })
    await stripTop()
    // 立即跳页，不能依赖 scroll 事件或防抖保存先到达。
    await page.keyboard.press('Control+g')
    const pageNumber = page.getByLabel('输入页码', { exact: true })
    await pageNumber.fill('3')
    await pageNumber.press('Enter')
    await image(4, 1, 3)
    await page.keyboard.press('Alt+ArrowLeft')
    await stripTop()
    await close()
    assert((await strip.detail()).progress.offset > 0, '记录返回处的条漫图内位置')
    await strip.open()
    await image(4, 1, 1)
    await stripTop()
    assert.equal(await button('返回原处').count(), 0, '查阅返回点不跨会话保留')
    for (const n of [2, 3, 4]) {
      await page.keyboard.press('ArrowRight')
      await image(4, 1, n)
    }
    await page.keyboard.press('ArrowRight')
    await page.getByText('已是最后一张，还可向下阅读', { exact: true }).waitFor()
    assert.equal((await strip.detail()).chapters[0].is_read, 0)
    const completed = page.waitForResponse(r => r.url().endsWith('/api/comics/progress') && r.request().postDataJSON().finished)
    await page.locator('.cr-viewport').evaluate(async el => {
      await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))
      el.scrollTop = el.scrollHeight
    })
    assert((await completed).ok())
    await close()
    assert.equal((await strip.detail()).chapters[0].is_read, 1)
    const narrow = await fixture(5)
    const narrowDetail = await narrow.detail()
    const firstImage = origin + '/api/comics/chapters/' + encodeURIComponent(narrowDetail.chapters[0].id) + '/pages/0'
    await page.setViewportSize({ width: 830, height: 580 })
    await page.route(firstImage, route => route.fulfill({ status: 503, body: '测试图片载入失败' }))
    await narrow.open()
    const retryImage = page.locator('.cr-placeholder').getByRole('button', { name: '重新加载' })
    await retryImage.waitFor()
    await page.mouse.move(370, 5)
    await button('阅读设置').click()
    await button('纵向连续').click()
    await button('关闭阅读设置').click()
    const enlarge = page.locator('.cr-zoom').getByRole('button', { name: '放大', exact: true })
    await enlarge.click()
    await page.mouse.move(300, 240)
    // 故障跨越至少两个计时周期，重试后不得补记停留时长。
    await page.waitForTimeout(2150)
    assert(await retryImage.evaluate(el => {
      const box = el.getBoundingClientRect()
      return box.top >= 0 && box.bottom <= innerHeight && box.left >= 0 && box.right <= innerWidth
    }), '长图加载失败时无需盲目下滚就可以重试')
    await page.unroute(firstImage)
    const firstSave = page.waitForRequest(r => r.url().endsWith('/api/comics/progress') && r.postDataJSON().id === narrow.id)
    const retryAt = Date.now()
    await retryImage.click()
    await image(5, 1, 1)
    const saved = (await firstSave).postDataJSON()
    assert(saved.seconds <= Math.ceil((Date.now() - retryAt) / 1000), '图片读取失败期间不能累计阅读时长')

    await page.mouse.move(360, 5)
    await page.mouse.move(360, 240)
    await page.keyboard.press('Escape')
    await page.locator('.cr-top.hidden').waitFor({ state: 'attached' })
    await page.keyboard.press('Tab')
    await page.locator('.cr-top:not(.hidden)').waitFor()
    await page.keyboard.press('Control+f')
    const filter = page.getByLabel('搜索章节', { exact: true })
    await filter.fill('没有这一话')
    await button('清空搜索').click()
    assert(await filter.evaluate(el => el === document.activeElement && !el.value))
    await filter.fill('第 2 话')
    const found = page.locator('.cr-list>button')
    assert.equal(await found.count(), 1)
    await found.click()
    await image(5, 2, 1)

    await page.mouse.move(370, 5)
    await button('阅读设置').click()
    await button('横向连续').click()
    await button('从左向右').click()
    await button('关闭阅读设置').click()
    await image(5, 2, 2)
    // 进度在本话第一页，鼠标却位于右边第二页内。放大后指针仍应指向同一画面。
    const secondPage = page.locator('.cr-image[data-key="1-1"]')
    const box = await secondPage.boundingBox()
    const x = Math.floor(box.x + box.width / 2)
    const at = (x - box.x) / box.width
    await page.mouse.move(x, 270)
    await page.keyboard.down('Control')
    await page.mouse.wheel(0, -120)
    await page.keyboard.up('Control')
    await page.waitForFunction(width => document.querySelector('.cr-image[data-key="1-1"]').offsetWidth > width + 1, box.width)
    const after = await secondPage.boundingBox()
    assert(Math.abs(after.x + after.width * at - x) < 2, '相邻页缩放应当保持指针下的图内位置')
    await page.mouse.move(370, 5)
    for (let i = 0; i < 3; i++) await enlarge.click()
    const viewport = page.locator('.cr-viewport')
    const top = await viewport.evaluate(el => el.scrollTop)
    await page.keyboard.press('ArrowDown')
    await page.waitForFunction(before => document.querySelector('.cr-viewport').scrollTop > before, top)
    const center = () => viewport.evaluate(el => {
      const rect = el.querySelector('[data-key="1-0"]').getBoundingClientRect()
      return (el.getBoundingClientRect().top + el.clientHeight / 2 - rect.top) / rect.height
    })
    const anchor = await center()
    await enlarge.click()
    assert(Math.abs(await center() - anchor) < 0.01, '继续放大时不能把横向连续画面重置到顶部')
    const left = await viewport.evaluate(el => el.scrollLeft)
    await page.keyboard.press('Control+g')
    await pageNumber.fill('5')
    await pageNumber.press('Enter')
    await image(5, 2, 5)
    await page.keyboard.press('Alt+ArrowLeft')
    await image(5, 2, 1)
    assert(Math.abs(await viewport.evaluate(el => el.scrollLeft) - left) < 2, '横向连续查阅后返回同一水平位置')
    assert(Math.abs(await center() - anchor) < 0.01, '横向连续查阅后仍能看见放大的图内位置')
    await close()

    // 回到曾读过、但已卸载的图片时，缓存的尺寸不能当成本次载入成功。
    const historic = await fixture(6)
    await historic.open()
    await image(6, 1, 1)
    await page.mouse.move(350, 4)
    await button('阅读设置').click()
    await button('单页').click()
    await button('关闭阅读设置').click()
    const selectPage = value => page.getByLabel('章节页码', { exact: true }).evaluate((el, n) => {
      el.value = String(n)
      el.dispatchEvent(new Event('input', { bubbles: true }))
      el.dispatchEvent(new Event('change', { bubbles: true }))
    }, value)
    const fifth = page.waitForResponse(r => r.url().endsWith('/api/comics/progress') &&
      r.request().postDataJSON().id === historic.id && r.request().postDataJSON().page === 4)
    await selectPage(5)
    await image(6, 1, 5)
    await fifth
    await page.locator('img[data-page="0-0"]').waitFor({ state: 'detached' })
    await page.requestGC()
    const historicImage = origin + '/api/comics/chapters/' + encodeURIComponent((await historic.detail()).chapters[0].id) + '/pages/0'
    let release
    const held = new Promise(done => { release = done })
    await page.route(historicImage, async route => {
      await held
      await route.fulfill({ status: 503, body: '测试重读失败' })
    })
    try {
      await selectPage(1)
      await page.locator('.cr-image[data-key="0-0"] .cr-placeholder[role=status]').waitFor()
      await page.waitForTimeout(1100)
      assert.equal((await historic.detail()).progress.page, 4, '不能保存未读到的历史页')
    } finally { release() }
    await retryImage.waitFor()
    assert.equal(await button('返回原处').count(), 1, '目标图失败时仍能回到上一张可读图')
    await close()
    assert.equal((await historic.detail()).progress.page, 4)
    await page.unroute(historicImage)

    // 返回时第 6 页和第 5 页先后在写入，期间读到第 4 页，最后一笔也要按实际画面保存。
    const start = await historic.detail()
    const writes = []
    let releaseSave, releaseFollowing
    const saving = new Promise(done => { releaseSave = done })
    const following = new Promise(done => { releaseFollowing = done })
    const holdSave = async route => {
      const body = route.request().postDataJSON()
      if (body.id === historic.id) {
        writes.push(body)
        if (body.page === 5) await saving
        if (body.page === 4 && writes.some(row => row.page === 5)) await following
      }
      await route.continue()
    }
    await page.route(progressPath, holdSave)
    await historic.open()
    await image(6, 1, 5)
    const sixth = page.waitForRequest(r => r.url().endsWith('/api/comics/progress') &&
      r.postDataJSON().id === historic.id && r.postDataJSON().page === 5)
    try {
      await page.keyboard.press('ArrowRight')
      await image(6, 1, 6)
      await page.mouse.move(350, 4)
      await button('返回漫画空间').click()
      await sixth
      await page.keyboard.press('ArrowLeft')
      await image(6, 1, 5)
      const another = page.waitForRequest(r => r.url().endsWith('/api/comics/progress') &&
        r.postDataJSON().id === historic.id && r.postDataJSON().page === 4)
      releaseSave()
      await another
      await page.keyboard.press('ArrowLeft')
      await image(6, 1, 4)
    } finally { releaseSave(); releaseFollowing() }
    await page.locator('.cm-grid').waitFor()
    await page.unroute(progressPath, holdSave)
    const returned = await historic.detail()
    assert.equal(returned.progress.page, 3, '退出等待期间连续翻页，按最后看到的画页续读')
    assert.deepEqual(writes.slice(-3).map(row => row.page), [5, 4, 3])
    assert.equal(new Set(writes.map(row => row.request_id)).size, writes.length)
    assert.equal(returned.seconds - start.seconds, writes.reduce((sum, row) => sum + row.seconds, 0))

    // 缓存图已真实呈现，组件的 load 处理尚未执行。返回原处立即退出仍要记住已显示的画页。
    await historic.open()
    await image(6, 1, 4)
    await page.keyboard.press('ArrowRight')
    await image(6, 1, 5)
    const second = page.waitForResponse(r => r.url().endsWith('/api/comics/progress') &&
      r.request().postDataJSON().id === historic.id && r.request().postDataJSON().page === 1)
    await selectPage(2)
    await image(6, 1, 2)
    assert((await second).ok())
    assert.equal((await historic.detail()).progress.page, 1)
    await holdImageLoad('0-4')
    await page.keyboard.press('Alt+ArrowLeft')
    await image(6, 1, 5)
    assert.equal(await page.locator('.cr-image[data-key="0-4"] .cr-placeholder').count(), 1)
    await close()
    const resumed = await historic.detail()
    assert.equal(resumed.progress.page, 4, '已显示的返回页不应被未到达的 load 回调丢掉')
    assert.equal(resumed.chapters[0].is_read, 0)
    await historic.open()
    await image(6, 1, 5)
    await close()

    const shelf = page.locator('.cm-main')
    const folder = async label => {
      const panel = page.locator('#cm-organizer')
      if (!await panel.isVisible()) await button('漫画分类与分组').click()
      await panel.getByRole('button', { name: new RegExp('^' + label) }).first().click()
      if (await panel.isVisible()) await button('漫画分类与分组').click()
    }
    const covers = shelf.locator('.cm-grid .cm-cover')
    await page.setViewportSize({ width: 1280, height: 1024 })
    await folder('离线漫画')
    await page.waitForFunction(() => {
      const row = [...document.querySelectorAll('.cm-grid .cm-cover')].map(el => el.getBoundingClientRect())
      return row.length === 6 && row.every(r => Math.abs(r.top - row[0].top) < 1 && Math.abs(r.width / r.height - .75) < .005)
    })
    assert(await covers.evaluateAll(items => items.every(el => getComputedStyle(el.querySelector('img')).objectFit === 'contain')))
    await covers.first().press('ArrowRight')
    assert(await covers.nth(1).evaluate(el => el === document.activeElement))
    await folder('我的收藏')
    await shelf.getByText('这里还没有漫画').waitFor()
    await folder('全部漫画')
    await page.setViewportSize({ width: 830, height: 580 })
    await page.waitForFunction(() => document.querySelector('.cm-main').scrollHeight > document.querySelector('.cm-main').clientHeight)

    // 最近阅读排序会改变封面位置。鼠标返回仍应停留在进入阅读前浏览的那一屏。
    const lastCover = shelf.locator('.cm-grid .cm-cover').last()
    await shelf.evaluate(el => { el.scrollTop = el.scrollHeight })
    await lastCover.scrollIntoViewIfNeeded()
    const beforeReading = await shelf.evaluate(el => el.scrollTop)
    assert(beforeReading > 0)
    await lastCover.click()
    await page.waitForFunction(() => [...document.querySelectorAll('.cr-image img')].some(img => img.complete && img.naturalWidth))
    const reloaded = page.waitForResponse(r => r.url().endsWith('/api/comics'))
    await close()
    await (await reloaded).finished()
    await page.waitForFunction(y => Math.abs(document.querySelector('.cm-main').scrollTop - y) < 3, beforeReading)

    // 沿用真实导入的书页、书签与进度接口，在书架与目录元数据里模拟来源改名、撤下和页图改版。
    const chapters = (await historic.detail()).chapters
    const [live, copy, gone] = chapters
    for (const [chapter_id, note] of [[copy.id, '保留本地副本'], [gone.id, '保留撤下话的备注']]) {
      await api('/comics/bookmarks', { id: historic.id, chapter_id, generation: boot.generation, page: 3, note })
    }
    const preserved = (await historic.detail()).progress
    const requests = []
    const recorded = r => {
      const url = new URL(r.url())
      if (url.pathname.includes('/api/comics/chapters/')) requests.push(url.pathname)
    }
    page.on('request', recorded)
    const detailUrl = origin + '/api/comics/detail/' + historic.id
    let allGone = false, revised = false
    const catalogUrl = origin + '/api/comics'
    await page.route(catalogUrl, async route => {
      const response = await route.fetch()
      const data = await response.json()
      const sample = data.items.find(item => item.id === historic.id)
      data.items = [{ ...sample, source: 'network', status: 'reading', count: revised ? 3 : allGone ? 0 : 1,
        read_count: 0, downloads: 1, withdrawn: revised ? 0 : allGone ? 3 : 2, archived_downloads: revised ? 0 : 1 }]
      await route.fulfill({ response, json: data })
    })
    await page.route(detailUrl, async route => {
      const response = await route.fetch()
      const data = await response.json()
      data.source = 'network'
      data.progress = { chapter_id: gone.id, page: 3, offset: 0 }
      data.chapters = [
        { ...live, source: 'network', title: '第1话 新题名', missing: Number(allGone), downloaded: 0, is_read: 0 },
        { ...copy, source: 'network', missing: Number(!revised), revised: Number(revised), downloaded: 1, is_read: 1 },
        { ...gone, source: 'network', missing: Number(!revised), revised: Number(revised), downloaded: 0, is_read: 0 }
      ]
      data.settings = { ...data.settings, mode: 'single', autoHide: false, pin: false }
      await route.fulfill({ response, json: data })
    })
    const sampledCard = page.locator('.cm-grid [data-comic="' + historic.id + '"]')
    await go()
    await sampledCard.waitFor()
    assert.match(await sampledCard.innerText(), /保留 1 话副本/)
    assert.doesNotMatch(await sampledCard.innerText(), /全部离线/)
    await sampledCard.locator('.cm-cover').click()
    const overview = page.locator('.cd-overview')
    await overview.waitFor()
    assert.match(await overview.innerText(), /已读\s*0\s*\/\s*1 话/)
    assert.equal(await overview.locator('progress').getAttribute('max'), '1')
    assert.match(await page.locator('.cd-latest').innerText(), /新题名/)
    assert(await page.locator('.cd-read').isDisabled())
    assert.equal(await page.locator('.comic-reader').count(), 0)
    assert.deepEqual((await historic.detail()).progress, preserved)
    const retired = page.locator('.cd-archive-note button')
    await retired.click()
    const rows = page.locator('.cd-chapters > button')
    assert.equal(await rows.count(), 2)
    assert.match(await rows.first().innerText(), /离线可读/)
    assert.equal(await rows.last().getAttribute('aria-disabled'), 'true')
    await button('批量选择').click()
    await rows.first().click()
    assert(await button('读到此处').isDisabled())
    await button('取消选择').click()
    await retired.click()
    await button('书签').click()
    assert(await page.locator('.cd-record').filter({ hasText: '保留撤下话的备注' }).isDisabled())
    await button('章节目录').click()
    await page.locator('.cd-latest').click()
    await image(6, 1, 1)
    assert(await button('下一话').isDisabled())
    await page.keyboard.press('End')
    await image(6, 1, 7)
    await page.keyboard.press('ArrowRight')
    await page.getByText('已读至最新话', { exact: true }).waitFor()
    const displayMode = page.getByLabel('切换阅读模式', { exact: true })
    await displayMode.selectOption('strip')
    await page.locator('.cr-image[data-key="0-5"]').waitFor({ state: 'attached' })
    assert.equal(await page.locator('.cr-image:not([data-key^="0-"])').count(), 0)
    await displayMode.selectOption('single')
    await image(6, 1, 7)
    assert(!requests.some(url => url.includes(copy.id) || url.includes(gone.id)), '到达最后一话不能自动读取已撤下的话')
    await page.keyboard.press('Control+f')
    const search = page.locator('.cr-search input')
    await search.fill('#3')
    await search.press('Enter')
    assert.equal(await page.locator('.cr-episodes button').getAttribute('aria-disabled'), 'true')
    await image(6, 1, 7)
    await button('书签').click()
    assert(await page.locator('.cr-mark-row').filter({ hasText: '保留撤下话的备注' }).locator('button').first().isDisabled())
    await page.locator('.cr-mark-row').filter({ hasText: '保留本地副本' }).locator('button').first().click()
    await image(6, 2, 4)
    assert.match(await page.locator('.cr-top strong').textContent(), /离线副本/)
    assert(await button('下一话').isDisabled())
    await page.keyboard.press('Alt+ArrowLeft')
    await image(6, 1, 7)
    await button('返回漫画空间').click()
    await overview.waitFor()
    assert(!requests.some(url => url.includes(gone.id)), '没有离线副本的撤下话不能发起原图或缩略图请求')
    assert.equal((await historic.detail()).bookmarks.length, 2)
    allGone = true
    await go()
    await sampledCard.waitFor()
    assert.equal(await sampledCard.locator('progress').count(), 0)
    assert.doesNotMatch(await sampledCard.innerText(), /0 \/ 0/)
    await sampledCard.locator('.cm-cover').click()
    await retired.waitFor()
    assert.equal(await page.locator('.cd-latest,.cd-overview progress').count(), 0)
    assert.equal(await rows.count(), 3)
    await rows.filter({ hasText: '离线可读' }).click()
    await image(6, 2, 1)
    await button('返回漫画空间').click()
    await retired.waitFor()
    allGone = false
    revised = true
    await historic.open()
    await overview.waitFor()
    assert(await page.locator('.cd-latest').isDisabled())
    assert.equal(await rows.filter({ hasText: '待核对' }).getAttribute('aria-disabled'), 'true')
    await rows.filter({ hasText: '本机旧版' }).click()
    await image(6, 2, 1)
    assert.match(await page.locator('.cr-top strong').textContent(), /本机旧版/)
    assert(await button('下一话').isDisabled())
    assert(!requests.some(url => url.includes(gone.id)), '改版后的未完整副本不能同新版混读')
    await button('返回漫画空间').click()
    await overview.waitFor()
    await page.unroute(catalogUrl)
    await page.unroute(detailUrl)
    page.off('request', recorded)
    console.log('漫画撤下话保留书签与离线副本，现行章节的完成进度、预取和改版提示通过')
    // 第 2 话第 3 页，右半建签、左半改字。最后改成从左向右，右半必须由书签明确指定。
    await page.setViewportSize({ width: 1280, height: 720 })
    const wide = await fixture(0, false, true)
    const chapter = (await wide.detail()).chapters[1]
    const note = '雾中归船只改备注', caption = chapter.title + ' · 第 3 页 · 右半页'
    const expectHalf = async (side, rtl) => {
      await image(0, 2, 3)
      // 除页码文案外，实测原图相对裁剪窗口的位置，防止标签正确而画面显示了另一半。
      await page.waitForFunction(right => {
        const img = document.querySelector('.cr-image[data-key="1-2"] img')
        if (!img || img.naturalWidth !== 880) return false
        const full = img.getBoundingClientRect(), clip = img.closest('.cr-clip').getBoundingClientRect()
        return clip.width > 0 && Math.abs(full.width - 2 * clip.width) < 1 &&
          Math.abs(clip.left - full.left - (right ? clip.width : 0)) < 1
      }, side === '右')
      assert.equal(await page.locator('.cr-pages').textContent(), '3 ' + side + ' / 7 页')
      assert.equal(await page.locator('.cr-direction').getAttribute('aria-pressed'), String(rtl))
      assert.equal(await page.locator('.cr-current').getAttribute('title'), chapter.title)
    }
    await wide.open()
    await image(0, 1, 1)
    await page.mouse.move(600, 5)
    await button('阅读设置').click()
    await button('单页').click()
    await button('从右向左').click()
    await page.getByRole('checkbox', { name: '按阅读方向拆分宽页' }).check()
    await button('关闭阅读设置').click()
    await button('下一话').click()
    await image(0, 2, 1)
    await selectPage(3)
    await expectHalf('右', true)
    const memo = page.getByLabel('书签备注', { exact: true })
    await button('书签').click()
    await memo.fill('雾中归船')
    await button('添加书签').click()
    const marker = page.locator('.cr-mark-row').filter({ hasText: caption })
    await marker.waitFor()
    const original = (await wide.detail()).bookmarks[0]
    assert(original.id && original.chapter_id === chapter.id && original.page === 2 && original.half === 'right')
    await button('关闭左侧栏').click()
    await page.keyboard.press('ArrowLeft')
    await expectHalf('左', true)
    await button('书签').click()
    assert.match(await page.locator('.cr-mark strong').innerText(), /第 3 页 · 左半页/)
    assert.match(await page.locator('.cr-mark small').innerText(), /每页保留一个书签.*保留原位置.*右半页/)
    assert(await button('将书签移到当前位置').isEnabled())
    await memo.fill(note)
    await button('更新备注').click()
    await marker.filter({ hasText: note }).waitFor()
    assert.deepEqual((await wide.detail()).bookmarks, [{ ...original, note }], '只改备注应保留原签、话、页、半页和偏移')
    await button('关闭左侧栏').click()
    await button('切换翻页方向').click()
    await expectHalf('左', false)
    await close()
    const savedWide = await wide.detail()
    assert(savedWide.settings.splitWide && savedWide.settings.rtl === false)
    assert.equal(savedWide.progress.chapter_id, chapter.id)
    assert.equal(savedWide.progress.page, 2)
    assert.equal(savedWide.progress.half, 'left')
    const visit = savedWide.history.find(row => row.chapter_id === chapter.id)
    assert(visit && visit.page === 2 && visit.half === 'left', '阅读记录保留当前左半页，不能被右半页书签覆盖')
    await wide.open()
    await expectHalf('左', false)
    await close()

    await page.keyboard.press('Control+k')
    const library = page.getByRole('dialog', { name: '搜索藏书' })
    await library.getByRole('combobox', { name: '搜索藏书', exact: true }).fill(note)
    await library.getByRole('option').filter({ hasText: note }).filter({ hasText: caption }).waitFor()
    await library.getByRole('button', { name: '笔记中心', exact: true }).click()
    const notebook = page.getByRole('dialog', { name: '笔记中心' })
    await notebook.getByLabel('搜索笔记与书签').fill(note)
    const entry = notebook.locator('.note-entry').filter({ hasText: note })
    await entry.click()
    assert((await entry.innerText()).includes(caption))
    const [download] = await Promise.all([
      page.waitForEvent('download'),
      button('导出筛选结果为 Markdown').click()
    ])
    const markdown = fs.readFileSync(await download.path(), 'utf8')
    assert(markdown.includes(note) && markdown.includes(caption), '导出应保留原话、页码与半页')
    await button('回到原文').click()
    await expectHalf('右', false)
    await page.mouse.move(600, 5)
    await button('返回笔记中心').click()
    await entry.waitFor()
    assert.equal(await entry.getAttribute('aria-pressed'), 'true')
    assert.equal(await notebook.getByLabel('搜索笔记与书签').inputValue(), note)
    await button('关闭笔记中心').click()
    console.log('漫画拆页、左半改字保留右半书签、换向重开、检索摘要、笔记回跳与 Markdown 位置通过')
    assert.deepEqual(errors, [])
    console.log('漫画真实导入、选话、跳页、查阅返回与图内恢复、画面模式、跨话续读、故障重试、末图边界、书签移除确认、窄窗键盘与缩放通过')
  } finally {
    await browser.close()
  }
}
run().catch(error => { console.error(error); process.exitCode = 1 })
