'use strict'
const assert = require('node:assert/strict')

// 用同一窗口中的 1 CSS px 实线作基准，区分系统缩放取整和浏览器的模拟 DPR。
async function checkPageEdge(page, {engine, theme, shadow=true, systemScale=null, log=true}) {
  const edge = await page.locator('.book-reading-surface').evaluate(surface => {
    const probe = document.createElement('i')
    probe.style.cssText = 'position:absolute;visibility:hidden;pointer-events:none;border:1px solid var(--reader-edge)'
    surface.append(probe)
    try {
      const rule = getComputedStyle(surface, '::before'), reference = getComputedStyle(probe)
      const canvas = document.createElement('canvas').getContext('2d')
      const alpha = color => {
        canvas.clearRect(0, 0, 1, 1)
        canvas.fillStyle = color
        canvas.fillRect(0, 0, 1, 1)
        return canvas.getImageData(0, 0, 1, 1).data[3]
      }
      return {
        dpr:devicePixelRatio, viewport:innerWidth, surface:surface.clientWidth,
        reference:parseFloat(reference.borderLeftWidth), expectedColor:reference.borderLeftColor,
        left:parseFloat(rule.borderLeftWidth), right:parseFloat(rule.borderRightWidth),
        styles:[rule.borderLeftStyle, rule.borderRightStyle],
        colors:[rule.borderLeftColor, rule.borderRightColor],
        alpha:[alpha(rule.borderLeftColor), alpha(rule.borderRightColor)],
        paper:rule.backgroundColor, shadow:rule.boxShadow!=='none',
        width:parseFloat(rule.width), boxSizing:rule.boxSizing
      }
    } finally { probe.remove() }
  })
  if (log) console.log('书页边线', JSON.stringify({engine, theme, systemScale, ...edge}))
  assert(edge.viewport>680, '书页边线检查需要宽屏窗口')
  assert(edge.reference>0 && edge.reference<=1.01, '参考线宽度异常')
  assert(Math.abs(edge.left-edge.reference)<0.01 && Math.abs(edge.right-edge.reference)<0.01,
    '书页边线缺失、加粗或左右不一致')
  assert.deepEqual(edge.styles, ['solid','solid'])
  assert.equal(edge.boxSizing, 'content-box')
  assert(Math.abs(edge.width-Math.min(848,edge.surface-32))<1, '正文纸面宽度不符')
  assert.equal(edge.shadow, shadow)
  if (shadow) {
    assert.deepEqual(edge.colors, [edge.expectedColor,edge.expectedColor])
    assert.notEqual(edge.expectedColor,edge.paper)
    assert(edge.alpha.every(a=>a>0))
  } else {
    assert.deepEqual(edge.alpha,[0,0])
  }
  return edge
}

async function rejectBrokenEdges(page, options) {
  for (const bad of ['border-left-width:0','border-right-width:2px']) {
    const style = await page.addStyleTag({content:'.book-reading-surface::before{'+bad+'!important}'})
    try {
      await assert.rejects(checkPageEdge(page, {...options, log:false}), /书页边线缺失、加粗或左右不一致/)
    } finally { await style.evaluate(node=>node.remove()) }
  }
}

module.exports = {checkPageEdge,rejectBrokenEdges}
