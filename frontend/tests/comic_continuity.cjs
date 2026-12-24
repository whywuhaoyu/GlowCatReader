// 只允许 smoke.py 启动的独立空库。页面、详情和成功写入都走真实服务。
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
      await page.locator('.nav-rail').getByRole('button', { name: '漫画', exact: true }).click()
      await page.locator('.cm-top').waitFor()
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

    async function fixture(group, strip = false) {
      const folder = join(work, '编号画册' + group)
      fs.mkdirSync(folder)
      for (let chapter = 1; chapter <= (strip ? 1 : 3); chapter++) {
        const path = join(folder, '第' + chapter + '话')
        fs.mkdirSync(path)
        const pages = await page.evaluate(({ group, chapter, strip }) => {
          const canvas = document.createElement('canvas')
          canvas.width = strip ? 720 : 300
          canvas.height = strip ? 5400 : 440
          const ctx = canvas.getContext('2d')
          return Array.from({ length: strip ? 4 : 7 }, (_, i) => {
            ctx.fillStyle = 'rgb(' + [group * 40, chapter * 60, (i + 1) * 30].join(',') + ')'
            ctx.fillRect(0, 0, canvas.width, canvas.height)
            ctx.fillStyle = 'white'
            ctx.font = 'bold 44px sans-serif'
            ctx.fillText(chapter + ' / ' + (i + 1), 30, 100)
            return canvas.toDataURL('image/png').split(',')[1]
          })
        }, { group, chapter, strip })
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
    }
    const strip = await fixture(4, true)
    await strip.open()
    await image(4, 1, 1)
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
    await close()
    assert.equal((await historic.detail()).progress.page, 4)
    await page.unroute(historicImage)
    await historic.open()
    await image(6, 1, 5)
    await close()
    assert.deepEqual(errors, [])
    console.log('漫画真实导入、跨话及历史页续读、故障重试、末图边界、书签、窄窗键盘与缩放通过')
  } finally {
    await browser.close()
  }
}
run().catch(error => { console.error(error); process.exitCode = 1 })
