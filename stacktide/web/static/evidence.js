import {el, makeTable, panel} from './dom.js'
import {deadlines, modes, outcomes, waits} from './vocabulary.js'

export function headline(report, title, metrics, badge, footer) {
  const data = report.summary
  title.textContent = report.scenario.name
  badge.textContent = deadlines[data.deadline_status]
  badge.dataset.warning = data.deadline_status !== 'met'
  const rows = [['完成刻度', data.finish, `期限 ${data.deadline}`],
    ['依赖下界', data.dependency_floor ?? '—', '忽略资源竞争与搬运'],
    ['已完成任务', `${data.completed}/${data.steps}`, `共 ${data.attempts} 次尝试`],
    ['已搬运数据', data.moved, '跨池入口累计']]
  if (report.trial) {
    const trial = report.trial
    rows.push(['试算比较', `${trial.compared}／${trial.listed}`, modes[trial.reason]])
  }
  metrics.replaceChildren(...rows.map(([name, value, hint]) => {
    const node = el('div', '', 'metric')
    node.append(el('span', name), el('strong', value), el('small', hint))
    return node
  }))
  const chain = report.bound.path.join(' → ')
  const option = report.options ? ` · 选项 ${report.options.mode}${report.options.budget ? ` · 预算 ${report.options.budget}` : ''}` : ''
  footer.replaceChildren(el('span', `报告 ${report.report_id.slice(0, 12)}${option}${chain ? ` · 依赖下界路径 ${chain}` : ''}`))
}

function attemptDetails(attempt) {
  const box = el('div', '', 'detail-box')
  box.append(el('h3', `第 ${attempt.attempt} 次 · ${outcomes[attempt.outcome]} · ${attempt.pool} [${attempt.start}, ${attempt.end})`))
  const wait = attempt.wait.map(item => `${waits[item.reason]} ${item.from}–${item.to}`).join('，')
  box.append(el('p', wait || '释放后无等待。'))
  box.append(makeTable(['候选池', '数据落地', '最早开工', '完成'],
    attempt.candidates.map(item => [el('code', item.pool), item.data_ready, item.start, item.end]), '候选放置'))
  return box
}

export function stepsView(report, focus) {
  const {frame} = panel('任务状态与等待')
  for (const key of Object.keys(report.steps)) {
    const row = report.steps[key]
    const box = el('details', '', 'detail-box')
    if (key === focus) {
      box.open = true
      box.dataset.selected = 'true'
    }
    const summary = el('summary')
    summary.append(el('code', key), ` · ${outcomes[row.status]} · ${row.attempts.length} 次尝试`)
    box.append(summary)
    if (row.causes.length) box.append(el('p', `直接阻塞来源 ${row.causes.join('、')}`))
    if (row.status === 'ineligible') box.append(el('p', '声明的工作池无法同时提供本任务所需的计算槽和内存。'))
    row.attempts.forEach(attempt => box.append(attemptDetails(attempt)))
    frame.append(box)
  }
  return frame
}

function meter(value, total) {
  const wrap = el('span')
  const meter = el('span', '', 'load-meter')
  meter.setAttribute('aria-hidden', 'true')
  meter.style.setProperty('--value', `${100 * value / total}%`)
  meter.append(el('i'))
  wrap.append(meter, `${value}/${total}`)
  return wrap
}

export function poolsView(report) {
  const {frame} = panel('资源占用与入口搬运')
  for (const lane of report.lanes) {
    const box = el('details', '', 'detail-box')
    box.open = true
    const summary = el('summary')
    summary.append(el('code', lane.pool), ` · ${lane.load.length} 个占用区间 · ${lane.ingress.length} 次搬运`)
    box.append(summary)
    if (lane.load.length) box.append(makeTable(['区间', '计算槽', '内存'], lane.load.map(row =>
      [`[${row.from}, ${row.to})`, meter(row.cpu, lane.cpu), meter(row.memory, lane.memory)]), '资源区间'))
    if (lane.ingress.length) box.append(makeTable(['物料', '来源池', '目标任务', '可搬刻度', '入口区间', '搬运量'],
      lane.ingress.map(row => [el('code', row.source), row.origin, el('code', `${row.step} · ${row.attempt}`),
        row.ready, `[${row.start}, ${row.end})`, row.size]), '入口预留表'))
    if (lane.blackouts.length) box.append(el('p', `仅计算停用 ${lane.blackouts.map(span => `[${span[0]}, ${span[1]})`).join('、')}`))
    frame.append(box)
  }
  return frame
}

export function trialView(report) {
  const {frame} = panel('方案比较')
  if (!report.trial) {
    frame.append(el('p', '本次按最早开工规则计算，没有比较备选方案。勾选「期限优先试算」并设置预算后重新执行。', 'empty'))
    return frame
  }
  const trial = report.trial
  const chosen = trial.candidates.find(row => row.id === trial.selected)
  const closure = trial.budget_exhausted
    ? `预算 ${trial.budget} 已用完，本次列出 ${trial.listed} 个方案，已比较 ${trial.compared} 个，还有 ${trial.remaining} 个备选未比较。`
    : `预算 ${trial.budget} 未用完，本次列出的 ${trial.listed} 个方案已全部比较。`
  frame.append(el('p', `比较 ${trial.compared} 个方案，最终选择 ${chosen.id}（第 ${trial.selected_position + 1} 个）· ${modes[trial.reason]}`, 'empty'))
  frame.append(el('p', closure, 'empty'))
  frame.append(makeTable(['顺序', '方案', '完成刻度', '入口占用刻度', '全图成功', '期限'], trial.candidates.map(row => {
    const cell = el('span', row.id === trial.selected ? '✓ 已选' : '')
    const name = el('span')
    name.append(el('code', row.id), cell)
    return [row.position + 1, name, row.finish, row.ingress_ticks, row.completed ? '是' : '否',
      deadlines[row.deadline_status]]
  }), '试算方案比较'))
  return frame
}
