import {el, makeTable, panel} from './dom.js'
import {deadlines, differences, edgeKinds, matchStatus, outcomes} from './vocabulary.js'

function modeButton(value, text, active, onSelect) {
  const button = el('button', text, 'mode-button')
  button.type = 'button'
  button.setAttribute('aria-pressed', String(active))
  if (active) button.classList.add('active')
  button.addEventListener('click', onSelect)
  return button
}

function scoreText(score) {
  return `${Math.round(score * 100)}%`
}

function valueText(value) {
  if (Array.isArray(value)) return value.length ? value.join('、') : '（不限）'
  return value ?? '—'
}

function changeCounts(row) {
  const spec = row.changes.spec.length
  const depEdges = row.changes.dependencies.incoming.edges
    .concat(row.changes.dependencies.outgoing.edges)
    .filter(edge => edge.kind !== 'kept').length
  const schedule = row.changes.schedule
  const sched = schedule.status_before !== schedule.status_after
    || schedule.signature_changed || schedule.conditions.length > 0
    || schedule.finish_delta !== 0
  return {spec, dep: depEdges, sched}
}

function changeCountLabel(counts) {
  const parts = []
  parts.push(`规格 ${counts.spec}`)
  parts.push(`依赖 ${counts.dep}`)
  parts.push(`排程${counts.sched ? '有变化' : '一致'}`)
  return parts.join(' · ')
}

function specTable(changes) {
  if (!changes.length) return el('p', '计算规格一致（工作量、计算槽、内存、可用池均未变）。', 'change-ok')
  return makeTable(['规格项', '基准', '当前'],
    changes.map(change => [change.label, valueText(change.before), valueText(change.after)]),
    '规格变化')
}

function edgeTable(title, edges) {
  const group = el('div', '', 'change-group')
  group.append(el('h4', title))
  if (!edges.length) {
    group.append(el('p', '没有边。', 'change-ok'))
    return group
  }
  group.append(makeTable(['变化', '基准邻点', '当前邻点', '输入量（基准 → 当前）'],
    edges.map(edge => [
      el('span', edgeKinds[edge.kind] || edge.kind, `edge-kind edge-${edge.kind}`),
      el('code', edge.before_source ?? '—'),
      el('code', edge.after_source ?? '—'),
      `${edge.before_size ?? '—'} → ${edge.after_size ?? '—'}`,
    ]), title))
  return group
}

function scheduleView(schedule) {
  const group = el('div', '', 'change-group')
  group.append(el('h4', '排程与尝试'))
  const head = el('p', '', 'schedule-line')
  head.append(el('span', `${outcomes[schedule.status_before] || schedule.status_before || '—'} → ${outcomes[schedule.status_after] || schedule.status_after || '—'}`))
  head.append(el('span', `末次结束 ${schedule.finish_before ?? '—'} → ${schedule.finish_after ?? '—'}`))
  if (schedule.finish_delta !== null && schedule.finish_delta !== 0) {
    head.append(el('span', `差值 ${schedule.finish_delta > 0 ? '+' : ''}${schedule.finish_delta}`))
  }
  group.append(head)
  if (schedule.conditions.length) {
    group.append(makeTable(['排程条件', '基准', '当前'],
      schedule.conditions.map(item => [item.label, item.before, item.after]), '排程条件变化'))
  }
  const rows = schedule.attempts.map(attempt => [
    `第 ${attempt.index} 次`,
    attempt.before
      ? `${attempt.before.pool} [${attempt.before.start}, ${attempt.before.end}) ${outcomes[attempt.before.outcome] || attempt.before.outcome}`
      : '—',
    attempt.after
      ? `${attempt.after.pool} [${attempt.after.start}, ${attempt.after.end}) ${outcomes[attempt.after.outcome] || attempt.after.outcome}`
      : '—',
    el('span', attempt.changed ? '已变化' : '一致', attempt.changed ? 'diff-flag' : 'change-ok'),
  ])
  group.append(makeTable(['尝试序号', '基准尝试', '当前尝试', '签名'], rows, '尝试签名变化'))
  return group
}

