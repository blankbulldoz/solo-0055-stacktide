import {el, makeTable, panel} from './dom.js'
import {waits} from './vocabulary.js'

function attemptChoices(report, stepId) {
  return report.steps[stepId].attempts.map(row => ({
    value: row.attempt,
    label: `第 ${row.attempt} 次 · ${row.pool} [${row.start}, ${row.end})`,
    row,
  }))
}

function settle(report, draft) {
  /* Normalize the form draft against the current report and fill defaults. */
  const steps = Object.keys(report.steps)
  if (!steps.includes(draft.step)) draft.step = steps[0]
  let choices = attemptChoices(report, draft.step)
  if (!choices.some(choice => choice.value === draft.attempt)) {
    draft.attempt = choices[choices.length - 1].value
    draft.target_start = undefined
  }
  if (draft.target_start === undefined) {
    const row = choices.find(choice => choice.value === draft.attempt).row
    draft.target_start = Math.max(0, row.start - 1)
  }
  const taken = `${draft.step}#${draft.attempt}`
  const free = step => attemptChoices(report, step).filter(choice => `${step}#${choice.value}` !== taken)
  if (!steps.includes(draft.c_step) || !free(draft.c_step).length) {
    draft.c_step = steps.find(step => free(step).length > 0)
    draft.c_attempt = undefined
  }
  if (draft.c_step === undefined) return false
  choices = free(draft.c_step)
  if (!choices.some(choice => choice.value === draft.c_attempt)) {
    draft.c_attempt = choices[0].value
    draft.latest_end = undefined
  }
  if (draft.latest_end === undefined) {
    draft.latest_end = choices.find(choice => choice.value === draft.c_attempt).row.end
  }
  return true
}

function field(labelText, node) {
  const label = el('label', '', 'adjust-field')
  label.append(el('span', labelText), node)
  return label
}

function selectOf(options, value, onchange) {
  const node = el('select')
  for (const [optionValue, label, disabled] of options) {
    const option = new Option(label, String(optionValue))
    option.disabled = Boolean(disabled)
    node.append(option)
  }
  node.value = String(value)
  node.addEventListener('change', () => onchange(node.value))
  return node
}

function numberOf(value, oninput) {
  const node = el('input')
  node.type = 'number'
  node.min = '0'
  node.value = String(value)
  node.addEventListener('input', () => oninput(node.value))
  return node
}

function transferTable(transfers, label) {
  return makeTable(['物料', '来源池', '目标池', '可搬刻度', '入口区间', '搬运量'],
    transfers.map(move => [el('code', move.source), move.origin, move.destination,
      move.ready, `[${move.start}, ${move.end})`, move.size]), label)
}

function planView(plan, latestEnd) {
  const box = el('div')
  box.append(makeTable(['角色', '池', '开工', '收尾', '释放', '输入落地'], [
    ['目标尝试', el('code', plan.target.pool), plan.target.start, plan.target.end,
      plan.target.release, plan.target.landing],
    ['竞争尝试', el('code', plan.competitor.pool), plan.competitor.start, plan.competitor.end,
      plan.competitor.release, plan.competitor.landing],
  ], '调整后的一组可复核时间'))
  const constraints = plan.competitor.constraints.map(item => `${waits[item.reason]} ${item.from}–${item.to}`).join('，')
  if (constraints) box.append(el('p', `竞争尝试让位经过：${constraints}`))
  if (plan.transfer_order) {
    box.append(el('p', `两次尝试共用同一入口通道，搬运按${plan.transfer_order === 'target' ? '目标尝试' : '竞争尝试'}优先预留。`))
  }
  const moves = [...plan.target.transfers, ...plan.competitor.transfers]
  if (moves.length) box.append(transferTable(moves, '两次尝试调整后的搬运'))
  const deltas = plan.deltas
  box.append(makeTable(['指标', '原报告', '调整后'], [
    ['目标尝试收尾', deltas.target_end_before, deltas.target_end_after],
    ['竞争尝试收尾', deltas.competitor_end_before, deltas.competitor_end_after],
    ['整体收尾', deltas.finish_before, deltas.finish_after],
    [`竞争收尾余量（最晚 ${latestEnd}）`, '—', deltas.competitor_slack],
    ['期限余量', '—', deltas.deadline_slack],
  ], '相对原报告的收尾变化'))
  const transfers = plan.transfers
  box.append(el('p', `搬运变化：新增 ${transfers.added.length} 段（${transfers.added_size} 单位），`
    + `移除 ${transfers.removed.length} 段（${transfers.removed_size} 单位）；`
    + `两次尝试的入口占用 ${transfers.ticks_before} → ${transfers.ticks_after} 刻度（差 ${transfers.ticks_delta}）。`))
  if (transfers.added.length) box.append(transferTable(transfers.added, '新增搬运'))
  return box
}

