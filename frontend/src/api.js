export const appUrl = (path) => `${import.meta.env.BASE_URL}${path.replace(/^\/+/, '')}`

export async function request(url, options = {}) {
  const { body, ...rest } = options
  const jsonBody = body !== undefined && !(body instanceof FormData)
  const response = await fetch(appUrl(url), {
    ...rest,
    headers: jsonBody ? { 'Content-Type': 'application/json' } : undefined,
    body: jsonBody ? JSON.stringify(body) : body,
  })
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({}))
    const message = Array.isArray(detail) ? detail.map((issue) => issue.msg).join('；') : detail
    throw new Error(message || `请求失败（HTTP ${response.status}）`)
  }
  if (response.headers.get('content-type')?.includes('application/json')) return response.json()
  return response
}

export const media = (path) => path ? appUrl(`/media/${path.split(/[\\/]/).map(encodeURIComponent).join('/')}`) : ''
export const title = (asset) => asset.name || asset.title || asset.id
export const splitTags = (value) => [...new Set(value.split(/[\n,，;；]+/).map((item) => item.trim()).filter(Boolean))]
export const number = (value = 0) => Number(value).toLocaleString('zh-CN')
export const percent = (value) => value == null ? '—' : `${(Number(value) * 100).toFixed(1)}%`
export const date = (value) => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '—'
export const statusLabels = { pending: '待审核', selected: '已选中', rejected: '已淘汰' }
export const knownSources = { wikimedia: 'Wikimedia Commons', pngimg: 'PNGimg', purepng: 'PurePNG', freepngimg: 'FreePNGimg', local: '本地导入' }
export const sourceLabel = (id) => knownSources[id] || id || '本地导入'
export const backgrounds = [
  { id: 'checker', label: '透明棋盘格', color: '#c9cacc' },
  { id: 'white', label: '纯白', color: '#ffffff' },
  { id: 'black', label: '纯黑', color: '#050506' },
  { id: 'night', label: '深蓝星空', color: '#101a30' },
  { id: 'ivory', label: '米白', color: '#f2e9d7' },
  { id: 'custom', label: '自定义背景颜色', color: '#768573' },
]
export const suitabilityTags = ['适合普通卡', '适合高稀有度卡', '适合破框效果', '适合动态视差', '毛发精细', '姿态优秀', '表情有趣']

export function bytes(value) {
  const amount = Number(value || 0)
  if (amount < 1024) return `${amount} B`
  if (amount < 1024 ** 2) return `${(amount / 1024).toFixed(1)} KB`
  if (amount < 1024 ** 3) return `${(amount / 1024 ** 2).toFixed(1)} MB`
  return `${(amount / 1024 ** 3).toFixed(2)} GB`
}
