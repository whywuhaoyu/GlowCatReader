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
    assert.deepEqual(errors, [])
    console.log('漫画真实导入、跨话续读、故障重试、末图边界和书签确认通过')
  } finally {
    await browser.close()
  }
}
run().catch(error => { console.error(error); process.exitCode = 1 })
