export function el(tag, text = '', className = '') {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text !== '') node.textContent = text
  return node
}

export function panel(title) {
  const frame = el('div', '', 'panel-pad')
  const header = el('div', '', 'panel-title')
  header.append(el('h3', title))
  frame.append(header)
  return {frame, header}
}

export function makeTable(headers, rows, label = '') {
  const scroll = el('div', '', 'table-scroll')
  const table = el('table')
  if (label) table.setAttribute('aria-label', label)
  const head = table.createTHead().insertRow()
  for (const heading of headers) {
    const th = el('th', heading)
    th.scope = 'col'
    head.append(th)
  }
  const body = table.createTBody()
  for (const values of rows) {
    const row = body.insertRow()
    values.forEach(value => {
      const cell = row.insertCell()
      if (value instanceof Node) cell.append(value)
      else cell.textContent = value ?? '—'
    })
  }
  scroll.append(table)
  return scroll
}
