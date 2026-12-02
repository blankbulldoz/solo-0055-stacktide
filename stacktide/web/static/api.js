export async function request(route, raw) {
  const options = raw === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: raw,
  }
  let response
  try {
    response = await fetch(`api/${route}`, options)
  } catch {
    throw new Error('无法连接排程服务，请确认本地服务正在运行。')
  }
  let data
  try {
    data = await response.json()
  } catch {
    throw new Error('排程服务返回了无法读取的响应。')
  }
  if (!response.ok) throw new Error(data.error || '请求未能完成。')
  return data
}

export function download(report) {
  const blob = new Blob([JSON.stringify(report, null, 2) + '\n'], {type: 'application/json'})
  const address = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = address
  link.download = `stacktide-${report.report_id.slice(0, 12)}.json`
  document.body.append(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(address), 1000)
}
