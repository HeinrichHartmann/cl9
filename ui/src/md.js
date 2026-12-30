// Tiny Markdown renderer (headings, paragraphs, lists, code, quotes, tables, links,
// images, bold/italic/code). Raw HTML is escaped. Not CommonMark; good enough for wiki pages and slides.
// What it renders may be anything, so every expression takes linear time: a text never holds `[`, a target is bounded.
  const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
  // http(s), mailto, or no scheme at all (relative, #hash); anything else (javascript:, data:) is not linked.
  const safe = (u) => /^(https?|mailto):/i.test(u) || !/^[^/?#]*:/.test(u)
  // Every generated tag is stashed behind a \0n\0 placeholder, so no later rule can rewrite (or break out of) it.
  function inline(s, base) {
    const tags = []
    const stash = (html) => '\u0000' + (tags.push(html) - 1) + '\u0000'
    const plain = (t) => t.replace(/\u0000\d+\u0000/g, '')
    s = s.replace(/\u0000/g, '').replace(/`([^`]+)`/g, (_, c) => stash('<code>' + esc(c) + '</code>'))
    s = esc(s)
    s = s.replace(/!\[([^[\]]*)\]\(([^)\s\u0000]{1,2048})\)/g, (_, a, src) => !safe(src) ? a
      : stash(`<img alt="${plain(a)}" src="${/^([a-z]+:|\/)/i.test(src) ? src : esc(base || '') + src}">`))
    s = s.replace(/\[([^[\]]+)\]\(([^)\s\u0000]{1,2048})\)/g, (_, t, h) => h === '#missing' ? stash('<a class="missing" title="No such page">') + t + stash('</a>')
      : !safe(h) ? t : stash(`<a href="${h}"${/^https?:/i.test(h) ? ' target="_blank" rel="noopener"' : ''}>`) + t + stash('</a>'))
    s = s.replace(/(^|[\s(])(https?:\/\/[^\s<)\u0000]+)/g, (_, pre, u) => pre + stash(`<a href="${u}" target="_blank" rel="noopener">`) + u + stash('</a>'))
    s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>').replace(/(^|\W)[*_]([^*_]+)[*_](?=\W|$)/g, '$1<em>$2</em>')
    return s.replace(/\u0000(\d+)\u0000/g, (_, i) => tags[+i])
  }
// The folder a path is in, with its `/`; "" at the top.
export const folder = (path) => path.slice(0, path.lastIndexOf('/') + 1)

// `/<!--[\s\S]*?-->/g` without its quadratic time on many `<!--` that nothing closes.
function uncomment(s) {
    let out = '', at = 0
    for (;;) {
      const from = s.indexOf('<!--', at), to = from < 0 ? -1 : s.indexOf('-->', from + 4)
      if (to < 0) return out + s.slice(at)
      out += s.slice(at, from)
      at = to + 3
    }
  }

export function md(src, base) {
    const lines = uncomment(src.replace(/\r/g, '')).replace(/^\t+/gm, (t) => '    '.repeat(t.length)).split('\n')
    let out = '', i = 0
    while (i < lines.length) {
      const l = lines[i]
      if (/^```/.test(l)) {
        const buf = []; i++
        while (i < lines.length && !/^```/.test(lines[i])) buf.push(lines[i++])
        i++; out += '<pre><code>' + esc(buf.join('\n')) + '</code></pre>'; continue
      }
      let m
      if ((m = l.match(/^(#{1,6})\s+([\s\S]*)$/))) { out += `<h${m[1].length}>${inline(m[2], base)}</h${m[1].length}>`; i++; continue }
      if (/^\s*$/.test(l)) { i++; continue }
      if (/^(\*\*\*|---|___)\s*$/.test(l)) { out += '<hr>'; i++; continue }
      if (/^>/.test(l)) {
        const buf = []
        while (i < lines.length && /^>/.test(lines[i])) buf.push(lines[i++].replace(/^>\s?/, ''))
        out += '<blockquote>' + md(buf.join('\n'), base) + '</blockquote>'; continue
      }
      if (/^\|.*\|\s*$/.test(l) && i + 1 < lines.length && /^\|[\s:|-]+\|\s*$/.test(lines[i + 1])) {
        const row = (r) => r.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim())
        out += '<div class="tbl"><table><tr>' + row(l).map((c) => '<th>' + inline(c, base) + '</th>').join('') + '</tr>'
        i += 2
        while (i < lines.length && /^\|/.test(lines[i])) out += '<tr>' + row(lines[i++]).map((c) => '<td>' + inline(c, base) + '</td>').join('') + '</tr>'
        out += '</table></div>'; continue
      }
      if (/^\s*([-*+]|\d+[.)])\s+/.test(l)) {
        // The first item sets the indent; deeper lines belong to the item above and are rendered as their own block.
        const ordered = /^\s*\d/.test(l), depth = (x) => x.match(/^\s*/)[0].length, d0 = depth(l), bullet = /^\s*([-*+]|\d+[.)])\s+/
        let items = []
        while (i < lines.length && lines[i].trim() && (bullet.test(lines[i]) || depth(lines[i]) >= d0 + 2)) {
          if (depth(lines[i]) < d0 + 2) items.push([lines[i].replace(bullet, '')])
          else items[items.length - 1].push(lines[i])
          i++
        }
        items = items.map(([first, ...rest]) => {
          const cut = Math.min(...rest.map(depth))
          const box = first.match(/^\[([ xX])\]\s+([\s\S]*)$/)
          const head = box ? `<input type="checkbox" disabled${box[1] !== ' ' ? ' checked' : ''}> ${inline(box[2], base)}` : inline(first, base)
          return '<li>' + head + (rest.length ? md(rest.map((x) => x.slice(cut)).join('\n'), base) : '') + '</li>'
        })
        out += (ordered ? '<ol>' : '<ul>') + items.join('') + (ordered ? '</ol>' : '</ul>'); continue
      }
      const buf = []
      while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|```|>|\s*([-*+]|\d+[.)])\s+|\|)/.test(lines[i])) buf.push(lines[i++])
      if (!buf.length) buf.push(lines[i++])
      out += '<p>' + inline(buf.join(' '), base) + '</p>'
    }
    return out
  }
