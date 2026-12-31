// 不启动服务、不读写任何书库。TS 模块、静态图片替身和偏好存储均只在本测试进程内使用。
const assert = require('node:assert/strict')
const fs = require('node:fs')
const ts = require('typescript')
const { ref } = require('vue')

require.extensions['.ts'] = (mod, file) => {
  const compilerOptions = { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }
  mod._compile(ts.transpileModule(fs.readFileSync(file, 'utf8'), { compilerOptions }).outputText, file)
}
require.extensions['.jpg'] = mod => { mod.exports = { default: 'sample.jpg' } }
const memory = new Map()
Object.defineProperty(globalThis, 'localStorage', {
  value: { getItem: key => memory.get(key) ?? null, setItem: (key, value) => memory.set(key, value) }
})
const design = require('../src/cover_design.ts')
const { editionArt, editionFor, editionNames, editionPrints, representative } = require('../src/edition_art.ts')
const { canSetVertical, setType } = require('../src/cover_type.ts')
const { useShelf } = require('../src/book_shelf.ts')
const { privacy } = require('../src/privacy.ts')
const key = 'inkdesk.cover.design'
const original = { id: 'same', format: 'txt', title: '潮声', author: '何山', cover_url: null }
const comic = design.asComicCover({ id: 'same', title: '潮声', author: '何山', count: 0, cover_source: 'original' })
const samples = [
  ['潮声'], ['云端最后一班车'], ['山川湖海日月星辰春夏秋冬风花雪月东西南北'],
  ['第一部：从 Part 1 到 Northern Expedition 的漫长海岸旅行，接着走到世界尽头'],
  ['1984'], ['1912—1949'], ['《灯塔》'], ['白鲸（插图珍藏本）'], ['港口（上册）'], ['港口（下册）'],
  ['UninterruptedEnglishTitleWithoutSpaces'], ['无名岛', ''], ['山外有山 第一卷'], ['山外有山 第二卷'],
  ['example.org@《夏夜的信》（1-274）精校版 作者：方白', '作者未知'],
  ['https://example.org/books/＠《河流》（第 12 至 24 章） 作者：林晓', ''],
  ['𠮷野家与㐀林，ＧＬＯＷ·光猫阅读', '龍𠮷'], ['林间《花鸟图》：远方的清晨'], ['<script> & “光与影”', 'A < B'], ['风过，留下雪（新版）', '作者未详'],
]
function typography() {
  assert.equal(editionNames.length - 1, 8)
  assert.equal(design.allSeries.length, 30)
  assert.equal(design.printedTitle({ ...original, title: samples[14][0] }), '夏夜的信')
  assert.equal(design.printedTitle({ ...original, title: samples[15][0] }), '河流')
  assert.equal(design.printedAuthor({ ...original, title: samples[14][0], author: '作者未知' }), '方白')
  assert.equal(design.printedAuthor({ ...original, title: samples[14][0] }), '何山')
  assert.equal(editionFor({ ...original, title: '1984' }).vol, 0)
  assert.equal(editionFor({ ...original, title: '1912—1949' }).vol, 0)
  assert.equal(editionFor({ ...original, title: '港口（上册）' }).vol, 1)
  assert.equal(editionFor({ ...original, title: '港口（下册）' }).vol, 3)
  assert.equal(editionFor({ ...original, title: '《灯塔》' }).title, '灯塔')
  assert.equal(canSetVertical('The Long Road'), false)
  const album = title => editionArt(editionFor({ ...original, title }, { edition: 4, print: 0 }))
  assert(album('港口（下册）').includes('>（下册）</text>'))
  const fullWidth = '𠮷野家与㐀林，ＧＬＯＷ·光猫阅读'
  assert(album(fullWidth).includes('ＧＬＯＷ'))
  const inks = svg => new Set(Array.from(svg.matchAll(/<text [^>]*fill="([^"]+)"/g), m => m[1]))
  assert.equal(inks(album(fullWidth)).size, 2)
  assert.deepEqual([...inks(editionArt(editionFor({ ...original, title: fullWidth },
    { edition: 4, print: 0, ink: '#134e46' })))], ['#134e46'])
  assert(editionArt(editionFor({ ...original, title: '一百种 Design 方法' },
    { edition: 2 }), 'spine').includes('class="rotated-run"'))
  assert(album('无名岛').includes('>无名岛</text>'))
  assert(album('1912—1949').includes('>1912—1949</text>'))
  assert(album('1984').includes('>1984</text>'))
  assert(!album(samples[3][0]).includes('Nort…'))
  assert.equal(editionFor({ ...original, title: samples[10][0] }).title, 'Uninterrupted…')
  const vertical = editionFor({ ...original, title: '港口（上册）' }, { edition: 3, print: 0 })
  for (const face of ['front', 'spine']) {
    const glyphs = editionArt(vertical, face)
    assert.equal((glyphs.match(/rotate\(90 [^)]*\)"><text [^>]*>[（）]<\/text>/g) || []).length, 2)
  }
  assert(editionArt(editionFor({ ...original, title: fullWidth }, { edition: 4 }), 'spine').includes('rotate(90)'))
  const narrow = editionArt(editionFor({ ...original, author: '四方行舟' }, { edition: 2 }), 'spine')
  assert(!narrow.includes('>四方行舟<') && [...'四方行舟'].every(ch => narrow.includes('>'+ch+'<')))
  assert(editionArt(editionFor({ ...original, author: 'A < B' }, { edition: 2 }), 'spine').includes('A &lt; B'))
  for (const volume of [1, 100, 9999]) {
    for (const edition of [6, 7]) {
      for (const [print] of editionPrints[edition].entries()) {
        for (const face of ['front', 'spine']) {
          const svg=editionArt(editionFor(original, { edition, print, volume }), face)
          const number=String(volume).padStart(2, '0')
          const mark=svg.match(/<g class="volume-mark"><text [^>]*font-size="([^"]+)"[^>]*>([^<]+)<\/text>/)
          assert.equal(mark?.[2], number)
          assert(Number(mark[1])*number.length*.69<=(face==='spine'?39:85)+.01)
        }
      }
    }
  }
  let faces = 0
  for (const [title, author = original.author] of samples) {
    const book = Object.freeze({ ...original, title, author })
    const layout = setType(design.printedTitle(book), { x: 20, y: 15, w: 123, h: 82, size: 26, vertical: true })
    assert(layout.lines.every(l => l.length <= 123 && l.y <= 97 && l.y >= 15), title)
    assert(layout.lines.every(l => !/^[，。、？！》）]/.test(l.text) && !/[《（]$/.test(l.text)), title)
    for (let edition = 1; edition < editionNames.length; edition++) {
      for (const [print] of editionPrints[edition].entries()) {
        const data = editionFor(book, { edition, print })
        assert(Array.from(data.title).length <= 20)
        for (const face of ['front', 'spine', 'back']) {
          const svg = editionArt(data, face)
          assert(svg.startsWith('<svg ') && svg.endsWith('</svg>'))
          assert(!/NaN|undefined|Infinity|作者未详|作者未知|<script>/.test(svg), [title, edition, print, face].join('/'))
          if (title.startsWith('Uninterrupted') && face === 'spine') {
            assert(svg.includes('rotate(90)') && svg.includes('Uninterrupted'))
          }
          faces++
        }
      }
    }
    assert.equal(book.title, title)
  }
  return faces
}
async function settings() {
  const originals = [original, { ...original, id: 'other', title: '冬日行船' }]
  memory.set(key, JSON.stringify({ favorites: ['wash', 'petal'], books: {} }))
  design.hydrateCoverDesign()
  for (const book of originals) {
    assert.equal(design.bindingFor(book).series, design.defaultFor(book, design.defaultChoices('novel')).series)
  }
  assert.equal(design.defaultScope(comic), 'eligible')
  assert.equal(design.defaultScope(design.asComicCover({ ...comic, count: 1 }, false)), 'picture')
  assert.equal(design.defaultScope(design.asComicCover({ ...comic, has_custom: true })), 'picture')
  assert.equal(design.defaultScope({ ...original, removed: true }), 'private')
  assert.equal(design.defaultScope({ ...original, format: 'web' }), 'online')
  assert.equal(design.defaultScope({ ...original, cover_sha256: 'a'.repeat(64) }), 'picture')
  privacy.value.works.same = { hideRecent: true }
  assert.equal(design.defaultScope(original), 'private')
  privacy.value.works = {}
  const pool = editionNames.slice(1).map((_, i) => representative(i + 1))
  await design.commitCovers({ family: 'novel', defaults: pool })
  await design.commitCovers({ family: 'comic', defaults: [representative(7)] })
  const expected = originals.map(b => design.effectiveChoice(b))
  design.hydrateCoverDesign()
  assert.deepEqual(originals.toReversed().map(b => design.effectiveChoice(b)), expected.toReversed())
  assert.deepEqual(design.effectiveChoice(comic), representative(7))
  assert.deepEqual(design.coverDesign.value.books, {})
  assert.deepEqual(design.coverDesign.value.favorites, ['wash', 'petal'])
  await design.commitCovers({ items: [original], choice: () => ({ edition: 3, print: 0 }) })
  const shelf = useShelf(ref(originals), ref([]), ref([]), ref([]))
  shelf.filters.value = { cover: ['personal'] }
  assert.deepEqual(shelf.visible.value.map(b => b.id), [original.id])
  await design.commitCovers({ family: 'novel', defaults: [representative(5)] })
  design.hydrateCoverDesign()
  assert.equal(design.defaultScope(original), 'personal')
  assert.equal(editionFor(original).c, 3)
  assert.equal(editionFor(comic).c, 7)
  assert.equal(editionFor(originals[1]).c, 5)
  assert.deepEqual(shelf.visible.value.map(b => b.id), [original.id])
  await design.commitCovers({ family: 'novel', defaults: design.coverDesign.value.defaultUndo.novel })
  assert.equal(editionFor(original).c, 3)
  assert.deepEqual(design.effectiveChoice(originals[1]), expected[1])
  await design.commitCovers({ items: [original], choice: () => ({ locked: true, edition: 3 }) })
  assert.equal(design.defaultScope(original), 'locked')
  const sensitive = { edition: 4, photo: true, focusX: 20, spine: '个人专属', imprint: '题印', memo: '私密', volume: 4 }
  assert.deepEqual(design.styleOnly(sensitive), { edition: 4 })
  await assert.rejects(design.commitCovers({ family: 'comic', defaults: [sensitive] }))
  const oldImage = { ...original, cover_url: '/api/covers/sample', cover_sha256: '1'.repeat(64) }
  assert.equal(design.usePicture(oldImage, { insteadOf: oldImage.cover_sha256 }), false)
  assert.equal(design.usePicture({ ...oldImage, cover_sha256: '2'.repeat(64) }, { insteadOf: oldImage.cover_sha256 }), true)
  for (const invalid of [{ edition: 99 }, { edition: 3, print: 6 }, { edition: 4, print: 7 }, sensitive]) {
    const raw = JSON.stringify({ favorites: [], books: {}, defaults: { novel: [invalid] } })
    memory.set(key, raw)
    design.hydrateCoverDesign()
    assert(design.coverProblem.value)
    await assert.rejects(design.commitCovers({ family: 'comic', defaults: [] }))
    assert.equal(memory.get(key), raw)
  }
  design.coverDrafts.novel = { pool, active: pool[2], multiple: true }
  memory.clear()
  design.hydrateCoverDesign()
  assert.deepEqual(design.coverDrafts, {})
  assert.deepEqual(design.defaultChoices('novel'), [])
}
const faces = typography()
settings().then(() => console.log('装帧排印与规则检查通过，' + samples.length + ' 组题名，' + faces + ' 个 SVG 书面。'))
  .catch(error => { console.error(error); process.exitCode = 1 })
