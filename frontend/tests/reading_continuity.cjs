// 仅在 smoke.py 生成的隔离示例库执行。自制 PDF，不依赖系统字体或外网。
const assert = require('node:assert/strict')
const { createHash, randomUUID } = require('node:crypto')
const fs = require('node:fs')
const { resolve } = require('node:path')
const { chromium } = require('playwright-core')

function repeatedPdf() {
  const content = ['BT /F1 14 Tf', '1 0 0 1 60 1650 Tm (THE SAME SENTENCE) Tj',
    '1 0 0 1 60 1610 Tm (North gate) Tj', '1 0 0 1 60 720 Tm (THE SAME SENTENCE) Tj',
    '1 0 0 1 60 680 Tm (South gate) Tj', '1 0 0 1 60 320 Tm (THE SAME SENTENCE) Tj',
    '1 0 0 1 60 280 Tm (Third gate) Tj', '1 0 0 1 470 200 Tm (RIGHT COLUMN) Tj', 'ET'].join('\n')
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Count 2 /Kids [3 0 R 6 0 R] >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 1800] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    '<< /Length ' + content.length + ' >>\nstream\n' + content + '\nendstream',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 620 840] >>'
  ]
  let pdf = '%PDF-1.4\n'
  const index = ['0000000000 65535 f ']
  objects.forEach((obj, i) => {
    index.push(String(pdf.length).padStart(10, '0') + ' 00000 n ')
    pdf += (i + 1) + ' 0 obj\n' + obj + '\nendobj\n'
  })
  const xref = pdf.length
  return Buffer.from(pdf + 'xref\n0 7\n' + index.join('\n') + '\ntrailer\n<< /Size 7 /Root 1 0 R >>\nstartxref\n' + xref + '\n%%EOF\n')
}

