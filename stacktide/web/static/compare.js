import {el, makeTable, panel} from './dom.js'
import {deadlines, differences, outcomes} from './vocabulary.js'

export function comparison(report, reference, data, busy, pin, calculate) {
  const {frame, header} = panel('与基准运行对照')
  const actions = el('div', '', 'top-actions')
  const hold = el('button', '将当前运行设为基准')
  hold.addEventListener('click', pin)
  hold.disabled = busy || reference?.report_id === report.report_id
  const compare = el('button', '生成对照')
  compare.addEventListener('click', calculate)
  compare.disabled = busy || !reference || reference.report_id === report.report_id
  actions.append(hold, compare)
  header.append(actions)
  const description = reference ? `基准 ${reference.scenario.name} · ${reference.report_id.slice(0, 12)}` : '设定基准后，执行另一份场景试算或复算报告，再生成对照。'
  frame.append(el('p', description, 'empty'))
  if (data) {
    frame.append(el('p', `完工刻度 ${data.left.finish} → ${data.right.finish}（差 ${data.finish_delta}） · ${deadlines[data.left.deadline_status]} → ${deadlines[data.right.deadline_status]}`, 'empty'))
    frame.append(makeTable(['任务', '变化', '基准状态', '当前状态', '末次结束（基准 → 当前）'], data.steps.map(row =>
      [el('code', row.step), differences[row.kind], outcomes[row.before], outcomes[row.after],
        `${row.before_finish ?? '—'} → ${row.after_finish ?? '—'}`]), '同名任务的结果变化'))
  }
  return frame
}
