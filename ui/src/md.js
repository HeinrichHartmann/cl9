// Tiny Markdown renderer (headings, paragraphs, lists, code, quotes, tables, links,
// images, bold/italic/code). Raw HTML is escaped. Not CommonMark; good enough for wiki pages and slides.
  const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
  // http(s), mailto, or no scheme at all (relative, #hash); anything else (javascript:, data:) is not linked.
  const safe = (u) => /^(https?|mailto):/i.test(u) || !/^[^/?#]*:/.test(u)
  function inline(s, base) {
    const codes = []
    s = s.replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return '\u0000' + (codes.length - 1) + '\u0000' })
    s = esc(s)
    s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (_, a, src) => !safe(src) ? a : `<img alt="${a}" src="${/^([a-z]+:|\/)/i.test(src) ? src : (base || '') + src}">`)
    s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, t, h) => h === '#missing'
      ? `<a class="missing" title="No such page">${t}</a>`
      : !safe(h) ? t : `<a href="${h}"${/^https?:/.test(h) ? ' target="_blank" rel="noopener"' : ''}>${t}</a>`)
    s = s.replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>')
    s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>').replace(/(^|\W)[*_]([^*_]+)[*_](?=\W|$)/g, '$1<em>$2</em>')
    return s.replace(/\u0000(\d+)\u0000/g, (_, i) => '<code>' + esc(codes[+i]) + '</code>')
  }
export function md(src, base) {
    const lines = src.replace(/\r/g, '').replace(/<!--[\s\S]*?-->/g, '').split('\n')
    let out = '', i = 0
    while (i < lines.length) {
      const l = lines[i]
      if (/^```/.test(l)) {
        const buf = []; i++
        while (i < lines.length && !/^```/.test(lines[i])) buf.push(lines[i++])
        i++; out += '<pre><code>' + esc(buf.join('\n')) + '</code></pre>'; continue
      }
      let m
      if ((m = l.match(/^(#{1,6})\s+(.*)$/))) { out += `<h${m[1].length}>${inline(m[2], base)}</h${m[1].length}>`; i++; continue }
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
        const ordered = /^\s*\d/.test(l)
        let items = []
        while (i < lines.length && (/^\s*([-*+]|\d+[.)])\s+/.test(lines[i]) || (/^\s{2,}\S/.test(lines[i]) && items.length))) {
          if (/^\s*([-*+]|\d+[.)])\s+/.test(lines[i]) && !/^\s{2,}/.test(lines[i])) items.push(lines[i].replace(/^\s*([-*+]|\d+[.)])\s+/, ''))
          else items[items.length - 1] += '\n' + lines[i].replace(/^\s{2,4}/, '')
          i++
        }
        items = items.map((t) => {
          const [first, ...rest] = t.split('\n')
          const box = first.match(/^\[([ xX])\]\s+(.*)$/)
          const head = box ? `<input type="checkbox" disabled${box[1] !== ' ' ? ' checked' : ''}> ${inline(box[2], base)}` : inline(first, base)
          return '<li>' + head + (rest.length ? md(rest.join('\n'), base) : '') + '</li>'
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