async function run() {
  const [, , origin, root, only] = process.argv
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
  assert(root)
  const browser = await chromium.launch({ channel: 'msedge', headless: true })
  try {
    const page = await browser.newPage({ viewport: { width: 1366, height: 768 }, locale: 'zh-CN' })
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    page.setDefaultTimeout(8000)
    await page.route('**/*', route => {
      const url = new URL(route.request().url())
      return url.origin === origin || ['data:', 'blob:'].includes(url.protocol) ? route.continue() : route.abort()
    })
    const api = async (path, data) => {
      const response = await page.request.fetch(origin + '/api' + path, {
        method: data ? 'POST' : 'GET', data, headers: { Origin: origin }
      })
      assert(response.ok(), path + ' ' + response.status())
      return response.json()
    }
    const boot = await api('/bootstrap')
    assert.equal(resolve(boot.data_root), resolve(root))
    const generation = boot.generation
    const firstBook = (await api('/books')).items.find(book => book.title === '雾港来信')
    assert.equal(firstBook.state.chapter, 6)
    const button = name => page.getByRole('button', { name, exact: true }).first()
    const rail = name => page.locator('.nav-rail').getByRole('button', { name, exact: true })
    const enabled = page.locator('.nav-rail .nav-link:enabled')
    const back = async () => {
      await page.mouse.move(510, 2)
      await button('返回书架').click()
      await page.locator('.books-grid').waitFor()
    }
    if (!only || only === 'home') {
      for (const [name, url] of [['作品', 'workbench/writing/projects'], ['漫画', 'comics'], ['网络书', 'online-books'], ['本地书', 'books']]) {
        const pattern = '**/api/' + url
        await page.route(pattern, route => route.fulfill({ status: 503, json: { detail: '测试列表失败' } }))
        await page.goto(origin)
        await button('重试' + name + '列表').waitFor()
        assert.equal(await enabled.count(), 5)
        assert.equal(await page.locator('.ink-first').count(), 0)
        if (url === 'comics' || url === 'books') {
          await rail(url === 'comics' ? '漫画' : '书架').click()
          await button('重试' + name + '列表').waitFor()
          const noun = url === 'comics' ? '漫画' : '书籍'
          assert(await button('导入' + noun).isDisabled(), '列表未知时不能继续向该书架导入')
          assert.equal(await page.locator('#shelf-navigation .books-category small:visible').count(), 0)
        }
        if (url !== 'books') {
          await rail('书架').click()
          await page.locator('.books-item[data-book="' + firstBook.id + '"] .books-cover').click()
          await page.locator('.book-chapter-text').waitFor()
          await back()
        }
        await rail('设置').click()
        await button('数据与备份').waitFor()
        await rail('最近').click()
        const retry = button('重试' + name + '列表')
        await retry.waitFor()
        await page.unroute(pattern)
        const requests = []
        const record = r => requests.push(new URL(r.url()).pathname)
        page.on('request', record)
        await retry.evaluate(button => { button.click(); button.click() })
        await retry.waitFor({ state: 'detached' })
        await page.waitForFunction(() => !document.querySelector('.list-status'))
        page.off('request', record)
        const listRequests = requests.filter(v => ['/api/books', '/api/online-books', '/api/comics', '/api/workbench/writing/projects'].includes(v))
        assert.deepEqual(listRequests, ['/api/' + url])
      }
      for (const patch of [{ generation: '' }, { data_root: '  ' }, { data_root: 'not-a-root' }]) {
        await page.route('**/api/bootstrap', r => r.fulfill({ json: { ...boot, ...patch } }), { times: 1 })
        await page.reload()
        await button('重新加载').waitFor()
        assert.equal(await enabled.count(), 0)
      }
      console.log('四类列表分别失败、局部重试和启动边界通过')
    }

    if (!only || only !== 'home') {
      const data = repeatedPdf()
      const path = resolve(root, '..', randomUUID() + '.pdf')
      fs.writeFileSync(path, data, { flag: 'wx' })
      const sha256 = createHash('sha256').update(data).digest('hex')
      const imported = await api('/books/import', { generation, items: [{ path, sha256 }] })
      const id = imported.items[0].book.id
      const book = '/books/' + id
      const quote = 'THE SAME SENTENCE'
      await api(book + '/annotations', { generation, chapter: 0, offset: 0, quote, body: '旧摘录' })
      const open = async () => {
        await page.goto(origin)
        await rail('书架').click()
        await page.locator('.books-item[data-book="' + id + '"] .books-cover').click()
        await page.locator('.pdf-text-layer span').filter({ hasText: 'Third gate' }).waitFor()
        await page.locator('.pdf-rendering').waitFor({ state: 'hidden' })
      }
      const area = page.locator('.pdf-scroll')
      const ratio = () => area.evaluate(el => el.scrollTop / el.querySelector('.pdf-paper').getBoundingClientRect().height)
      await open()
      if (!only || only === 'position') {
        await area.evaluate(el => { el.scrollTop = el.querySelector('.pdf-paper').getBoundingClientRect().height * 0.42 })
        await page.waitForFunction(() => document.querySelector('.pdf-scroll').scrollTop > 500)
        const width = await page.locator('.pdf-paper').evaluate(el => el.clientWidth)
        await page.setViewportSize({ width: 920, height: 680 })
        await page.waitForFunction(old => document.querySelector('.pdf-paper').clientWidth < old - 250, width)
        await page.locator('.pdf-text-layer span').filter({ hasText: 'Third gate' }).waitFor()
        await page.locator('.pdf-rendering').waitFor({ state: 'hidden' })
        assert(Math.abs(await ratio() - 0.42) < 0.01, '重排必须保留页内位置')
        await back()
        assert(Math.abs((await api(book)).state.pdf_y - 0.42) < 0.01)
        await page.setViewportSize({ width: 1550, height: 900 })
        await open()
        assert(Math.abs(await ratio() - 0.42) < 0.01, '跨宽复开必须保持页内位置')
        const resize = async (width, height) => {
          await page.setViewportSize({ width, height })
          await page.waitForFunction(w => Math.abs(document.querySelector('.pdf-paper').clientWidth - w) < 85, width)
          await page.locator('.pdf-rendering').waitFor({ state: 'hidden' })
        }
        await resize(920, 680)
        await area.evaluate(el => { el.scrollTop = el.scrollHeight })
        await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))))
        const bottom = await ratio()
        await resize(1550, 900)
        assert(Math.abs(await ratio() - bottom) < 0.01, '窗口增高触发的自动滚动不得覆盖页底锚点')
        await area.evaluate(el => { el.scrollTop = 0 })
        await page.waitForFunction(() => document.querySelector('.pdf-scroll').scrollTop === 0)
        console.log('PDF 位置随窗口重算与复开通过')
      }
      if (!only || only === 'quote') {
        const sentence = page.locator('.pdf-text-layer span').filter({ hasText: quote })
        const showNotes = async () => {
          if (await page.locator('.book-note-entry').first().isVisible()) return
          await page.mouse.move(511, 2)
          await button('摘录与笔记').click()
        }
        const entry = text => page.locator('.book-note-entry').filter({ hasText: text }).locator('button').first()
        const assertHit = async index => {
          await page.waitForFunction(index => {
            const rect = document.querySelector('.pdf-highlights i')?.getBoundingClientRect()
            const line = [...document.querySelectorAll('.pdf-text-layer span')].filter(e => e.textContent.includes('THE SAME SENTENCE'))[index]
            return rect && line && Math.abs(rect.top - line.getBoundingClientRect().top) < 30
          }, index)
          const visible = await page.locator('.pdf-highlights i').first().evaluate(el => {
            const rect = el.getBoundingClientRect()
            const point = document.elementFromPoint(rect.left + 1, rect.top + rect.height / 2)
            return !!point?.closest('.pdf-scroll')
          })
          assert(visible, '引文开头必须在可视范围内，不能被摘录面板盖住')
        }
        for (const index of [1, 0]) {
          const body = '锚点 ' + index
          await sentence.nth(index).evaluate(el => {
            el.scrollIntoView({ block: 'center' })
            const range = document.createRange()
            range.selectNodeContents(el)
            getSelection().removeAllRanges()
            getSelection().addRange(range)
            document.dispatchEvent(new Event('selectionchange'))
          })
          await button('添加摘录').click()
          await page.locator('.book-note-dialog[open] textarea').fill(body)
          await button('保存摘录').click()
          await page.locator('.book-note-dialog[open]').waitFor({ state: 'hidden' })
          const saved = (await api(book)).annotations.find(item => item.body === body)
          assert.equal(saved.pdf_anchor?.occurrence, index)
          if (index) assert(saved.offset > 0)
          await showNotes()
          await entry(body).click()
          await assertHit(index)
          if (await entry(body).isVisible()) await page.keyboard.press('Escape')
        }
        await back()
        const card = page.locator('.books-item[data-book="' + id + '"]')
        await card.hover()
        await card.locator('.books-edit').click()
        await button('摘录与笔记').click()
        await page.locator('.detail-link').filter({ hasText: '锚点 1' }).click()
        await page.waitForSelector('.pdf-highlights i, .pdf-choices[open]')
        assert.equal(await page.locator('.pdf-choices[open]').count(), 0, '从书籍详情进入也必须携带已保存的锚点')
        await assertHit(1)
        await back()
        await open()
        await showNotes()
        await entry('锚点 1').click()
        await assertHit(1)
        await showNotes()
        await entry('旧摘录').click()
        await page.getByRole('dialog', { name: '选择引文位置' }).waitFor()
        assert.match(await page.locator('.pdf-matches button').nth(1).innerText(), /North gate/)
        assert.equal(await page.locator('.pdf-highlights i').count(), 0)
        await button('取消').click()
        await entry('旧摘录').click()
        await page.getByRole('button', { name: /第 3 处/ }).click()
        await assertHit(2)
        for (let i = 0; i < 4; i++) await button('放大').click()
        await page.locator('.pdf-rendering').waitFor({ state: 'hidden' })
        await area.evaluate(el => { el.scrollLeft = el.scrollWidth })
        assert(await area.evaluate(el => el.scrollLeft > 300))
        await showNotes()
        await entry('锚点 1').click()
        await assertHit(1)
        assert.equal((await api(book)).annotations.find(x => x.body === '旧摘录').pdf_anchor, undefined)
        console.log('PDF 重复原句选取、复开、旧摘录消歧通过')

        // 窄窗从左边缘查找右栏，避免仅验证文字命中，却没有把命中带入视野。
        const toolbar = page.locator('.pdf-toolbar')
        const pdfButton = name => toolbar.getByRole('button', { name, exact: true })
        const idle = () => page.locator('.pdf-paper[aria-busy="false"]').waitFor()
        await page.setViewportSize({ width: 830, height: 580 })
        await toolbar.locator('.pdf-zoom').click()
        await page.waitForFunction(() => {
          const area = document.querySelector('.pdf-scroll')
          return Math.abs(area.clientWidth - 48 - area.querySelector('.pdf-paper').clientWidth) < 3
        })
        for (let i = 0; i < 4; i++) await pdfButton('放大').click()
        await idle()
        assert.equal(await toolbar.locator('.pdf-zoom').innerText(), '140%')
        await area.evaluate(el => { el.scrollLeft = 0 })
        const right = page.locator('.pdf-text-layer span').filter({ hasText: 'RIGHT COLUMN' })
        assert(await right.evaluate(el => el.getBoundingClientRect().right > el.closest('.pdf-scroll').getBoundingClientRect().right))
        await pdfButton('查找全文').click()
        const search = page.getByLabel('查找文档全文', { exact: true })
        await search.fill('RIGHT COLUMN')
        await search.press('Enter')
        await page.locator('.pdf-search').getByText('本页 1 / 1', { exact: true }).waitFor()
        const hit = page.locator('.pdf-highlights i').first()
        assert(await hit.evaluate(el => {
          const rect = el.getBoundingClientRect(), area = el.closest('.pdf-scroll'), box = area.getBoundingClientRect()
          return area.scrollLeft > 0 && rect.left >= box.left && rect.right <= box.left + area.clientWidth &&
            rect.top >= box.top && rect.bottom <= box.top + area.clientHeight
        }), '搜索命中的右栏文字需要完整进入视野')
        await search.press('Escape')
        assert(await area.evaluate(el => el === document.activeElement))
        const rightEdge = await area.evaluate(el => el.scrollLeft)
        await page.keyboard.press('Alt+ArrowLeft')
        await page.waitForFunction(() => document.querySelector('.pdf-scroll').scrollLeft < 2)
        await idle()
        await page.keyboard.press('Alt+ArrowRight')
        await page.waitForFunction(x => Math.abs(document.querySelector('.pdf-scroll').scrollLeft - x) < 2, rightEdge)
        await idle()
        const selectRight = () => right.evaluate(el => {
          const range = document.createRange()
          range.selectNodeContents(el)
          getSelection().removeAllRanges()
          getSelection().addRange(range)
          document.dispatchEvent(new Event('selectionchange'))
        })
        await selectRight()
        await button('取消选文').click()
        assert(await page.evaluate(() => getSelection().isCollapsed))
        await selectRight()
        await page.locator('.book-pdf-selection').waitFor()
        await right.evaluate(el => getSelection().collapse(el.firstChild, 0))
        await page.locator('.book-pdf-selection').waitFor({ state: 'detached' })
        assert(await toolbar.locator('.pdf-page-input').evaluate(el => {
          const input = el.querySelector('input').getBoundingClientRect(), count = el.querySelector('span').getBoundingClientRect()
          return count.left >= input.right && count.top < input.bottom
        }), '窄窗下当前页与总页数保持在同一行')
        await pdfButton('缩至 25%').click()
        await idle()
        assert.match(await page.locator('.pdf-hint').innerText(), /25%.*仍需上下滚动/)
        await toolbar.locator('.pdf-zoom').click()
        await idle()
        assert.equal(await page.locator('.pdf-hint').count(), 0, '恢复宽度后不应残留最小比例提示')
        await pdfButton('开启夜间反色').click()
        assert.equal(await area.evaluate(el => getComputedStyle(el).colorScheme), 'dark')
        await pdfButton('关闭夜间反色').click()
        // 目标页未绘出时不能让侧栏沿用上次成功显示的页码。
        await page.evaluate(() => {
          const getContext = HTMLCanvasElement.prototype.getContext
          HTMLCanvasElement.prototype.getContext = function (...args) {
            if (this.getAttribute('aria-label') === '原文第 2 页') {
              HTMLCanvasElement.prototype.getContext = getContext
              throw new Error('模拟绘制中止')
            }
            return getContext.apply(this, args)
          }
        })
        await pdfButton('下一页').click()
        await page.locator('.pdf-placeholder[role=alert]').waitFor()
        await button('展开文档目录').click()
        await page.locator('.book-nav-tabs').getByRole('button', { name: '书签' }).click()
        assert(await page.locator('.book-side-add').isDisabled())
        assert.equal((await api(book)).bookmarks.length, 0)
        await button('收起书籍导航').click()
        await button('重试本页').click()
        await page.locator('.pdf-no-text').waitFor()
        await pdfButton('适合整页').click()
        await idle()
        assert(await area.evaluate(el => {
          const page = el.querySelector('.pdf-paper').getBoundingClientRect(), area = el.getBoundingClientRect()
          return page.height > 0 && page.top >= area.top && page.bottom <= area.top + el.clientHeight
        }), '无文字层页面也可以适合整页')
        await button('标为已读').waitFor()
        await pdfButton('查找全文').click()
        await page.waitForFunction(() => {
          const el = document.querySelector('.pdf-scroll')
          return el.scrollHeight > el.clientHeight + 2 && !document.querySelector('.book-finish-trigger')
        })
        await button('关闭查找').click()
        await button('标为已读').waitFor()
        await page.setViewportSize({ width: 1366, height: 768 })
        console.log('PDF 高倍横向查找、选区取消、夜读与无文字层整页适配通过')
      }
    }
    if (!only || only === 'epub') {
      const path = resolve(root, '图册.epub')
      const sha256 = createHash('sha256').update(fs.readFileSync(path)).digest('hex')
      const result = await api('/books/import', { generation, items: [{ path, sha256 }] })
      const book = result.items[0].book
      const url = '/books/' + book.id
      const card = page.locator('.books-item[data-book="' + book.id + '"]')
      const frames = page.locator('.book-chapter-text img')
      const area = page.locator('[aria-label=书籍正文]')
      const ready = () => page.waitForFunction(() => {
        const images = document.querySelectorAll('.book-chapter-text img')
        return images.length === 12 && [...images].every(img => img.complete && img.naturalWidth)
      })
      const check = async index => {
        await ready()
        await page.waitForFunction(i => {
          const el = document.querySelector('[aria-label=书籍正文]')
          const box = el.getBoundingClientRect()
          const img = el.querySelectorAll('img')[i].getBoundingClientRect()
          return Math.min(img.bottom, box.bottom) - Math.max(img.top, box.top) > 150
        }, index)
      }
      const tool = async name => {
        await page.mouse.move(510, 2)
        await button(name).click()
      }
      await page.goto(origin)
      await rail('书架').click()
      await card.locator('.books-cover').click()
      await ready()
      // 视口停在尚未载入的整幅插图时，响应到达不能把人拉回上一张。
      await frames.nth(1).evaluate(el => el.scrollIntoView({ block: 'center' }))
      await check(1)
      const delayed = await frames.nth(5).evaluate(img => img.src + '&defer-test=1')
      let release
      const gate = new Promise(done => { release = done })
      await page.route(delayed, async route => { await gate; await route.continue() })
      try {
        await frames.nth(5).evaluate((img, url) => {
          const next = document.createElement('img')
          const slot = img.parentElement
          slot.style.height = '1400px'
          next.src = url
          img.replaceWith(next)
          slot.scrollIntoView({ block: 'center' })
        }, delayed)
        await page.waitForFunction(() => {
          const el = document.querySelector('.book-paper'), view = el.getBoundingClientRect()
          return [...el.querySelectorAll('img')].every(img => {
            const r = img.getBoundingClientRect()
            return !img.naturalWidth || r.bottom <= view.top || r.top >= view.bottom
          })
        })
        await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))))
      } finally { release() }
      await ready()
      await page.unroute(delayed)
      await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))))
      await check(5)
      await frames.nth(5).evaluate(el => el.parentElement.style.removeProperty('height'))
      // 其余图片已显示时，仍需能单独重试一张加载失败的图片。
      const failedPage = await frames.last().evaluate(img => img.src + '&retry-test=1')
      await page.route(failedPage, route => route.fulfill({ status: 503, body: '' }))
      await frames.last().evaluate((img, url) => { img.src = url }, failedPage)
      const retry = button('重新加载插图')
      await retry.waitFor()
      await page.unroute(failedPage)
      await retry.click()
      await ready()
      await retry.waitFor({ state: 'hidden' })
      for (const index of [2, 8]) {
        await frames.nth(index).evaluate(img => img.scrollIntoView({ block: 'center' }))
        await check(index)
        await tool('添加当前位置书签')
        await page.getByText('已添加书签。', { exact: true }).waitFor()
        const saved = button('当前位置已有书签')
        await saved.waitFor()
        assert.equal(await saved.getAttribute('aria-pressed'), 'true')
        await tool('当前位置已有书签')
        await page.getByText('当前位置已有书签。', { exact: true }).waitFor()
      }
      assert.deepEqual((await api(url)).bookmarks.map(mark => mark.image_anchor.index), [2, 8])
      await back()
      await page.reload()
      await rail('书架').click()
      await card.click({ button: 'right' })
      await button('书籍详情').click()
      await page.locator('nav[aria-label=详情栏目]').getByRole('button', { name: '书签' }).click()
      await page.locator('.detail-link').filter({ hasText: '第 3 图' }).click()
      await check(2)
      await page.setViewportSize({ width: 830, height: 580 })
      await check(2)
      await tool('书签')
      await page.locator('.book-side-entry button').filter({ hasText: '第 9 图' }).click()
      await check(8)
      await tool('搜索')
      const search = page.getByLabel('搜索书中内容')
      await search.fill('夏日长风')
      await search.press('Enter')
      await page.getByText(/搜索不完整，已跳过 1 章/).waitFor()
      await page.locator('.book-result-list button').filter({ hasText: '最后一篇' }).click()
      await area.getByText('夏日长风', { exact: true }).waitFor()
      await back()
      console.log('EPUB 复用图片建签与回跳、坏章部分检索、UTF-16 正文通过')
    }
    assert.deepEqual(errors, [])
  } finally {
    await browser.close()
  }
}
run().catch(error => { console.error(error); process.exitCode = 1 })
