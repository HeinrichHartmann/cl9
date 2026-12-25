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
