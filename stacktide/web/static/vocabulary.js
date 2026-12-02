export const outcomes = {
  succeeded: '已完成', retry: '等待重试', failed: '尝试耗尽', blocked: '上游阻塞',
  ineligible: '无可用池', start: '开始',
}
export const deadlines = {met: '满足期限', missed: '超过期限', incomplete: '未能完成'}
export const waits = {
  upstream: '等待上游完成', transport: '等待输入落地', maintenance: '维护窗',
  cpu: '计算槽不足', memory: '内存不足', 'cpu-memory': '计算槽与内存均不足',
}
export const differences = {unchanged: '一致', changed: '已变化', removed: '已移除', added: '新增'}
export const matchStatus = {
  confirmed: '已确认', inferred: '推断对应', pending: '待确认', added: '新增', removed: '移除',
}
export const edgeKinds = {
  kept: '保留', resized: '输入量变化', rewired: '改接', added: '新增边', removed: '移除边',
}
