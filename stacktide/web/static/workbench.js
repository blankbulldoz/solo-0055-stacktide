import {download, request} from './api.js'
import {comparison} from './compare.js'
import {headline, poolsView, stepsView} from './evidence.js'
import {emptySweep, sweepView} from './sweep.js'
import {timeline} from './timeline.js'

const find = id => document.getElementById(id)
const editor = find('document')
const picker = find('example')
const file = find('report-file')
const panel = find('panel')
const tabs = [...document.querySelectorAll('[data-view]')]
const freeze = [editor, picker, find('reset'), find('run'), find('run-sweep'), find('load-report')]
let report, reference, delta, focused, sweepResult
let view = 'timeline'
let busy = false

function notify(message, failed = false) {
  const notice = find('notice')
  notice.textContent = message
  notice.dataset.error = failed
}

function setView(name) {
  view = name
  for (const tab of tabs) tab.setAttribute('aria-pressed', tab.dataset.view === name)
  render()
}

function inspect(step) {
  focused = step
  setView('steps')
  panel.querySelector('[data-selected] summary')?.focus()
}

function render() {
  if (!report) return
  headline(report, find('scenario-title'), find('metrics'), find('verdict'), find('footnote'))
  find('download').disabled = false
  const screens = {
    timeline: () => timeline(report, inspect),
    steps: () => stepsView(report, focused),
    pools: () => poolsView(report),
    sweep: () => (sweepResult ? sweepView(sweepResult) : emptySweep()),
    compare: () => comparison(report, reference, delta, busy, () => {
      reference = report
      delta = undefined
      render()
      notify('已固定对照基准。')
    }, runComparison),
  }
  panel.replaceChildren(screens[view]())
}

async function operation(action) {
  if (busy) return
  busy = true
  freeze.forEach(node => { node.disabled = true })
  if (view === 'compare') render()
  try {
    await action()
  } catch (error) {
    notify(error.message, true)
    if (!report) panel.textContent = '尚无可显示的排程结果。可以编辑输入并执行试算。'
  } finally {
    busy = false
    freeze.forEach(node => { node.disabled = false })
    render()
  }
}

function install(result) {
  report = result
  focused = undefined
  delta = undefined
}

async function loadSample() {
  const example = await request(`examples/${picker.value}`)
  editor.value = JSON.stringify(example, null, 2)
}

async function runSweep() {
  sweepResult = await request('sweep', editor.value)
  notify(`工量档试算完成：实算 ${sweepResult.scheduled}/${sweepResult.range_size} 组取值。`)
}

function runComparison() {
  operation(async () => {
    delta = await request('compare', JSON.stringify({left: reference, right: report}))
    notify('运行对照已生成。')
  })
}

find('run').addEventListener('click', () => operation(async () => {
  notify('正在试算…')
  install(await request('schedule', editor.value))
  notify('排程结果已更新。')
}))
find('run-sweep').addEventListener('click', () => operation(async () => {
  notify('正在按工量档逐组试算…')
  await runSweep()
  setView('sweep')
}))
find('reset').addEventListener('click', () => operation(async () => { await loadSample(); notify('已恢复样例输入。') }))
picker.addEventListener('change', () => operation(async () => { await loadSample(); notify('样例输入已载入。') }))
find('load-report').addEventListener('click', () => file.click())
find('download').addEventListener('click', () => download(report))
file.addEventListener('change', () => {
  const selected = file.files[0]
  file.value = ''
  if (!selected) return
  operation(async () => {
    if (selected.size > 16 * 1024 * 1024) throw new Error('报告超过 16 MiB。')
    const result = await request('replay', await selected.text())
    editor.value = JSON.stringify(result.scenario, null, 2)
    install(result)
    notify('报告已按原输入完整复算。')
  })
})
tabs.forEach(tab => tab.addEventListener('click', () => setView(tab.dataset.view)))
operation(async () => {
  for (const record of await request('examples')) picker.add(new Option(record.name, record.id))
  await loadSample()
  install(await request('schedule', editor.value))
  notify('已执行内置样例。')
})
