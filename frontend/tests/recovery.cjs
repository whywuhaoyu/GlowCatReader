// 仅供 scripts/smoke.py 的独立示例库使用。读回服务端状态，避免只断言提示文案。
const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')
const { randomUUID } = require('node:crypto')
const { resolve } = require('node:path')
const { readFileSync } = require('node:fs')

async function test() {
  const [, , origin, root] = process.argv
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
  assert(root)
  const browser = await chromium.launch({ channel: 'msedge', headless: true })
  try {
    const page = await browser.newPage({ viewport: { width: 1160, height: 720 }, locale: 'zh-CN' })
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    page.setDefaultTimeout(9000)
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
    const books = (await api('/books')).items
    const id = books.find(x => x.title === '雾港来信').id
    const path = '/books/' + id
    const get = () => api(path)
    const initial = await get()
    assert.equal(initial.state.chapter, 6)
    const current = await api(path + '/state', {
      generation: boot.generation, request_id: randomUUID(), session_id: randomUUID(),
      ...(initial.state.revision == null ? {} : { base_revision: initial.state.revision }),
      chapter: 7, offset: 65, duration_seconds: 6
    })
    const button = name => page.getByRole('button', { name, exact: true }).first()
    const click = name => button(name).click()
    const ready = () => page.locator('.folio-masthead').getByRole('button',{name:'书架',exact:true,disabled:false}).waitFor()
    const card = book => page.locator('.books-item[data-book="' + book + '"]')
    const open = () => card(id).locator('.books-cover').click()
    const back = async () => {
      await page.mouse.move(512, 2)
      await click('返回书架')
      await card(id).waitFor()
    }
    const heading = page.locator('.book-chapter h1')
    // 首次升级时设备上已有标记，库中尚无对应键。普通重载还要保留防抖期间未发出的修改。
    const markers = 'inkdesk.shelf.markers'
    await page.goto(origin + '/api/health')
    const legacy = { [id]: ['later'] }
    await page.evaluate(([k, v]) => localStorage.setItem(k, JSON.stringify(v)), [markers, legacy])
    // 模拟上次选择深色、端口变化后本机偏好尚未读回。此时不应切成浅色或挂载故障页。
    await page.route(origin + '/', async route => {
      const response = await route.fetch()
      const html = await response.text()
      await route.fulfill({ response, body: html.replace('<html ', '<html data-night-start ') })
    }, { times: 1 })
    let resume
    const opening = new Promise(resolve => { resume = resolve })
    await page.route('**/api/bootstrap', async route => {
      await opening
      await route.continue()
    }, { times: 1 })
    try {
      await page.goto(origin)
      await page.locator('.opening-shelf').waitFor({ state: 'attached' })
      assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark')
      assert.equal(await page.getByText('无法打开书库', { exact: true }).count(), 0)
      assert.equal(await page.locator('.first-light').isVisible(), true)
      assert.equal(await page.evaluate(() => localStorage.getItem('inkdesk.theme')), null)
    } finally {
      resume()
    }
    await ready()
    assert.deepEqual((await api('/preferences')).items[markers], legacy)
    const dirty = { [id]: ['later', 'paused'] }
    const oldLocation = { project: 'old-work', chapter: 'old-chapter', caret: 51, scroll: 92 }
    const legacyKey = 'inkdesk.writing.location.' + boot.generation
    await page.evaluate(([k, v]) => localStorage.setItem(k, JSON.stringify(v)), [legacyKey, oldLocation])
    await page.evaluate(([k, v, generation]) => {
      localStorage.setItem(k, JSON.stringify(v))
      localStorage.setItem('inkdesk.preferences.owner.v1', JSON.stringify({ generation, dirty: [k] }))
    }, [markers, dirty, boot.generation])
    await page.reload()
    await ready()
    const migrated = (await api('/preferences')).items
    assert.deepEqual(migrated[markers], dirty)
    assert.equal(migrated['inkdesk.writing.location'], undefined)
    assert.deepEqual(await page.evaluate(k => JSON.parse(localStorage.getItem(k)), legacyKey), oldLocation)
    await click('书架')
    let writes = 0
    page.on('request', request => {
      if (request.method() === 'POST' && request.url().endsWith(path + '/state')) writes++
    })
    // 字体列表单独失败时仍能打开正文，回退与重读由 reader_reliability.cjs 验证。
    // 开书时按书号一次读取全局排版和本书覆盖项。
    for (const endpoint of [path, '/books/settings?**', path + '/chapters/7']) {
      const pattern = '**/api' + endpoint
      const fail = route => route.fulfill({ status: 503, json: { detail: '模拟读取中断' } })
      await page.route(pattern, fail)
      const previous = await get()
      await open()
      await page.locator('.book-reader .books-alert').filter({ hasText: '模拟读取中断' }).waitFor()
      await page.waitForTimeout(2100)
      await page.unroute(pattern, fail)
      await back()
      assert.equal(writes, 0, endpoint)
      const actual = await get()
      assert.deepEqual(actual.state, current)
      assert.equal(actual.duration_seconds, previous.duration_seconds)
    }
    const key = 'inkdesk.book-state-pending.v1:' + boot.generation + ':' + id
    async function stale(versioned) {
      const pending = {
        generation: boot.generation, session_id: randomUUID(), request_id: randomUUID(),
        ...(versioned ? { base_revision: initial.state.revision } : {}), chapter: 6,
        chapter_length: 200, offset: 19, page: 1, scroll: 0, zoom: 1, duration_seconds: 8
      }
      await page.evaluate(([key, value]) => localStorage.setItem(key, JSON.stringify(value)), [key, pending])
      await open()
      await button('继续已保存位置').waitFor()
      assert.equal((await get()).state.chapter, 7)
      assert.equal(await page.locator('.book-window-tools .book-tool').count(), 0, '核对页保留窗口控件，隐藏不可用的阅读操作')
    }
    await stale(false)
    await click('继续已保存位置')
    await heading.waitFor()
    assert.match(await heading.innerText(), /第8章/)
    await back()
    await stale(true)
    await click('使用待恢复位置')
    await heading.waitFor()
    assert.match(await heading.innerText(), /第7章/)
    assert.equal((await get()).state.chapter, 6)
    assert.equal(await page.evaluate(k => localStorage.getItem(k), key), null)
    await back()

    // 写入尚未返回时继续翻页。另一会话先提交，409 后应保留等待期间的新落点和时长。
    const saveRoute = '**/api' + path + '/state'
    const readPending = () => page.evaluate(k => JSON.parse(localStorage.getItem(k) || 'null'), key)
    let release
    const gate = new Promise(resolve => { release = resolve })
    let outgoing
    const hold = async route => {
      const body = route.request().postDataJSON()
      if (!outgoing && body.chapter === 7) {
        outgoing = body
        await gate
      }
      await route.continue()
    }
    await page.route(saveRoute, hold)
    let earlier
    try {
      await open()
      await heading.waitFor()
      await page.mouse.move(510, 2)
      await click('下一章')
      await page.getByRole('heading', { name: /第8章/ }).waitFor()
      for (let i = 0; !outgoing && i < 80; i++) await page.waitForTimeout(50)
      assert(outgoing && outgoing.offset === 0)
      await api(path + '/state', {
        generation: boot.generation, request_id: randomUUID(), session_id: randomUUID(),
        base_revision: outgoing.base_revision, chapter: 2, offset: 0, duration_seconds: 1
      })
      earlier = await get()
      await page.locator('.book-paper').click()
      await page.keyboard.press('PageDown')
      await page.waitForTimeout(1850)
    } finally {
      release()
    }
    await button('核对阅读位置').waitFor()
    assert.equal(await page.locator('.book-footer-save').textContent(), '待核对')
    const held = await readPending()
    assert(held.offset > outgoing.offset && held.duration_seconds > outgoing.duration_seconds)
    assert.deepEqual((await get()).state, earlier.state)
    await page.unroute(saveRoute, hold)
    await click('核对阅读位置')
    await click('使用待恢复位置')
    await heading.waitFor()
    const accepted = await get()
    assert.equal(accepted.state.offset, held.offset)
    assert.equal(accepted.duration_seconds, earlier.duration_seconds + held.duration_seconds)
    await back()

    // 超过单次 60 秒的恢复记录。第一段已提交但应答中断，重试只补记余下的秒数。
    const base = await get()
    const segments = {
      generation: boot.generation, request_id: randomUUID(), session_id: randomUUID(),
      base_revision: base.state.revision, chapter: 6, offset: 17, chapter_length: 200,
      page: 1, zoom: 1, scroll: 0, duration_seconds: 60, remaining_seconds: 7
    }
    await page.evaluate(([key, value]) => localStorage.setItem(key, JSON.stringify(value)), [key, segments])
    await page.route(saveRoute, async route => {
      const response = await route.fetch()
      assert.equal(response.status(), 200)
      await response.dispose()
      await route.abort('failed')
    }, { times: 1 })
    await open()
    await button('重新打开').waitFor()
    assert.equal((await get()).duration_seconds, base.duration_seconds + 60)
    assert.deepEqual(await readPending(), segments)
    await click('重新打开')
    await heading.waitFor()
    const restored = await get()
    assert.equal(restored.duration_seconds, base.duration_seconds + 67)
    assert.equal(restored.state.offset, 17)
    assert.equal(await readPending(), null)
    await back()

    // 只替代助手返回的历史候选。预览、勾选、编辑、取消均走真实组件，取消不得写作品。
    const projects = '/workbench/writing/projects'
    const summary = (await api(projects)).find(item => item.title === '海边旧事')
    const projectPath = projects + '/' + summary.id
    const project = await api(projectPath)
    const suggestions = '**/api' + projectPath + '/questions'
    const candidate = { goal: '', setting: '旧港', character_cards: [], chapter_plans: [] }
    await page.route(suggestions, route => route.fulfill({ json: [{
      id: randomUUID(), task_kind: 'writing_preparation', status: 'completed', termination_reason: 'normal',
      writing_project_id: project.id, writing_chapter_id: '', writing_stale: false, text: '预览样本',
      preparation_candidate: candidate, reviewed_versions: [], fact_candidates: [], review_findings: [],
      created_at: project.created_at, updated_at: project.updated_at
    }] }))
    await click('写作')
    const entry = page.locator('.ink-library article').filter({ hasText: project.title })
    await entry.getByRole('button', { name: '继续写作' }).click()
    await page.locator('.ink-sections summary').click()
    await click('故事方向')
    if (!await page.locator('.ink-reference-tabs').isVisible()) await click('切换写作资料')
    await page.locator('.ink-reference-tabs').getByRole('button', { name: '助手', exact: true }).click()
    await click('预览并编辑准备候选')
    const dialog = page.locator('.writing-dialog[role=dialog]')
    const change = dialog.locator('.preparation-changes')
    assert((await change.innerText()).includes('故事方向'))
    const authorize = change.getByRole('checkbox')
    assert(!await authorize.isChecked())
    const aligned = await authorize.evaluate(input => {
      const box = input.getBoundingClientRect()
      const range = document.createRange()
      range.selectNodeContents(input.parentElement.lastChild)
      const line = range.getClientRects()[0]
      return line.left > box.right && line.top < box.bottom && line.bottom > box.top
    })
    assert(aligned, '移除确认框应与文案首行对齐')
    await authorize.check()
    await dialog.locator('textarea').nth(1).fill('重新核对设定')
    assert(!await authorize.isChecked())
    await dialog.getByRole('button', { name: '取消', exact: true }).click()
    await dialog.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.equal(await dialog.locator('textarea').nth(1).inputValue(), '重新核对设定')
    assert(await dialog.evaluate(el => el.contains(document.activeElement)), '继续编辑后键盘焦点仍在候选窗内')
    await page.keyboard.press('Escape')
    await dialog.getByRole('button', { name: '放弃修改', exact: true }).click()
    await dialog.waitFor({ state: 'hidden' })
    assert.deepEqual(await api(projectPath), project)
    await page.unroute(suggestions)
    await page.reload()
    await ready()
    await click('书架')
    await card(id).waitFor()

    const [a, b, c] = books.map(item => item.id)
    const toggle = async (book, off = false) => {
      await card(book).click({ button: 'right' })
      await page.locator('.shelf-context').getByRole('button', { name: off ? '取消收藏' : '收藏', exact: true }).click()
    }
    const dataPanel = async () => { await click('设置'); await click('数据与备份') }
    const favorites = async ids => {
      const local = await page.evaluate(key => JSON.parse(localStorage.getItem(key) || '{}'), markers)
      const saved = (await api('/preferences')).items[markers] || {}
      for (const items of [local, saved]) {
        assert.deepEqual(Object.keys(items).filter(id => items[id].includes('favorite')).sort(), ids.slice().sort())
      }
    }
    await toggle(a)
    await dataPanel()
    await click('创建备份')
    await button('核对并恢复').waitFor()
    const createdBackup = (await api('/backups')).find(item => !item.preservation)
    assert(createdBackup && createdBackup.label.includes('无原位置引用'))
    await favorites([a])
    await page.locator('.pref-return').click()
    await toggle(a, true)
    await toggle(b)
    await dataPanel()
    await click('核对并恢复')
    await button('确认恢复备份').waitFor()
    await favorites([b])
    // 仅模拟后端要求再次核对的响应。真正的保全和拒绝切库路径见 test_online.py。
    const preserveRoute = '**/api/restore/commit'
    await page.route(preserveRoute, route => route.fulfill({ status: 409, json: { detail: {
      code: 'preservation_required', confirmation: 'test-only', name: '保全样本.zip',
      message: '1 章离线正文校验异常，保全包不能直接恢复。'
    } } }), { times: 1 })
    await click('确认恢复备份')
    const archive = page.locator('dialog.archive-window[open]')
    await button('已核对保全，继续恢复').waitFor()
    assert.equal(await archive.locator(':focus').innerText(), '取消')
    assert((await archive.innerText()).includes('保全样本.zip'))
    await page.keyboard.press('Escape')
    await archive.waitFor({ state: 'hidden' })
    assert.equal((await api('/bootstrap')).generation, boot.generation)
    await favorites([b])
    await click('核对并恢复')
    await button('确认恢复备份').waitFor()
    const failHydration = route => route.request().method() === 'GET'
      ? route.fulfill({ status: 503, json: { detail: '偏好读取失败' } }) : route.continue()
    await page.route('**/api/preferences', failHydration)
    // 先确认服务确实切库，再检查故意注入的前端偏好读取失败。
    const committed = page.waitForResponse(response =>
      response.url() === origin + '/api/restore/commit' && response.request().method() === 'POST')
    await click('确认恢复备份')
    assert.equal((await committed).status(), 200, '恢复提交失败，尚未进入偏好重载阶段')
    await button('重新加载').waitFor()
    assert.notEqual((await api('/bootstrap')).generation, boot.generation)
    await page.locator('.toastline').getByRole('button', { name: '关闭提示' }).click()
    assert(await button('重新加载').isVisible(), '关闭通知后仍应允许重试')
    await page.unroute('**/api/preferences', failHydration)
    await click('重新加载')
    await button('继续阅读').waitFor()
    await click('书架')
    await card(a).waitFor()
    await favorites([a])
    await toggle(c)
    await dataPanel()
    await favorites([a, c])
    await page.reload()
    await button('继续阅读').waitFor()
    await favorites([a, c])
    // 服务已经切库，只有成功应答在途中丢失。不能继续使用恢复前的内存状态。
    const previous = (await api('/bootstrap')).generation
    await dataPanel()
    const backup = (await api('/backups')).find(item => !item.preservation && item.path === createdBackup.path)
    assert(backup)
    await page.locator('.archive-row').filter({ hasText: backup.path.split(/[\\/]/).at(-1) })
      .getByRole('button', { name: '核对并恢复' }).click()
    await page.route('**/api/restore/commit', async route => {
      const response = await route.fetch()
      assert.equal(response.status(), 200)
      await response.dispose()
      await route.abort('failed')
    }, { times: 1 })
    await click('确认恢复备份')
    await button('继续阅读').waitFor()
    assert.notEqual((await api('/bootstrap')).generation, previous)
    await favorites([a])
    // 还要从已切换的书库读出托管原图，防止只有漫画元数据恢复成功。
    const restoredComics = (await api('/comics')).items
    assert.deepEqual(restoredComics.map(item => item.title), ['归岸'])
    const restoredComic = await api('/comics/detail/' + restoredComics[0].id)
    assert.deepEqual(restoredComic.chapters.map(chapter => chapter.page_count), [1])
    const recoveredPage = await page.request.get(origin + '/api/comics/chapters/' + restoredComic.chapters[0].id + '/pages/0')
    assert.equal(recoveredPage.status(), 200)
    assert((await recoveredPage.body()).equals(readFileSync(resolve(root, 'examples', '归岸', '01.png'))), '恢复后的托管漫画应与原件一致')
    // 同代本地缓存有异常时保留本机原值并允许进入，不能阻断整座书库。
    const generation = (await api('/bootstrap')).generation
    await page.evaluate(({ generation, markers }) => {
      localStorage.setItem('inkdesk.preferences.owner.v1', JSON.stringify({
        generation, dirty: [markers, 'inkdesk.reading.layouts']
      }))
      localStorage.setItem(markers, '{bad')
      localStorage.setItem('inkdesk.reading.layouts', JSON.stringify(['甲'.repeat(530000)]))
    }, { generation, markers })
    await page.reload()
    await button('继续阅读').waitFor()
    assert.equal(await page.evaluate(key => localStorage.getItem(key), markers), '{bad')
    assert.equal((await api('/preferences')).items[markers][a].includes('favorite'), true)
    // 隐私记录损坏时，进入保护页前不能清除同代缓存，也不能短暂请求书库、封面或订阅。
    const privacyKey = 'inkdesk.privacy'
    const hidden = { localOnly: true, works: { [id]: { private: true, hideCover: true } } }
    await api('/preferences', { generation, items: { [privacyKey]: hidden } })
    await page.evaluate(([key, data]) => localStorage.setItem(key, JSON.stringify(data)), [privacyKey, hidden])
    const beforeProtection = await api('/preferences')
    delete beforeProtection.items[privacyKey]
    beforeProtection.invalid.push(privacyKey)
    const fetches = []
    const watchProtection = request => {
      const path = new URL(request.url()).pathname
      if (path.startsWith('/api/') && !['/api/bootstrap', '/api/preferences'].includes(path)) fetches.push(path)
    }
    page.on('request', watchProtection)
    await page.route('**/api/preferences', route => route.fulfill({ json: beforeProtection }), { times: 1 })
    await page.reload()
    await page.locator('.privacy-block').waitFor()
    await page.keyboard.press('Control+k')
    await page.keyboard.press('Control+2')
    await click('重设隐私偏好')
    await click('取消')
    assert.equal(await page.locator('img:not(.folio-nameplate img):visible').count(), 0)
    assert.equal((await page.locator('body').innerText()).includes('雾港来信'), false)
    assert.equal(await page.evaluate(key => localStorage.getItem(key), privacyKey), JSON.stringify(hidden))
    assert.deepEqual(fetches, [])
    page.off('request', watchProtection)
    await click('重新加载')
    await ready()
    await click('书架')
    await page.locator('.books-item').first().waitFor()
    assert.equal(await card(id).count(), 0)
    assert.deepEqual((await api('/preferences')).items[privacyKey], hidden)
    // 模拟重设成功但确认响应丢失，重载不能把先前待同步的联网选择写回。
    const sourceKey = 'inkdesk.sources'
    await page.evaluate(({ generation, privacyKey, sourceKey }) => {
      localStorage.setItem(privacyKey, JSON.stringify({ localOnly: false }))
      localStorage.setItem(sourceKey, JSON.stringify({ defaults: { novel: '', comic: '' } }))
      localStorage.setItem('inkdesk.preferences.owner.v1', JSON.stringify({ generation, dirty: [privacyKey, sourceKey] }))
    }, { generation, privacyKey, sourceKey })
    await page.route('**/api/preferences', route => route.fulfill({ json: beforeProtection }), { times: 1 })
    await page.reload()
    await page.locator('.privacy-block').waitFor()
    await page.route('**/api/preferences/privacy-reset', route => route.abort('failed'), { times: 1 })
    await click('重设隐私偏好')
    await click('确认重设')
    await page.locator('.toastline[role=alert]').waitFor()
    // 库中仅本地偏好已经生效。同时注入单独的来源偏好故障，核对两类默认范围。
    const damagedSources = await api('/preferences')
    const sourceBefore = damagedSources.items[sourceKey]
    delete damagedSources.items[sourceKey]
    damagedSources.invalid.push(sourceKey)
    await page.route('**/api/preferences', route => route.fulfill({ json: damagedSources }), { times: 1 })
    await click('重新加载')
    await ready()
    assert.deepEqual((await api('/preferences')).items[privacyKey], hidden)
    assert.deepEqual((await api('/preferences')).items[sourceKey], sourceBefore)
    const defaults = await page.evaluate(key => JSON.parse(localStorage.getItem(key)).defaults, sourceKey)
    assert.deepEqual(defaults, { novel: '!missing', comic: '!missing' })
    assert.deepEqual(await page.evaluate(() => JSON.parse(localStorage.getItem('inkdesk.preferences.owner.v1')).dirty), [])
    await api('/preferences', { generation, items: { [sourceKey]: { defaults: { novel: 'restored', comic: '' } } } })
    await page.reload()
    await ready()
    assert.equal(await page.evaluate(key => JSON.parse(localStorage.getItem(key)).defaults.novel, sourceKey), 'restored')
    assert.deepEqual(errors, [])
    console.log('开书异常、进度核对、准备候选、保全确认、收藏恢复与重试通过')
  } finally {
    await browser.close()
  }
}
test().catch(error => { console.error(error); process.exitCode = 1 })
