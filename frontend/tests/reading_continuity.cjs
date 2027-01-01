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
  return encodePdf(objects)
}

function mixedPdf() {
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Count 5 /Kids [4 0 R 6 0 R 8 0 R 10 0 R 12 0 R] >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>'
  ]
  for (const [i, rotation] of [0, 90, 180, 270, 0].entries()) {
    const content = 'BT /F1 18 Tf 1 0 0 1 90 310 Tm (GATE ' + (i + 1) + ') Tj ET'
    const size = i === 4 ? '830 500' : '500 830'
    objects.push('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ' + size + '] /Rotate ' + rotation +
      ' /Resources << /Font << /F1 3 0 R >> >> /Contents ' + (5 + 2 * i) + ' 0 R >>',
      '<< /Length ' + content.length + ' >>\nstream\n' + content + '\nendstream')
  }
  return encodePdf(objects)
}

function encodePdf(objects) {
  let pdf = '%PDF-1.4\n'
  const index = ['0000000000 65535 f ']
  objects.forEach((obj, i) => {
    index.push(String(pdf.length).padStart(10, '0') + ' 00000 n ')
    pdf += (i + 1) + ' 0 obj\n' + obj + '\nendobj\n'
  })
  const xref = pdf.length
  return Buffer.from(pdf + 'xref\n0 ' + index.length + '\n' + index.join('\n') + '\ntrailer\n<< /Size ' + index.length + ' /Root 1 0 R >>\nstartxref\n' + xref + '\n%%EOF\n')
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
    const rail = name => page.locator('.folio-masthead').getByRole('button', { name, exact: true })
    const enabled = page.locator('.folio-masthead .nav-link:enabled')
    const openGrid = async () => {
      await rail('书架').click()
      await button('视图').click()
      await button('切换宫格').click()
      await page.locator('.books-grid').waitFor()
    }
    const back = async () => {
      await page.mouse.move(510, 2)
      await button('返回书架').click()
      await page.locator('.books-grid').waitFor()
    }
    const backToDetail = async (tab, text) => {
      await page.mouse.move(510, 2)
      assert.equal(await page.locator('.book-reader .quiet-label').innerText(), '回顾')
      await button('返回书籍详情').click()
      const detail = page.locator('dialog.shelf-detail[open]')
      await detail.locator('.detail-link:focus').filter({ hasText: text }).waitFor()
      assert.equal(await detail.locator('nav [aria-pressed=true]').innerText(), tab)
      await page.keyboard.press('Escape')
      await detail.waitFor({ state: 'hidden' })
      await page.locator('.books-grid').waitFor()
    }
    if (!only || only === 'home') {
      for (const [name, url] of [['作品', 'workbench/writing/projects'], ['漫画', 'comics'], ['网络书', 'online-books'], ['本地书', 'books']]) {
        const pattern = '**/api/' + url
        await page.route(pattern, route => route.fulfill({ status: 503, json: { detail: '测试列表失败' } }))
        await page.goto(origin)
        await button('重试' + name + '列表').waitFor()
        const links = await enabled.evaluateAll(nodes => nodes.map(el => [
          el.getAttribute('aria-label') || el.textContent.trim(), el.getAttribute('aria-keyshortcuts')
        ]))
        assert.deepEqual(links, [
          ['最近', 'Control+1'], ['书架', 'Control+2'], ['漫画', 'Control+3'], ['写作', 'Control+4'], ['发现', 'Control+5'],
          ['来源中心', null], ['下载管理', null], ['设置', null]
        ], '单项列表失败后仍应可用完整导航和对应快捷键')
        assert.equal(await rail('搜索藏书').getAttribute('aria-keyshortcuts'), 'Control+k')
        assert.equal(await page.locator('.first-book').count(), 0)
        if (url === 'comics' || url === 'books') {
          await rail(url === 'comics' ? '漫画' : '书架').click()
          await button('重试' + name + '列表').waitFor()
          const noun = url === 'comics' ? '漫画' : '书籍'
          assert(await button('导入' + noun).isDisabled(), '列表未知时不能继续向该书架导入')
          const unavailable = button('导入' + noun)
          assert.match(await unavailable.getAttribute('title'), /尚未就绪/)
          assert.equal(await unavailable.evaluate(el => getComputedStyle(el).opacity), '1', '列表失败时导入文字和图标仍应清晰')
          assert.equal(await page.locator('.library-nav .books-category small:visible').count(), 0)
        }
        if (url !== 'books') {
          await openGrid()
          await page.locator('.books-item[data-book="' + firstBook.id + '"] .books-cover').click()
          await page.locator('.book-chapter-text').waitFor()
          await back()
        }
        await rail('设置').click()
        await page.getByRole('navigation', { name: '设置分区' }).getByRole('button', { name: '数据与备份' }).waitFor()
        await page.locator('.pref-return').click()
        await page.keyboard.press('Control+1')
        await page.locator('.folio-masthead .nav-link[aria-current="page"]').filter({ hasText: '最近' }).waitFor()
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

    if (only !== 'home' && only !== 'reread') {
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
        await openGrid()
        await page.locator('.books-item[data-book="' + id + '"] .books-cover').click()
        await page.locator('.pdf-text-layer span').filter({ hasText: 'Third gate' }).waitFor()
        await page.locator('.pdf-rendering').waitFor({ state: 'hidden' })
      }
      const area = page.locator('.pdf-scroll')
      const ratio = () => area.evaluate(el => el.scrollTop / el.querySelector('.pdf-paper').getBoundingClientRect().height)
      const toolbar = page.locator('.pdf-toolbar')
      const pdfButton = name => toolbar.getByRole('button', { name, exact: true })
      const percentage = toolbar.getByLabel('缩放百分比', { exact: true })
      const idle = () => page.locator('.pdf-paper[aria-busy="false"]').waitFor()
      const settledPage = (number, zoom) => page.waitForFunction(({ number, zoom }) => {
        const area = document.querySelector('.pdf-scroll')
        const paper = area?.querySelector('.pdf-paper[aria-busy="false"]')
        const active = paper?.querySelector('.pdf-canvas canvas')?.getAttribute('aria-label')
        const value = Number(document.querySelector('.pdf-toolbar .pdf-zoom input')?.value)
        return paper && active === '原文第 ' + number + ' 页' && (!zoom || value === zoom) &&
          Math.abs(paper.clientWidth - (area.clientWidth - 48) * value / 100) <= 3
      }, { number, zoom })
      await open()
      if (!only || only === 'position') {
        // 滚动后立即缩放并离开。保存已读页内比例，不提交还没有绘制出的新倍率。
        await area.evaluate(el => {
          el.scrollTop = el.querySelector('.pdf-paper').getBoundingClientRect().height * 0.28
          document.querySelector('.pdf-toolbar [aria-label="放大"]').click()
          document.querySelector('.book-reader [aria-label="返回书架"]').click()
        })
        await page.locator('.books-grid').waitFor()
        const savedBeforePaint = (await api(book)).state
        assert(Math.abs(savedBeforePaint.pdf_y - 0.28) < 0.01, '离开时保存最后已显示的比例，实际为 ' + savedBeforePaint.pdf_y)
        await open()
        if (await percentage.inputValue() !== '100') {
          await pdfButton('适合宽度').click()
          await settledPage(1, 100)
        }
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
        const column = name => page.locator('.pdf-column-bar').getByRole('button', { name, exact: true })
        const center = () => area.evaluate(el => {
          const paper = el.querySelector('.pdf-paper').getBoundingClientRect()
          return (el.getBoundingClientRect().left + el.clientWidth / 2 - paper.left) / paper.width
        })
        await pdfButton('分栏阅读').click()
        await column('三栏 · 中栏').click()
        await settledPage(1, 300)
        assert(Math.abs(await center() - 0.5) < 0.01)
        await column('三栏 · 右栏').click()
        assert(Math.abs(await center() - 5 / 6) < 0.01, '同倍率切栏时移动到对应的纸面中心')
        await column('双栏 · 右栏').click()
        await settledPage(1, 200)
        assert(Math.abs(await ratio() - 0.42) < 0.01, '切换分栏不可改变正在阅读的纵向位置')
        await page.keyboard.press('Escape')
        await page.locator('.pdf-column-bar').waitFor({ state: 'hidden' })
        await back()
        const atRight = (await api(book)).state
        assert(Math.abs(atRight.pdf_x - 0.75) < 0.01 && Math.abs(atRight.pdf_y - 0.42) < 0.01)
        await page.setViewportSize({ width: 920, height: 680 })
        await open()
        await settledPage(1, 200)
        assert(Math.abs(await center() - 0.75) < 0.01 && Math.abs(await ratio() - 0.42) < 0.01,
          '复开后应定位到相同栏与原来的阅读高度')
        await page.setViewportSize({ width: 1550, height: 900 })
        await settledPage(1, 200)
        assert(Math.abs(await center() - 0.75) < 0.01, '重新展开缩略图不可横向漂移')
        await pdfButton('适合宽度').click()
        await settledPage(1, 100)
        const resize = async (width, height) => {
          await page.setViewportSize({ width, height })
          await settledPage(1, 100)
        }
        const second = page.locator('.pdf-thumbnail[data-page="2"]')
        await second.locator('canvas[data-state=ready]').waitFor()
        assert(await second.locator('canvas').evaluate(el => el.width > 0 && el.height > 0), '缩略图应来自真实页面画布')
        await second.click()
        await settledPage(2, 100)
        assert.equal(await second.getAttribute('aria-current'), 'page')
        await page.keyboard.press('Alt+ArrowLeft')
        await settledPage(1, 100)
        assert(Math.abs(await ratio() - 0.42) < 0.01, '从缩略图查阅另一页后能回原句')
        await pdfButton('缩略图').click()
        await page.locator('.pdf-thumbnails').waitFor({ state: 'hidden' })
        await settledPage(1, 100)
        assert(Math.abs(await ratio() - 0.42) < 0.01, '收起缩略图后保持页内位置')
        await pdfButton('缩略图').click()
        await second.waitFor()
        await settledPage(1, 100)
        await percentage.fill('125')
        await percentage.press('Enter')
        await settledPage(1, 125)
        assert(Math.abs(await ratio() - 0.42) < 0.01, '精确输入缩放后保持页内位置')
        await page.keyboard.press('Control+g')
        const pageField = toolbar.getByLabel('当前页码', { exact: true })
        assert(await pageField.evaluate(el => el === document.activeElement))
        await pageField.fill('2')
        await pageField.press('Enter')
        await settledPage(2, 125)
        await button('回到查阅前').click()
        await settledPage(1, 125)
        assert(Math.abs(await ratio() - 0.42) < 0.01, '直接输入页码的回跳必须同时恢复比例和页内位置')
        await pdfButton('适合宽度').click()
        await settledPage(1, 100)
        await resize(920, 680)
        await area.evaluate(el => { el.scrollTop = el.scrollHeight })
        await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))))
        const bottom = await ratio()
        await resize(1550, 900)
        assert(Math.abs(await ratio() - bottom) < 0.01, '窗口增高触发的自动滚动不得覆盖页底锚点')
        // 同一手势触底时先停在这里。把两次事件放在同一帧，避免将 CI 的调度延迟当成新手势。
        await area.evaluate(el => {
          el.focus()
          el.scrollTop = el.scrollHeight - el.clientHeight - 100
          el.dispatchEvent(new WheelEvent('wheel', { deltaY: 160, cancelable: true }))
          el.scrollTop = el.scrollHeight
          el.dispatchEvent(new WheelEvent('wheel', { deltaY: 60, cancelable: true }))
        })
        await idle()
        assert.equal(await pageField.inputValue(), '1', '触底后的惯性不能穿过页界')
        await area.evaluate(el => el.dispatchEvent(new WheelEvent('wheel', { deltaY: -100, ctrlKey: true, cancelable: true })))
        await settledPage(1, 110)
        await pdfButton('适合宽度').click()
        await settledPage(1, 100)
        await area.evaluate(el => { el.focus(); el.scrollTop = el.scrollHeight })
        const newWheel = async (deltaY, deltaX = 0) => {
          // 只分隔两次独立手势，不以固定延时等待 PDF 绘制。
          await page.waitForTimeout(330)
          await area.hover({ position: { x: 80, y: 160 } })
          await page.mouse.wheel(deltaX, deltaY)
        }
        await newWheel(5, 115)
        assert.equal(await pageField.inputValue(), '1', '横向滚动不能翻页')
        await area.locator('.pdf-text-layer span').filter({ hasText: 'RIGHT COLUMN' }).evaluate(el => {
          const range = document.createRange()
          range.selectNodeContents(el)
          getSelection().removeAllRanges()
          getSelection().addRange(range)
          document.dispatchEvent(new Event('selectionchange'))
        })
        await page.locator('.book-pdf-selection').waitFor()
        await newWheel(120)
        assert.equal(await pageField.inputValue(), '1', '有选文时停在本页')
        await button('取消选文').click()
        await newWheel(120)
        await settledPage(2, 100)
        assert(await area.evaluate(el => el.scrollTop === 0 && el === document.activeElement), '独立手势进入新页页首并保留正文焦点')
        await pdfButton('适合整页').click()
        await idle()
        await newWheel(120)
        assert.equal(await pageField.inputValue(), '2', '整页显示时末页不能循环回文档开头')
        await newWheel(-120)
        await settledPage(1, 25)
        assert(await area.evaluate(el => el.scrollTop > 0 && el.scrollTop + el.clientHeight >= el.scrollHeight - 2),
          '从整页模式反向翻页时，长页应从页底接续阅读')
        await pdfButton('适合宽度').click()
        await settledPage(1, 100)
        await area.evaluate(el => { el.scrollTop = 0 })
        await page.waitForFunction(() => document.querySelector('.pdf-scroll').scrollTop === 0)
        await newWheel(-120)
        assert.equal(await pageField.inputValue(), '1', '首页向上不能循环到文档尾部')
        console.log('PDF 页内位置、缩略图与页码回跳、缩放复开、页边独立手势和反向衔接通过')
      }
      if (!only || only === 'quote') {
        const sentence = page.locator('.pdf-text-layer span').filter({ hasText: quote })
        const showNotes = async () => {
          if (await page.locator('.book-note-entry').first().isVisible()) return
          await page.mouse.move(511, 2)
          await button('摘录与笔记').click()
          await page.locator('.book-reader-left').waitFor()
          await settledPage(1)
        }
        const entry = text => page.locator('.book-note-entry').filter({ hasText: text }).locator('button').first()
        const assertHit = async index => {
          await page.locator('.book-reader-left').waitFor({ state: 'hidden' })
          await settledPage(1)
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
          await button('写心得').click()
          await page.locator('.book-note-dialog[open] textarea').fill(body)
          await button('保存心得').click()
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
        await backToDetail('摘录与笔记', '锚点 1')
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
        // 独立运行摘录用例时，长页可能按首屏宽度自动缩小。先统一倍率，保证能横向滚出引文。
        await pdfButton('适合宽度').click()
        await settledPage(1, 100)
        for (let i = 0; i < 4; i++) await pdfButton('放大').click()
        await settledPage(1, 140)
        await area.evaluate(el => { el.scrollLeft = el.scrollWidth })
        assert(await area.evaluate(el => el.scrollLeft > 300))
        await showNotes()
        await entry('锚点 1').click()
        await assertHit(1)
        assert.equal((await api(book)).annotations.find(x => x.body === '旧摘录').pdf_anchor, undefined)
        console.log('PDF 重复原句选取、复开、旧摘录消歧通过')

        // 窄窗从左边缘查找右栏，避免仅验证文字命中，却没有把命中带入视野。
        await page.setViewportSize({ width: 830, height: 580 })
        // 从书内进入摘录仍在回顾。PDF 工具并入首行或展开文字时，不可挤压返回和续读。
        assert.equal(await page.locator('.book-reader .quiet-label').innerText(), '回顾')
        for (const width of [891, 1240, 1561, 1680, 1681, 830]) {
          await page.setViewportSize({ width, height: 580 })
          await page.waitForFunction(docked => !!document.querySelector('.book-pdf-dock .pdf-toolbar') === docked, width >= 1240)
          const layout = await page.locator('.book-reader-identity').evaluate(el => {
            const [back, resume] = el.querySelectorAll('button')
            const label = el.querySelector('.quiet-label').getBoundingClientRect()
            return back.scrollWidth <= back.clientWidth + 1 && resume.scrollWidth <= resume.clientWidth + 1 &&
              back.getBoundingClientRect().right <= label.left && label.right <= resume.getBoundingClientRect().left
          })
          assert(layout, 'PDF 返回、回顾和续读必须各自完整可见 ' + width)
          if (width === 1561) {
            const title = page.locator('.book-reader-identity strong')
            await page.waitForFunction(() => document.querySelector('.book-reader-identity strong')?.tabIndex === 0)
            assert(await title.evaluate(el => el.clientWidth >= 90), '工具栏切换文字时仍能辨认长书名')
            await title.focus()
            const tip = page.getByRole('tooltip')
            assert.equal(await tip.innerText(), await title.innerText())
            await page.keyboard.press('Escape')
            await tip.waitFor({ state: 'hidden' })
            assert(await title.evaluate(el => document.activeElement === el && !el.hasAttribute('aria-describedby')))
          }
        }
        await button('从此处续读').click()
        await page.locator('.book-reader .quiet-label').waitFor({ state: 'hidden' })
        await page.locator('.book-reader-identity [role=status]').filter({ hasText: '已从此处续读' }).waitFor()
        assert.equal(await page.locator('.book-status-float').count(), 0, '续读反馈不能盖住 PDF')
        await pdfButton('适合宽度').click()
        await page.waitForFunction(() => {
          const area = document.querySelector('.pdf-scroll')
          return Math.abs(area.clientWidth - 48 - area.querySelector('.pdf-paper').clientWidth) < 3
        })
        for (let i = 0; i < 4; i++) await pdfButton('放大').click()
        await idle()
        assert.equal(await percentage.inputValue(), '140')
        assert(await toolbar.locator('.pdf-zoom').evaluate(el => {
          const field = el.getBoundingClientRect(), percent = el.querySelector('span').getBoundingClientRect()
          return percent.top >= field.top && percent.bottom <= field.bottom && percent.right <= field.right
        }), '窄窗缩放数值和百分号保持在同一个输入框内')
        await area.evaluate(el => { el.scrollLeft = 0 })
        const right = page.locator('.pdf-text-layer span').filter({ hasText: 'RIGHT COLUMN' })
        assert(await right.evaluate(el => el.getBoundingClientRect().right > el.closest('.pdf-scroll').getBoundingClientRect().right))
        await pdfButton('查找全文').click()
        const search = page.getByLabel('查找文档全文', { exact: true })
        await search.fill('RIGHT COLUMN')
        await search.press('Enter')
        assert(await page.locator('.pdf-search-field').evaluate(el => {
          const box = el.querySelector('input').getBoundingClientRect(), icon = el.querySelector('svg').getBoundingClientRect()
          return icon.left >= box.left && icon.top >= box.top && icon.bottom <= box.bottom
        }), '查找图标应与输入框同排，不能另占一行')
        await page.locator('.pdf-search').getByText('本页 1 / 1', { exact: true }).waitFor()
        const hit = page.locator('.pdf-highlights i').first()
        assert(await hit.evaluate(el => {
          const rect = el.getBoundingClientRect(), area = el.closest('.pdf-scroll'), box = area.getBoundingClientRect()
          return area.scrollLeft > 0 && rect.left >= box.left && rect.right <= box.left + area.clientWidth &&
            rect.top >= box.top && rect.bottom <= box.top + area.clientHeight
        }), '搜索命中的右栏文字需要完整进入视野')
        await search.press('Escape')
        assert(await area.evaluate(el => el === document.activeElement))
        const viewport = () => area.evaluate(el => ({ x: el.scrollLeft, y: el.scrollTop }))
        const { x: rightEdge, y: hitTop } = await viewport()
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
        await selectRight()
        await button('解释选文').click()
        await page.locator('.book-reader-assistant').waitFor()
        await settledPage(1, 140)
        assert.equal(await page.evaluate(() => getSelection().toString()), 'RIGHT COLUMN', '打开阅读助手后，同页重绘仍保留选区')
        const rightVisible = () => right.evaluate(el => {
          const rect = el.getBoundingClientRect(), area = el.closest('.pdf-scroll'), box = area.getBoundingClientRect()
          return rect.left >= box.left && rect.right <= box.left + area.clientWidth &&
            rect.top >= box.top && rect.bottom <= box.top + area.clientHeight
        })
        assert(await rightVisible(), '高倍缩放下展开解释选文时，右栏原句应完整留在视口内')
        const assistant = page.locator('.book-reader-assistant')
        assert.equal(await assistant.locator('blockquote').first().innerText(), 'RIGHT COLUMN')
        assert(!await page.locator('.book-pdf-selection').isVisible(), '原文操作条不应继续遮挡 PDF 选区')
        await assistant.getByRole('button', { name: '取消选文' }).click()
        assert(await page.evaluate(() => getSelection().isCollapsed))
        await page.locator('.book-reader-assistant header button[aria-label^="关闭"]').first().click()
        await page.locator('.book-reader-assistant').waitFor({ state: 'hidden' })
        await settledPage(1, 140)
        assert(await rightVisible(), '收起助手后原句仍在视野内')
        const afterAssistant = await viewport()
        assert(Math.abs(afterAssistant.x - rightEdge) < 3, '助手开关不能丢失横向位置 ' + rightEdge + ' → ' + afterAssistant.x)
        assert(Math.abs(afterAssistant.y - hitTop) < 3, '助手开关不能丢失纵向位置 ' + hitTop + ' → ' + afterAssistant.y)
        const failNextPage = () => page.evaluate(() => {
          const getContext = HTMLCanvasElement.prototype.getContext
          HTMLCanvasElement.prototype.getContext = function (...args) {
            if (this.getAttribute('aria-label') === '原文第 2 页') {
              HTMLCanvasElement.prototype.getContext = getContext
              throw new Error('模拟绘制中止')
            }
            return getContext.apply(this, args)
          }
        })
        // 刚移动到右栏便翻页，即使绘制失败也应能回到最后可读的同一栏。
        await failNextPage()
        const originPoint = await area.evaluate(el => {
          el.scrollLeft = Math.round((el.scrollWidth - el.clientWidth) * 0.75)
          el.scrollTop += 20
          const point = { x: el.scrollLeft, y: el.scrollTop }
          document.querySelector('.pdf-toolbar [aria-label="下一页"]').click()
          return point
        })
        assert(originPoint.x > 100)
        await button('返回上次可读页').click()
        await settledPage(1, 140)
        const recovered = await viewport()
        assert(Math.abs(recovered.x - originPoint.x) < 3 && Math.abs(recovered.y - originPoint.y) < 3,
          '绘制失败应还原原页的横纵位置 ' + JSON.stringify({ originPoint, recovered }))
        assert(await page.evaluate(() => getSelection().isCollapsed), '明确取消的选区不能在助手收起时复活')
        assert.equal(await page.locator('.book-pdf-selection').count(), 0)
        // 右边界只能临时保留原中心。用户主动横向滚动后必须按新位置重排。
        await button('阅读助手').click()
        await page.locator('.book-reader-assistant').waitFor()
        await settledPage(1, 140)
        assert((await viewport()).x > 0)
        await area.evaluate(el => { el.scrollLeft = 0 })
        await button('阅读助手').click()
        await page.locator('.book-reader-assistant').waitFor({ state: 'hidden' })
        await settledPage(1, 140)
        assert((await viewport()).x < 3, '主动横移到左边后关闭助手不应跳回右栏')
        assert(await toolbar.locator('.pdf-page-input').evaluate(el => {
          const input = el.querySelector('input').getBoundingClientRect(), count = el.querySelector('span').getBoundingClientRect()
          return count.left >= input.right && count.top < input.bottom
        }), '窄窗下当前页与总页数保持在同一行')
        await pdfButton('缩至 25%').click()
        await idle()
        assert.match(await page.locator('.pdf-hint').innerText(), /25%.*仍需上下滚动/)
        await pdfButton('适合宽度').click()
        await idle()
        assert.equal(await page.locator('.pdf-hint').count(), 0, '恢复宽度后不应残留最小比例提示')
        await selectRight()
        await area.click({ position: { x: 5, y: 50 } })
        await page.locator('.book-pdf-selection').waitFor({ state: 'detached' })
        assert(await page.evaluate(() => getSelection().isCollapsed), '点击页外空白应取消选文')
        await pdfButton('开启夜间反色').click()
        assert.equal(await area.evaluate(el => getComputedStyle(el).colorScheme), 'dark')
        await pdfButton('关闭夜间反色').click()
        // 目标页未绘出时不能让侧栏沿用上次成功显示的页码。
        await failNextPage()
        await selectRight()
        await pdfButton('下一页').click()
        await page.locator('.pdf-placeholder[role=alert]').waitFor()
        assert.equal(await page.locator('.book-pdf-selection').count(), 0, '换页失败也不能保留上一页的可操作选文')
        await page.locator('.book-quick-nav').getByRole('button', { name: '目录', exact: true }).click()
        await page.locator('.book-nav-tabs').getByRole('button', { name: '书签' }).click()
        assert(await page.locator('.book-side-add').isDisabled())
        assert(await page.locator('.book-reader-left').evaluate(el => {
          const side = el.getBoundingClientRect(), tools = document.querySelector('.pdf-toolbar').getBoundingClientRect()
          return side.right <= tools.left + 1
        }), '文档导航和书签不能遮挡 PDF 工具条')
        assert.equal((await api(book)).bookmarks.length, 0)
        await button('收起书籍导航').click()
        await button('重试本页').click()
        await page.locator('.pdf-no-text').waitFor()
        await settledPage(2, 100)
        await pdfButton('适合整页').click()
        await idle()
        assert(await area.evaluate(el => {
          const page = el.querySelector('.pdf-paper').getBoundingClientRect(), area = el.getBoundingClientRect()
          return page.height > 0 && page.top >= area.top && page.bottom <= area.top + el.clientHeight
        }), '无文字层页面也可以适合整页')
        assert(await area.evaluate(el => {
          const page = el.querySelector('.pdf-paper').getBoundingClientRect(), box = el.getBoundingClientRect()
          return Math.abs((page.left + page.right) / 2 - box.left - el.clientWidth / 2) < 2 &&
            Math.abs((page.top + page.bottom) / 2 - box.top - el.clientHeight / 2) < 2
        }), '适合整页时纸面在文档视口内水平和垂直居中')
        await button('标为已读').waitFor()
        const fitted = Number(await percentage.inputValue())
        const wholePage = () => page.waitForFunction(() => {
          const el = document.querySelector('.pdf-scroll'), box = el.getBoundingClientRect()
          const sheet = el.querySelector('.pdf-paper[aria-busy="false"]')?.getBoundingClientRect()
          return sheet && sheet.height > 0 && sheet.top >= box.top && sheet.bottom <= box.top + el.clientHeight &&
            el.scrollHeight <= el.clientHeight + 1 && document.querySelector('.book-finish-trigger')
        })
        const lookupPage = toolbar.getByLabel('当前页码', { exact: true })
        await lookupPage.fill('1')
        await lookupPage.press('Enter')
        await settledPage(1)
        await page.keyboard.press('Alt+ArrowLeft')
        await settledPage(2, fitted)
        assert.equal(await pdfButton('适合整页').getAttribute('aria-pressed'), 'true', '页码查阅返回应恢复整页适配')
        await pdfButton('查找全文').click()
        await wholePage()
        assert(Number(await percentage.inputValue()) < fitted, '适合整页应让出查找栏实际占用的高度')
        await page.locator('.book-quick-nav').getByRole('button', { name: '目录', exact: true }).click()
        await page.locator('.book-reader-left').waitFor()
        await settledPage(2)
        await wholePage()
        await button('收起书籍导航').click()
        await settledPage(2)
        await wholePage()
        await button('关闭查找').click()
        await settledPage(2, fitted)
        await wholePage()
        // 手动比例需保持用户选择。查找栏挤出页底时，不再提示已读。
        await percentage.fill(String(fitted - 1))
        await percentage.press('Enter')
        await settledPage(2, fitted - 1)
        await button('标为已读').waitFor()
        await pdfButton('查找全文').click()
        await page.waitForFunction(() => {
          const el = document.querySelector('.pdf-scroll')
          return el.scrollHeight > el.clientHeight + 2 && !document.querySelector('.book-finish-trigger')
        })
        assert.equal(Number(await percentage.inputValue()), fitted - 1)
        await button('关闭查找').click()
        await button('标为已读').waitFor()
        await page.setViewportSize({ width: 1366, height: 768 })
        console.log('PDF 高倍横向查找、选区取消、夜读与无文字层整页适配通过')
      }
    }
    if (!only || only === 'rotation') {
      const data = mixedPdf()
      const path = resolve(root, '..', randomUUID() + '.pdf')
      fs.writeFileSync(path, data, { flag: 'wx' })
      const sha256 = createHash('sha256').update(data).digest('hex')
      const imported = await api('/books/import', { generation, items: [{ path, sha256 }] })
      await page.goto(origin)
      await openGrid()
      await page.locator('.books-item[data-book="' + imported.items[0].book.id + '"] .books-cover').click()
      const field = page.getByLabel('当前页码', { exact: true })
      // 对比文字层或高亮与真实画布上的黑色像素，避免只检查两个同样偏移的 DOM 元素。
      const coversInk = el => {
        const canvas = el.closest('.pdf-paper').querySelector('.pdf-canvas canvas')
        const { width, height } = canvas
        const pixels = canvas.getContext('2d').getImageData(0, 0, width, height).data
        const box = canvas.getBoundingClientRect(), rect = el.getBoundingClientRect()
        let ink = 0, covered = 0
        for (let i = 0; i < width * height; i++) {
          if (pixels[4 * i] >= 120 || pixels[4 * i + 3] <= 160) continue
          ink++
          const x = box.left + i % width * box.width / width
          const y = box.top + Math.floor(i / width) * box.height / height
          if (x >= rect.left - 2 && x <= rect.right + 2 && y >= rect.top - 2 && y <= rect.bottom + 2) covered++
        }
        return covered / ink > 0.95
      }
      for (const n of [1, 2, 3, 4, 5, 2]) {
        if (n > 1) {
          await field.fill(String(n))
          await field.press('Enter')
        }
        const paper = page.locator('.pdf-paper[aria-busy="false"]')
        await paper.locator('canvas[aria-label="原文第 ' + n + ' 页"]').waitFor()
        const line = paper.locator('.pdf-text-layer span').filter({ hasText: 'GATE ' + n })
        assert(await line.evaluate(coversInk), '第 ' + n + ' 页文字层错位')
      }
      await button('查找全文').click()
      const find = page.getByLabel('查找文档全文', { exact: true })
      await find.fill('GATE 2')
      await find.press('Enter')
      assert(await page.locator('.pdf-highlights i').first().evaluate(coversInk), '旋转页高亮与原文不重合')
      await find.press('Escape')
      await back()
      console.log('横竖混排、三个旋转角度的文字层和查找高亮通过')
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
      await openGrid()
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
      await backToDetail('书签', '第 3 图')
      console.log('EPUB 复用图片建签与回跳、坏章部分检索、UTF-16 正文通过')
    }
    if (!only || only === 'reread') {
      // 试开开篇失败不能留下普通切章的重试入口。重新开始一轮后，旧提示和旧位置都要核对。
      await page.goto(origin)
      await openGrid()
      await page.locator('.books-item[data-book="' + firstBook.id + '"] .books-cover').click()
      const heading = page.locator('.book-chapter h1')
      await heading.waitFor()
      const before = await heading.getAttribute('aria-label')
      const history = async () => {
        await page.mouse.move(260, 200)
        await page.mouse.move(260, 2)
        await page.locator('.book-reader-toolbar [aria-label="阅读记录"]').click()
        await button('从头重读').waitFor()
      }
      const first = '**/api/books/' + firstBook.id + '/chapters/0'
      const failed = page.locator('.book-reader .books-alert')
      const previous = page.locator('.journey-list button').filter({hasText: '重读前'})
      await history()
      await page.route(first, route => route.fulfill({status: 503, json: {detail: '测试开篇不可用'}}), {times: 1})
      await button('从头重读').click()
      await failed.filter({hasText: '测试开篇不可用'}).waitFor()
      assert.equal(await heading.getAttribute('aria-label'), before)
      assert.equal(await button('重试切章').count(), 0)
      assert.equal(await previous.count(), 0)
      // 先收到重读记录，后收到进度写入结果。后一条完成前不能提示成功或把用户带到不可点击的页眉。
      const done=page.getByText('已从头重读，原位置保存在阅读记录中。', {exact:true})
      const reader=page.locator('.book-reader')
      const statePath='**/api/books/'+firstBook.id+'/state'
      let release
      const pending=new Promise(resolve=>{release=resolve})
      const holdStart=async route=>{
        if(route.request().postDataJSON()?.chapter===0)await pending
        await route.continue()
      }
      await page.route(statePath,holdStart)
      try{
        const writing=page.waitForRequest(req=>req.url().endsWith('/books/'+firstBook.id+'/state')&&req.postDataJSON()?.chapter===0)
        await button('从头重读').click()
        await writing
        assert(await reader.evaluate(el=>el.inert))
        assert(!await done.isVisible())
        await page.getByText('正在核对阅读位置…',{exact:true}).waitFor()
      }finally{release()}
      await done.waitFor()
      await page.unroute(statePath,holdStart)
      assert(await reader.evaluate(el=>!el.inert&&el.contains(document.activeElement)),'重读完成后正文应已可操作并接回焦点')
      assert.equal(await failed.count(), 0)
      assert.notEqual(await heading.getAttribute('aria-label'), before)
      await history()
      await previous.first().waitFor()
      assert.equal(await page.locator('.book-travel button').first().getAttribute('aria-label'),'回到重读前')
      assert.equal(await previous.count(), 1)
      await previous.click()
      await page.waitForFunction(title => document.querySelector('.book-chapter h1')?.getAttribute('aria-label') === title, before)
      assert(!await done.isVisible(),'回到原章时不再显示开篇的提示')
      // 新一轮已经登记，写开篇失败时只补交同一条进度，不能重复计次。
      const writes=[]
      const delayWrite=async route=>{
        const data=route.request().postDataJSON()
        if(data?.chapter===0){
          writes.push(data.request_id)
          if(writes.length===1)return route.fulfill({status:503,json:{detail:'测试进度写入失败'}})
        }
        await route.continue()
      }
      await page.route(statePath,delayWrite)
      await history()
      await button('从头重读').click()
      await failed.filter({hasText:'测试进度写入失败'}).waitFor()
      assert(!await done.isVisible())
      await button('重试保存进度').click()
      await page.getByText('阅读进度已保存',{exact:true}).waitFor()
      await page.unroute(statePath,delayWrite)
      assert(writes.length>=2&&writes[0]&&writes[0]===writes[1])
      assert.equal(await failed.count(),0)
      await history()
      await previous.nth(1).waitFor()
      assert.equal(await previous.count(),2)
      await previous.first().click()
      await page.waitForFunction(title => document.querySelector('.book-chapter h1')?.getAttribute('aria-label') === title, before)
      await back()
      console.log('开篇读取、延迟写入、重试保存不重复计次和重读前位置恢复通过')
    }
    if (!only || only === 'compare') {
      const text = ['第一章 夜航', '  🌙 河畔的暮色。', '沿着细窄的纤道继续向前。'.repeat(106), '山在水那边。'].join('\r\n')
      const path = resolve(root, '..', randomUUID() + '.txt')
      fs.writeFileSync(path, text, {flag: 'wx'})
      const sha256 = createHash('sha256').update(text).digest('hex')
      const {items} = await api('/books/import', {generation, items: [{path, sha256}]})
      const book = items[0].book
      const read = () => api('/books/' + book.id)
      const before = await read()
      await page.goto(origin)
      await rail('书架').click()
      await button('更多操作').click()
      await button('双书对照').click()
      const desk = page.locator('.dual-desk[open]')
      const left = desk.locator('.paired-page.is-left')
      await left.locator('.leaf-name').click()
      await desk.getByLabel('在本地书籍中查找').fill(book.title)
      await desk.locator('.pair-picker section>div button').filter({hasText: book.title}).first().click()
      const flow = left.locator('.leaf-flow article').filter({hasText: '河畔的暮色'})
      const quote = await flow.evaluate(el => {
        const range = document.createRange()
        range.selectNodeContents(el)
        getSelection().removeAllRanges()
        getSelection().addRange(range)
        el.dispatchEvent(new MouseEvent('mouseup', {bubbles: true}))
        return range.toString().trim()
      })
      assert(quote.length > 1000)
      await button('交换位置').click()
      const right = desk.locator('.paired-page:not(.is-left)')
      assert.equal(await right.locator('blockquote span').textContent(), quote)
      assert.equal(await desk.locator('.paired-page').first().getAttribute('aria-label'), '左侧书籍')
      // 第一次写入成功而回执丢失，重试必须复用同一请求标识。
      await page.route('**/api/books/' + book.id + '/annotations', async route => {
        const result = await route.fetch()
        assert(result.ok())
        await route.abort()
      }, {times: 1})
      await button('保存摘录').click()
      await right.locator('.leaf-message').filter({hasText: '重试'}).waitFor()
      await button('保存摘录').click()
      await button('已摘录').waitFor()
      await button('结束对照').click()
      const after = await read()
      assert.equal(after.annotations.length, 1)
      const [mark] = after.annotations
      assert.equal(mark.quote, quote)
      const raw = await api('/books/' + book.id + '/chapters/' + mark.chapter)
      assert.equal(raw.text.slice(mark.offset, mark.offset + quote.length), quote)
      assert.deepEqual(after.state, before.state)
      console.log('双书换位、跨段长摘录、回执丢失重试与原进度隔离通过')
    }
    assert.deepEqual(errors, [])
  } finally {
    await browser.close()
  }
}
run().catch(error => { console.error(error); process.exitCode = 1 })
