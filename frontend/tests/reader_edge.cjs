'use strict'
const assert = require('node:assert/strict')

// 使用真实窗口尺寸、版芯和开关核对无边框书页。DPR 由调用方分别在浏览器与 WebView2 中验证。
async function checkPageEdge(page, {engine, theme, shadow=false, systemScale=null, log=true}) {
  // 标题可能先于章节内容挂载，等到实际版芯就绪后再读取尺寸。
  await page.locator('.book-reading-surface .book-chapter[aria-busy=false] .book-chapter-text').first().waitFor()
  const edge = await page.locator('.book-reading-surface').evaluate(surface => {
    const root = surface.closest('.book-reader')
    const rule = getComputedStyle(surface, '::before')
    const style = getComputedStyle(surface)
    const paper = surface.querySelector('.book-paper')
    const column = paper.querySelector('.book-chapter')
    const body = column.querySelector('.book-chapter-text')
    const settings = root.querySelector('.reader-options')
    const docked = settings && innerWidth<1100
    const gap = !settings ? null : docked
      ? settings.getBoundingClientRect().top-paper.getBoundingClientRect().bottom
      : settings.getBoundingClientRect().left-body.getBoundingClientRect().right
    return {
      dpr:devicePixelRatio, viewport:innerWidth, surface:surface.clientWidth,
      expectedColor:style.getPropertyValue('--reader-edge').trim(),
      left:parseFloat(rule.borderLeftWidth), right:parseFloat(rule.borderRightWidth),
      paper:style.backgroundColor, canvas:getComputedStyle(root).backgroundColor,
      shadow:rule.boxShadow!=='none', width:parseFloat(rule.width),
      configured:parseFloat(style.getPropertyValue('--reader-width')),
      column:column.getBoundingClientRect().width, available:paper.clientWidth,
      inset:parseFloat(getComputedStyle(paper).getPropertyValue('--page-inset')),
      frameInset:parseFloat(style.getPropertyValue('--reader-inset')),
      bodyWidth:body.getBoundingClientRect().width, docked:!!docked,
      paged:paper.classList.contains('is-paged'), gap
    }
  })
  if (log) console.log('无边框书页', JSON.stringify({engine, theme, systemScale, ...edge}))
  assert(edge.viewport>680, '无边框书页检查需要宽屏窗口')
  assert(edge.left===0 && edge.right===0, '正文两侧不应出现贯穿书页的硬边线')
  assert.equal(edge.paper, edge.canvas, '版芯以外必须延续当前纸色')
  assert(Math.abs(edge.width-Math.min(edge.configured+edge.frameInset*2,edge.surface-32))<1, '纸面宽度不符')
  if(!edge.paged){
    const expectedColumn=Math.min(edge.configured+edge.inset*2,edge.available-32)
    assert(Math.abs(edge.column-expectedColumn)<1, '纸面和正文版芯宽度不一致')
  }
  assert(edge.bodyWidth<=edge.configured+1,'正文不可超过设置的版芯宽度')
  if(edge.docked){
    assert(edge.gap>=0,'底部排版面板不能压住正文')
    assert(edge.surface>=edge.viewport-2,'底栏不能压缩可读宽度')
  }else if(edge.gap!==null)assert(edge.gap>=24, '排版面板需要留出正文右侧的安全间距')
  assert.equal(edge.shadow, shadow, '书页阴影应由阅读偏好控制')
  return edge
}

async function rejectBrokenEdges(page, options) {
  for (const bad of ['border-left:1px solid red','border-right:2px solid red']) {
    const style = await page.addStyleTag({content:'.book-reading-surface::before{'+bad+'!important}'})
    try {
      await assert.rejects(checkPageEdge(page, {...options, log:false}), /正文两侧不应出现贯穿书页的硬边线/)
    } finally { await style.evaluate(node=>node.remove()) }
  }
}

module.exports = {checkPageEdge,rejectBrokenEdges}
