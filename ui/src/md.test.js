import assert from 'node:assert/strict'
import { test } from 'node:test'
import { md } from './md.js'

test('links with an unsafe scheme become plain text', () => {
  for (const u of ['javascript:alert(1)', 'JavaScript:alert(1)', '\u0001javascript:alert(1)', 'data:text/html,x', 'vbscript:x']) {
    assert.equal(md(`[a](${u})`).includes('href'), false, u)
    assert.equal(md(`![a](${u})`).includes('src'), false, u)
  }
})

test('web, mail, relative and in-app links work', () => {
  for (const u of ['https://example.org/a:b', 'mailto:a@example.org', '#/wiki/x', 'other.md', '/files/a:b.png']) {
    assert.ok(md(`[a](${u})`).includes(`href="${u}"`), u)
  }
  assert.ok(md('![a](img.png)', '/files/slides/d/').includes('src="/files/slides/d/img.png"'))
})

test('raw HTML is escaped', () => {
  assert.equal(md('<img src=x onerror=alert(1)>').includes('<img'), false)
})

// A tag may hold only the attributes the renderer writes, whatever the text around it says.
const attrs = (html) => [...html.matchAll(/<\w+((?:\s+[\w-]+(?:="[^"]*")?)*)\s*>|<[^/]/g)].map((m) => m[1] ?? 'BROKEN TAG')
test('generated tags cannot be broken by nested syntax', () => {
  for (const src of ["![[a](x)](/src='x'/onerror=location='javascript:alert(1)'//)",
    "![see https://a/src='x'/onerror=document.title='P'//](y)", '![a `b" onerror=x` c](y)', '[`x`](`"onclick=y`)', '![a](x_b_c.png) _d_', '\u00000\u0000 `a`']) {
    for (const a of attrs(md(src))) assert.match(a, /^(\s+(alt|src|href|target|rel|class|title)="[^"]*")*$/, src + ' -> ' + md(src))
  }
  assert.equal(md('![a](b.png)', '/x" onerror="y/').includes('onerror="'), false)
  assert.equal(md('![see https://a.org](y.png)'), '<p><img alt="see https://a.org" src="y.png"></p>')
})

test('lists keep their items at any indent and depth', () => {
  assert.equal(md('  - a\n  - b'), '<ul><li>a</li><li>b</li></ul>')
  assert.equal(md('- a\n  - b\n    - c\n- d'), '<ul><li>a<ul><li>b<ul><li>c</li></ul></li></ul></li><li>d</li></ul>')
  assert.equal(md('1. a\n      - deep\n2. b'), '<ol><li>a<ul><li>deep</li></ul></li><li>b</li></ol>')
  assert.equal(md('- a\n\t- b'), '<ul><li>a<ul><li>b</li></ul></li></ul>')
})
