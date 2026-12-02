import {el, makeTable, panel} from './dom.js'
import {outcomes} from './vocabulary.js'

function scaleOf(report) {
  const horizon = Math.max(report.summary.finish, report.summary.deadline, report.cutoff ?? 0,
    ...report.lanes.flatMap(lane => lane.blackouts.map(span => span[1])))
  const raw = Math.max(1, Math.ceil(horizon / 8))
  const base = 10 ** Math.floor(Math.log10(raw))
  const interval = Math.ceil(raw / base) * base
  return {interval, end: interval * 8}
}

function bar(from, to, scale, level, tone, title, action) {
  const tag = el(action ? 'button' : 'span', action ? title : '', 'interval')
  tag.dataset.tone = tone
  tag.title = `${title} [${from}, ${to})`
  tag.style.setProperty('--left', `${100 * from / scale}%`)
  tag.style.setProperty('--width', `${100 * (to - from) / scale}%`)
  tag.style.setProperty('--offset', `${3 + 23 * level}px`)
  if (action) {
    tag.setAttribute('aria-label', tag.title)
    tag.addEventListener('click', action)
  }
  return tag
}

function laneTrack(lane, scale, deadline, inspect, cutoff) {
  const track = el('div', '', 'track')
  const height = []
  for (const [start, end] of lane.blackouts) track.append(bar(start, end, scale, 0, 'blackout', '维护窗口'))
  for (const entry of lane.compute) {
    let level = height.findIndex(next => next <= entry.start)
    if (level < 0) level = height.length
    height[level] = entry.end
    const tag = bar(entry.start, entry.end, scale, level, entry.outcome,
      `${entry.step} · ${entry.attempt}`, () => inspect(entry.step))
    if (entry.kept) tag.dataset.kept = 'true'
    track.append(tag)
  }
  const rows = Math.max(1, height.length)
  for (const move of lane.ingress) {
    const tag = bar(move.start, move.end, scale, rows, 'transfer', `${move.source} → ${move.step}`, () => inspect(move.step))
    if (move.kept) tag.dataset.kept = 'true'
    track.append(tag)
  }
  track.style.minHeight = `${23 * (rows + (lane.ingress.length ? 1 : 0)) + 6}px`
  const line = el('span', '', 'deadline-line')
  line.style.setProperty('--left', `${100 * deadline / scale}%`)
  track.append(line)
  if (cutoff !== undefined) {
    const mark = el('span', '', 'cutoff-line')
    mark.style.setProperty('--left', `${100 * cutoff / scale}%`)
    track.append(mark)
  }
  return track
}

export function timeline(report, inspect) {
  const {frame, header} = panel('工作池执行区间')
  const legend = el('div', '', 'legend')
  for (const [tone, label] of [['succeeded', '计算'], ['retry', '失败尝试'], ['transfer', '入口搬运'], ['blackout', '维护窗']]) {
    const entry = el('span')
    const swatch = el('i', '', 'swatch')
    swatch.dataset.tone = tone
    entry.append(swatch, label)
    legend.append(entry)
  }
  legend.append(el('span', `虚线：期限 ${report.summary.deadline}`))
  if (report.cutoff !== undefined) legend.append(el('span', `实线：截点 ${report.cutoff}（左侧按原计划保留）`))
  header.append(legend)
  const {interval, end} = scaleOf(report)
  const scroll = el('div', '', 'timeline-scroll')
  const chart = el('div', '', 'chart')
  const axis = el('div', '', 'axis')
  for (let i = 0; i <= 8; i++) axis.append(el('span', String(i * interval)))
  chart.append(el('div', '工作池 / 刻度', 'axis-label'), axis)
  for (const lane of report.lanes) {
    const label = el('div', '', 'lane-label')
    label.append(el('b', lane.pool, 'num'), el('small', `${lane.cpu} 槽 / ${lane.memory} 内存`))
    chart.append(label, laneTrack(lane, end, report.summary.deadline, inspect, report.cutoff))
  }
  scroll.append(chart)
  frame.append(scroll)
  const log = el('details', '', 'detail-box')
  log.append(el('summary', `事件顺序 · ${report.events.length} 条`),
    makeTable(['刻度', '事件', '任务', '尝试'], report.events.map(event =>
      [event.at, outcomes[event.event], el('code', event.step), event.attempt]), '事件顺序'))
  frame.append(log)
  return frame
}
