import {el, makeTable, panel} from './dom.js'

const verdicts = {
  met: '满足期限', missed: '超过期限', incomplete: '未能完成', unscheduled: '未实算（仅下界）',
}
const claimKinds = {
  'all-met': '全范围按期',
  'not-all-met': '存在超期或未完成',
  'some-met': '部分按期',
  'all-missed': '全范围必超期',
  'partial': '预算截断',
  'no-range-guarantee': '不作全范围承诺',
  'observed-incomplete': '已见未完成',
}

function signatureText(signature) {
  return signature.map(item => `${item.group}=${item.tier}`).join('，')
}

function claimBox(claim) {
  const box = el('div', '', 'detail-box')
  box.dataset.claim = claim.kind
  box.append(el('strong', claimKinds[claim.kind] || claim.kind))
  box.append(el('p', claim.wording))
  const basis = claim.evidence
  const lines = [`依据：${basis.basis}`]
  if (basis.range_size !== undefined) lines.push(`取值范围 ${basis.range_size} 组`)
  if (basis.scheduled !== undefined) lines.push(`实算 ${basis.scheduled} 组`)
  if (basis.min_floor !== undefined) lines.push(`最小依赖下界 ${basis.min_floor}，期限 ${basis.deadline}`)
  if (basis.deadline !== undefined && basis.min_floor === undefined) lines.push(`期限 ${basis.deadline}`)
  if (basis.earliest_and_latest) lines.push('最早/最晚均来自逐一实算')
  box.append(el('p', lines.join(' · ')))
  if (basis.incomplete_signatures?.length) {
    box.append(el('p', `未完成取值：${basis.incomplete_signatures.map(signatureText).join('；')}`))
  }
  if (basis.unscheduled_signatures?.length) {
    box.append(el('p', `未覆盖取值：${basis.unscheduled_signatures.map(signatureText).join('；')}`))
  }
  return box
}

function groupCard(group) {
  const box = el('details', '', 'detail-box')
  box.open = true
  const summary = el('summary')
  summary.append(el('code', group.id), ` · 联动任务 ${group.steps.join('、')} · ${group.tiers.length} 个档位`)
  box.append(summary)
  box.append(makeTable(['档位', ...group.steps],
    group.tiers.map(tier => [el('code', tier.id),
      ...group.steps.map(step => tier.workloads.find(row => row.step === step)?.work ?? '—')]),
    '离散工量档'))
  return box
}

export function sweepView(result) {
  const {frame, header} = panel('离散工量档试算')
  header.append(el('span', `覆盖 ${result.scheduled}/${result.range_size} 组取值 · 期限 ${result.deadline}`, 'scope'))

  const metricWrap = el('div', 'sweep-metrics')
  const cards = [
    ['覆盖程度', result.coverage === 'full' ? '完全覆盖' : '部分覆盖'],
    ['实算取值', `${result.scheduled} / ${result.range_size}`],
    ['已见按期 / 超期 / 未完成', `${result.observed.met} / ${result.observed.missed} / ${result.observed.incomplete}`],
  ]
  if (result.extremes.earliest) {
    cards.push(['最早完工', String(result.extremes.earliest.finish)],
      ['最晚完工', String(result.extremes.latest.finish)])
  }
  if (result.coverage === 'partial') {
    cards.push(['最小依赖下界', result.floor.min === null ? '—' : String(result.floor.min)],
      ['下界是否全部超期', result.floor.all_overdue ? '是' : '否'])
  }
  for (const [name, value] of cards) {
    const node = el('div', '', 'metric')
    node.append(el('span', name), el('strong', value))
    metricWrap.append(node)
  }
  frame.append(metricWrap)

  frame.append(el('h4', '可核验结论'))
  result.claims.forEach(claim => frame.append(claimBox(claim)))

  frame.append(el('h4', '档位组与工量组合'))
  result.tier_groups.forEach(group => frame.append(groupCard(group)))

  frame.append(el('h4', '逐取值结果'))
  frame.append(makeTable(
    ['工量组合', '期限判定', '完工刻度', '完成任务', '依赖下界', '状态'],
    result.combinations.map(row => [
      el('code', signatureText(row.signature)),
      verdicts[row.deadline_status] || row.deadline_status,
      row.finish ?? '—', row.completed ?? '—', row.dependency_floor ?? '—',
      row.status === 'succeeded' ? '成功' : row.status === 'failed' ? '尝试耗尽'
        : row.status === 'blocked' ? '上游阻塞' : '预算内未实算',
    ]), '每个离散取值的实算或下界结果'))

  if (result.unscheduled.length) {
    frame.append(el('p', `未覆盖范围（${result.unscheduled.length} 组，只计算了忽略资源竞争、搬运、维护与失败的依赖下界）：${
      result.unscheduled.map(signatureText).join('；')}`, 'empty'))
  }
  frame.append(el('p', `场景标识 ${result.scenario_id.slice(0, 12)} · 报告口径 ${result.format}；每个取值都可在编辑器中替换为对应工量后用单次试算独立复算。`, 'empty'))
  return frame
}

export function emptySweep() {
  const {frame} = panel('离散工量档试算')
  frame.append(el('p', '在左侧编辑器中补充 tier_groups（离散工量档）与 budget（试算预算），或载入工量试算样例后执行。', 'empty'))
  frame.append(el('p', '一个档位可以同时给出多个任务的工量；各档位组取笛卡尔积形成取值范围。预算只限制逐一实算的组数，依赖下界对全部取值都可计算。', 'empty'))
  return frame
}