function poolTrials(pools) {
  return makeTable(['合格池', '结果', '说明'], pools.map(trial => [
    el('code', trial.pool),
    trial.feasible ? `可行 · ${trial.end} 收尾` : '不可行',
    trial.feasible ? '' : (trial.blockers || []).join('；'),
  ]), '合格池逐一核对')
}

function optionCard(option, latestEnd) {
  const box = el('details', '', 'detail-box')
  box.open = true
  const summary = el('summary')
  const title = option.kind === 'stay'
    ? `原池改时刻 · ${option.pool}`
    : `转到另一个合格池${option.pool ? ` · ${option.pool}` : ''}`
  summary.append(el('b', title), ` · ${option.feasible ? '可行' : '不可行'}`)
  box.append(summary)
  if (option.feasible) {
    box.append(planView(option.plan, latestEnd))
  } else {
    if (option.candidate) {
      box.append(el('p', `竞争尝试本可改到池 ${option.candidate.pool} `
        + `[${option.candidate.start}, ${option.candidate.end})，但：`))
    }
    const list = el('ul', '', 'adjust-blockers')
    for (const blocker of option.blockers || []) list.append(el('li', blocker))
    box.append(list)
  }
  if (option.pools && option.pools.length) box.append(poolTrials(option.pools))
  return box
}

export function adjustment(report, draft, result, busy, hooks) {
  const {frame} = panel('调整核对 · 指定尝试能否提前开工')
  frame.append(el('p', '给出目标开工刻度，指定一条可挪动的竞争尝试及其最晚收尾时刻。'
    + '只重新安排这两次尝试和它们的搬运，其余尝试、搬运与维护窗视为已承诺。', 'empty'))
  if (!settle(report, draft)) {
    frame.append(el('p', '场景至少需要两次尝试才能核对调整。', 'empty'))
    return frame
  }
  const steps = Object.keys(report.steps)
  const taken = `${draft.step}#${draft.attempt}`
  const form = el('div', '', 'adjust-form')
  form.append(
    field('目标任务', selectOf(steps.map(step => [step, step]), draft.step, value => {
      draft.step = value
      draft.attempt = undefined
      hooks.changed()
    })),
    field('目标尝试', selectOf(attemptChoices(report, draft.step).map(choice => [choice.value, choice.label]),
      draft.attempt, value => {
        draft.attempt = Number(value)
        draft.target_start = undefined
        hooks.changed()
      })),
    field('目标开工刻度', numberOf(draft.target_start, value => { draft.target_start = Number(value) })),
    field('竞争任务', selectOf(steps.map(step => [step, step]), draft.c_step, value => {
      draft.c_step = value
      draft.c_attempt = undefined
      hooks.changed()
    })),
    field('竞争尝试', selectOf(attemptChoices(report, draft.c_step).map(choice =>
      [choice.value, choice.label, `${draft.c_step}#${choice.value}` === taken]), draft.c_attempt, value => {
      draft.c_attempt = Number(value)
      draft.latest_end = undefined
      hooks.changed()
    })),
    field('竞争最晚收尾', numberOf(draft.latest_end, value => { draft.latest_end = Number(value) })),
  )
  const submit = el('button', '核对调整', 'run adjust-submit')
  submit.disabled = busy
  submit.addEventListener('click', hooks.submit)
  form.append(field('提交问法', submit))
  frame.append(form)
  if (result) {
    const query = result.query
    const echo = el('p', `问法：${query.step} 第 ${query.attempt} 次提前到 ${query.target_start} 开工；`
      + `${query.competitor.step} 第 ${query.competitor.attempt} 次可挪动，最晚 ${query.competitor.latest_end} 收尾。`, 'empty')
    frame.append(echo)
    const verdict = el('div', '', 'detail-box')
    const heading = el('summary', '', 'adjust-verdict')
    heading.append(el('b', '两种处理的对照'))
    verdict.append(heading)
    for (const line of result.verdict.summary) verdict.append(el('p', line))
    frame.append(verdict)
    for (const option of result.options) frame.append(optionCard(option, query.competitor.latest_end))
  }
  return frame
}