function matchCard(row, ctrl) {
  const counts = changeCounts(row)
  const card = el('details', '', 'match-card')
  const summary = el('summary')
  const pair = el('span', '', 'pair-line')
  pair.append(el('code', row.left), el('span', '→', 'pair-arrow'), el('code', row.right))
  const badge = el('span', matchStatus[row.status] || row.status,
    `match-badge badge-${row.status}`)
  const score = el('span', `相似 ${scoreText(row.score)}`, 'score-tag')
  const meta = el('span', changeCountLabel(counts), 'change-counts')
  summary.append(pair, badge, score, meta)
  card.append(summary)

  const body = el('div', '', 'match-body')
  const actions = el('div', '', 'match-actions')
  if (row.status === 'confirmed') {
    const undo = el('button', '取消确认该对应', 'quiet small-button')
    undo.type = 'button'
    undo.addEventListener('click', () => ctrl.onUnconfirm(row.left))
    actions.append(undo)
  } else {
    const accept = el('button', '采纳为已确认', 'small-button')
    accept.type = 'button'
    accept.addEventListener('click', () => ctrl.onConfirm(row.left, row.right))
    actions.append(accept)
  }
  body.append(actions)

  const specGroup = el('div', '', 'change-group')
  specGroup.append(el('h4', '计算规格'))
  specGroup.append(specTable(row.changes.spec))
  body.append(specGroup)

  const depGroup = el('div', '', 'change-group')
  depGroup.append(el('h4', '依赖方向与输入量'))
  depGroup.append(edgeTable('入边（上游 → 本任务）', row.changes.dependencies.incoming.edges))
  depGroup.append(edgeTable('出边（本任务 → 下游）', row.changes.dependencies.outgoing.edges))
  body.append(depGroup)

  body.append(scheduleView(row.changes.schedule))
  if (row.reasons.length) {
    body.append(el('p', `判定依据：${row.reasons.join('；')}`, 'reasons'))
  }
  card.append(body)
  return card
}

function pendingCard(item, ctrl) {
  const card = el('div', '', 'pending-card')
  const head = el('div', '', 'pending-head')
  head.append(el('code', item.left), el('span', matchStatus.pending, 'match-badge badge-pending'),
    el('span', `最高相似 ${scoreText(item.best_score)}`, 'score-tag'))
  card.append(head)
  card.append(el('p', '仍有多个合理对应，系统不替你定论；选择一个候选即加入确认并重新传播：', 'candidate-hint'))
  const list = el('div', '', 'candidate-list')
  for (const candidate of item.candidates) {
    const button = el('button', '', 'candidate-btn')
    button.type = 'button'
    button.title = `${candidate.reasons.join('；')}（相似度 ${scoreText(candidate.score)}）`
    button.append(el('code', candidate.right))
    button.append(el('span', scoreText(candidate.score), 'candidate-score'))
    button.addEventListener('click', () => ctrl.onConfirm(item.left, candidate.right))
    list.append(button)
  }
  card.append(list)
  return card
}

function idView(report, reference, ctrl) {
  const frame = el('div', '')
  const description = reference
    ? `基准 ${reference.scenario.name} · ${reference.report_id.slice(0, 12)}`
    : '设定基准后，执行另一份场景试算或复算报告，再生成对照。'
  frame.append(el('p', description, 'empty'))
  if (ctrl.delta) {
    const data = ctrl.delta
    frame.append(el('p',
      `完工刻度 ${data.left.finish} → ${data.right.finish}（差 ${data.finish_delta}） · ${deadlines[data.left.deadline_status]} → ${deadlines[data.right.deadline_status]}`,
      'empty'))
    frame.append(makeTable(['任务', '变化', '基准状态', '当前状态', '末次结束（基准 → 当前）'],
      data.steps.map(row => [
        el('code', row.step), differences[row.kind], outcomes[row.before], outcomes[row.after],
        `${row.before_finish ?? '—'} → ${row.after_finish ?? '—'}`]),
      '同名任务的结果变化（按 ID 对照）'))
    frame.append(el('p', '这是原有按任务 ID 的对照：改名任务会分别显示为移除与新增。需要按计算图认亲，请切换到「按计算图」。', 'empty'))
  } else {
    frame.append(el('p', '点击右上角「生成对照」，按同名任务识别变化、新增与移除。', 'empty'))
  }
  return frame
}

