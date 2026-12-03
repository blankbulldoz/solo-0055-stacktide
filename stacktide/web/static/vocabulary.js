export const outcomes = {
  succeeded: '已完成', retry: '等待重试', failed: '尝试耗尽', blocked: '上游阻塞',
  ineligible: '无可用池', start: '开始',
}
export const deadlines = {met: '满足期限', missed: '超过期限', incomplete: '未能完成'}
export const modes = {
  'on-time': '全图按期，按入口占用再比完工',
  'earliest-finish': '无全图按期方案，取完工最早',
  'original-only': '无全图成功方案，保留原计划',
}
export const waits = {
  upstream: '等待上游完成', transport: '等待输入落地', maintenance: '维护窗',
  cpu: '计算槽不足', memory: '内存不足', 'cpu-memory': '计算槽与内存均不足',
}
export const differences = {unchanged: '一致', changed: '已变化', removed: '已移除', added: '新增'}
