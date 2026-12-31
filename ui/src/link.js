// The event stream and whether it works. A phone that slept, or changed networks, can hold a connection that is dead
// without ever saying so, and an EventSource that was refused once never tries again: so the server pings, and a stream
// that is silent too long is replaced.
export const PING = 10000     // ms, as the server sends it (cl9.ui.HEARTBEAT)
export const SILENT = 25000   // two pings missed

export function createLink({ open, events, onUp, onStatus, now = Date.now }) {
  let es = null
  let heard = 0   // when this page last had an event
  let tried = 0   // when the current stream was opened
  let live = false
  const set = (up, at = now()) => { if (live !== up) { live = up; onStatus(up, at) } }

  function connect() {
    if (es) es.close()
    const s = (es = open())
    tried = now()
    const got = () => { heard = now(); set(true) }
    s.onopen = () => { if (s === es) { got(); onUp() } }
    s.onerror = () => { if (s === es) set(false) }
    for (const [name, fn] of Object.entries({ ping: () => {}, ...events })) {
      s.addEventListener(name, (e) => { if (s === es) { got(); fn(e) } })
    }
  }
  const restart = () => { set(false); connect() }
  const lost = () => { set(false, heard || now()); connect() }   // offline since the last word, not since it was noticed

  return {
    restart,
    // every few seconds
    check() { if (es && now() - Math.max(heard, tried) > SILENT) lost() },
    // the page is looked at again: true when the stream was replaced (its opening refetches)
    wake() {
      if (!es || (es.readyState === 1 && now() - heard <= PING * 1.5)) return false
      lost()
      return true
    },
    down() { set(false) },
  }
}