function graphView(report, reference, ctrl) {
  const frame = el('div', '')
  if (!reference) {
    frame.append(el('p', '请先把一份运行固定为基准，再试算新方案并切换到本视图。', 'empty'))
    return frame
  }
  frame.append(el('p',
    `基准 ${reference.scenario.name} · ${reference.report_id.slice(0, 12)} → 当前 ${report.scenario.name} · ${report.report_id.slice(0, 12)}`,
    'empty'))
  frame.append(el('p',
    '先在下方候选中确认几对任务，系统再结合计算规格、依赖方向与输入量推断其余一对一关系；只要还有多个合理对应就保留候选。已确认对在规格、依赖或排程变化时仍保留对应。',
    'empty workflow-hint'))

  const data = ctrl.graph
  if (data && data.conflicts.length) {
    const box = el('div', '', 'conflict-box')
    box.setAttribute('role', 'alert')
    box.append(el('strong', `发现 ${data.conflicts.length} 处确认冲突`))
    for (const conflict of data.conflicts) box.append(el('p', `⚠ ${conflict.message}`))
    box.append(el('p', '冲突涉及的确认未生效；请在「我的确认」中移除冲突项后重新生成。', 'conflict-hint'))
    frame.append(box)
  }

  if (ctrl.confirmations.length) {
    const bar = el('div', '', 'confirm-bar')
    bar.append(el('span', `我的确认（${ctrl.confirmations.length}）：`, 'confirm-label'))
    for (const pair of ctrl.confirmations) {
      const chip = el('span', '', 'confirm-chip')
      chip.append(el('code', pair.left), el('span', '→', 'pair-arrow'), el('code', pair.right))
      const remove = el('button', '×', 'chip-remove')
      remove.type = 'button'
      remove.setAttribute('aria-label', `取消确认 ${pair.left} → ${pair.right}`)
      remove.addEventListener('click', () => ctrl.onUnconfirm(pair.left))
      chip.append(remove)
      bar.append(chip)
    }
    frame.append(bar)
  }

  if (ctrl.busy) frame.append(el('p', '正在按计算图重新对照…', 'empty'))

  if (!data) {
    if (reference.report_id === report.report_id) {
      frame.append(el('p', '当前运行与基准是同一份报告。请固定基准后试算改名/插步的新方案，再生成图对照。', 'empty'))
    } else {
      frame.append(el('p', '点击右上角「生成图对照」，先获得候选与高置信推断；也可以先在别处确认后再生成。', 'empty'))
    }
    return frame
  }

  frame.append(el('p',
    `完工刻度 ${data.left.finish ?? '—'} → ${data.right.finish ?? '—'}（差 ${data.finish_delta ?? '—'}） · 已确认 ${data.counts.confirmed} · 推断对应 ${data.counts.inferred} · 待确认 ${data.counts.pending} · 新增 ${data.counts.added} · 移除 ${data.counts.removed}`,
    'empty graph-summary'))

  if (data.matches.length) {
    const section = el('section', '', 'match-section')
    section.append(el('h4', `已建立对应（${data.matches.length}）`))
    for (const row of data.matches) section.append(matchCard(row, ctrl))
    frame.append(section)
  }

  if (data.pending.length) {
    const section = el('section', '', 'match-section')
    section.append(el('h4', `待你确认的候选（${data.pending.length} 个基准任务）`))
    for (const item of data.pending) section.append(pendingCard(item, ctrl))
    frame.append(section)
  }

  if (data.added.length || data.removed.length) {
    const columns = el('div', '', 'add-remove-grid')
    if (data.removed.length) {
      const box = el('div', '', 'add-remove-box')
      box.append(el('h4', `确实找不到对应 · 移除（${data.removed.length}）`))
      box.append(makeTable(['任务', '状态', '末次结束'],
        data.removed.map(row => [el('code', row.id), outcomes[row.status] || row.status || '—',
          row.finish ?? '—']), '移除任务'))
      columns.append(box)
    }
    if (data.added.length) {
      const box = el('div', '', 'add-remove-box')
      box.append(el('h4', `确实找不到对应 · 新增（${data.added.length}）`))
      box.append(makeTable(['任务', '状态', '末次结束'],
        data.added.map(row => [el('code', row.id), outcomes[row.status] || row.status || '—',
          row.finish ?? '—']), '新增任务'))
      columns.append(box)
    }
    frame.append(columns)
  }

  if (!data.matches.length && !data.pending.length && !data.added.length && !data.removed.length) {
    frame.append(el('p', '两份报告没有可对照的任务。', 'empty'))
  }
  return frame
}

export function comparison(report, reference, ctrl) {
  const {frame, header} = panel('与基准运行对照')
  const actions = el('div', '', 'top-actions compare-actions')
  const hold = el('button', '将当前运行设为基准')
  hold.addEventListener('click', ctrl.onPin)
  hold.disabled = ctrl.busy || reference?.report_id === report.report_id
  const switcher = el('div', '', 'mode-switch')
  switcher.setAttribute('role', 'group')
  switcher.setAttribute('aria-label', '对照模式')
  switcher.append(
    modeButton('id', '按任务 ID', ctrl.mode === 'id', () => ctrl.onMode('id')),
    modeButton('graph', '按计算图', ctrl.mode === 'graph', () => ctrl.onMode('graph')),
  )
  const primary = el('button', ctrl.mode === 'graph' ? '生成图对照' : '生成对照', 'run')
  primary.type = 'button'
  primary.addEventListener('click', ctrl.mode === 'graph' ? ctrl.onRunGraph : ctrl.onRunId)
  primary.disabled = ctrl.busy || !reference || reference.report_id === report.report_id
  actions.append(hold, switcher, primary)
  header.append(actions)
  frame.append(ctrl.mode === 'graph' ? graphView(report, reference, ctrl)
    : idView(report, reference, ctrl))
  return frame
}
