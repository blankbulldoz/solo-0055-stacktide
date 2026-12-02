import {el, makeTable, panel} from './dom.js'
import {request} from './api.js'
import {outcomes} from './vocabulary.js'

function selectionsText(selections) {
  return Object.entries(selections)
    .map(([group, sources]) => `${group}: ${sources.join(' / ')}`).join('　')
}

function groupTargets(report) {
  return report.scenario.steps
    .filter(step => Array.isArray(step.groups) && step.groups.length)
    .map(step => step.id)
}

function planRows(plans, onReplay) {
  return plans.map((row, index) => {
    const cells = [el('code', selectionsText(row.selections)), row.start, row.end,
      row.ingress.ticks, row.ingress.bytes, row.ingress.count]
    if (index === 0 && row.report) {
      const button = el('button', '复算完整报告')
      button.addEventListener('click', () => onReplay(row.report))
      cells.push(button)
    } else {
      cells.push('—')
    }
    return cells
  })
}

function evidenceBox(row) {
  const box = el('div', '', 'detail-box')
  const evidence = row.evidence
  box.append(el('p', `终态：${outcomes[evidence.status] ?? evidence.status}，首试开工 ${evidence.first_start ?? '—'}，末次结束 ${evidence.last_end ?? '—'}`))
  if (evidence.waits.length) {
    box.append(makeTable(['等待原因', '起', '止', '刻度'],
      evidence.waits.map(item => [item.reason, item.from, item.to, item.ticks]), '等待依据'))
  }
  return box
}

export function probeView(report, onReplay, busy) {
  const {frame, header} = panel('候选来源有界试算')
  const targets = groupTargets(report)
  if (!targets.length) {
    frame.append(el('p', '当前场景没有任何任务声明来源分组。可在任务 JSON 中加入 groups 字段。', 'empty'))
    return frame
  }
  const form = el('div', '', 'probe-form')
  const target = el('select')
  targets.forEach(id => target.add(new Option(id, id)))
  const mode = el('select')
  mode.add(new Option('最早开工（earliest）', 'earliest'))
  mode.add(new Option('最迟开工下入口最省（latest）', 'latest'))
  const by = el('input')
  by.type = 'number'
  by.min = '1'
  by.placeholder = '最迟开工时刻 by'
  by.hidden = true
  mode.addEventListener('change', () => { by.hidden = mode.value !== 'latest' })
  const cap = el('input')
  cap.type = 'number'
  cap.min = '1'
  cap.max = '256'
  cap.value = '64'
  const run = el('button', '开始试算')
  form.append(el('label', '目标任务'), target, el('label', '问题'), mode, by,
              el('label', '试算上限'), cap, run)
  header.append(form)

  const output = el('div')
  frame.append(output)
  run.addEventListener('click', async () => {
    if (busy()) return
    const capValue = Number(cap.value)
    if (!Number.isInteger(capValue) || capValue < 1 || capValue > 256) {
      output.replaceChildren(el('p', '试算上限需要是 1 到 256 之间的整数。', 'empty'))
      return
    }
    const payload = {scenario: report.scenario, target: target.value, mode: mode.value, cap: capValue}
    if (mode.value === 'latest') {
      const byValue = Number(by.value)
      if (!Number.isInteger(byValue) || byValue < 1) {
        output.replaceChildren(el('p', '最迟开工时刻 by 需要是正整数。', 'empty'))
        return
      }
      payload.by = byValue
    }
    run.disabled = true
    output.replaceChildren(el('p', '正在枚举候选组合并重放排程…', 'empty'))
    try {
      const result = await request('probe', JSON.stringify(payload))
      output.replaceChildren(...renderResult(result, onReplay))
    } catch (error) {
      output.replaceChildren(el('p', error.message, 'empty'))
    } finally {
      run.disabled = false
    }
  })
  return frame
}

function shortageBlock(result) {
  const rows = result.shortage.map(item => [el('code', item.group), item.need, item.viable,
    item.dead.length ? item.dead.join('、') : '—', item.sources])
  return [el('h4', '终态成功来源不足'),
    el('p', '以下分组即使所有在途来源成功也凑不够需要的不同来源，任务无法开工：'),
    makeTable(['分组', '需要来源数', '当前成功数', '已失败来源', '候选总数'], rows, '缺口分组')]
}

function renderResult(result, onReplay) {
  const nodes = []
  nodes.push(el('p', `共 ${result.combinations} 个候选组合，本次试算 ${result.trials} 个，`
    + `${result.exhausted ? '已完整比较全部组合。' : `达到上限，另有 ${result.undecided.length} 个未判定。`}`, 'empty'))
  if (result.shortage.length) nodes.push(...shortageBlock(result))

  if (result.plans.length) {
    nodes.push(el('h4', `已找到并可复算的方案（${result.plans.length}）`))
    nodes.push(makeTable(['择源（分组: 来源）', '首试开工', '完成', '入口占用刻度', '搬运量', '搬运次数', '复算'],
      planRows(result.plans, onReplay), '可行方案'))
  }
  if (result.infeasible.length) {
    nodes.push(el('h4', `已有证据确认不可行（${result.infeasible.length}）`))
    for (const row of result.infeasible) {
      const box = el('details', '', 'detail-box')
      const title = row.reason === 'late'
        ? `赶不上时刻：开工 ${row.start}（入口 ${row.ingress.ticks} 刻度）`
        : '来源终态失败，方案无法成立'
      box.append(el('summary', `${selectionsText(row.selections)} · ${title}`))
      box.append(evidenceBox(row))
      nodes.push(box)
    }
  }
  if (result.undecided.length) {
    nodes.push(el('h4', `查到上限仍未判定（${result.undecided.length}）`))
    nodes.push(makeTable(['未判定组合的择源'],
      result.undecided.map(row => [el('code', selectionsText(row.selections))]), '未判定组合'))
  }
  return nodes
}
