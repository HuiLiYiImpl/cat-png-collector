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
export const cardStatFields = [
  { key: 'cuteness', label: '可爱' },
  { key: 'clinginess', label: '粘人' },
  { key: 'appetite', label: '干饭' },
  { key: 'chaos', label: '拆家' },
]

const PRESET_TITLES = {
  R: ['午睡巡察官', '纸箱建筑师', '窗台观鸟员', '阳光收藏家', '毛线指挥官', '干饭先锋', '沙发守护者', '快递质检员'],
  SR: ['星光漫游者', '月影占星官', '蓬松织梦师', '午夜大提琴', '幸运四叶爪', '秘境探险家', '极光追光喵'],
  SSR: ['星河大公爵', '黄金晨曦使', '云端守望者', '圣殿祈光喵', '极昼秘境主', '繁星咏叹调'],
  UR: ['万喵星海主宰', '穹顶极光圣王', '太初猫爪神谕', '星环创世帝喵', '莓果极光猫神'],
}
const PRESET_DESCS = {
  R: [
    '总能在家里找到最暖和的那一束阳光',
    '对一切刚拆封的纸箱拥有绝对优先占有权',
    '每天准时在饭点前五分钟发表严肃演讲',
    '看起来高冷，其实一挠下巴就立刻启动呼噜引擎',
  ],
  SR: [
    '每当夜幕降临，眼睛里便会亮起细碎星尘',
    '脚步轻盈如雾，总能带来意想不到的好心情',
    '用柔软的肉垫和呼噜声治愈所有疲惫瞬间',
  ],
  SSR: [
    '踏着星辉与暖光现身，周身流转着典藏级立体华彩',
    '在光影深处凝视着你，仿佛藏着一座秘密星系',
  ],
  UR: [
    '传说中穿越空间裂隙而来的星域猫王，自带万丈全息星环',
    '当它从卡面探出双耳的一刻，整片银河都在轻声回应',
  ],
}

export function cardPresetForRating(rating = 0) {
  const rarity = rating >= 5 ? 'UR' : rating === 4 ? 'SSR' : rating === 3 ? 'SR' : 'R'
  const pick = (list) => list[Math.floor(Math.random() * list.length)]
  const base = rarity === 'UR' ? 76 : rarity === 'SSR' ? 68 : rarity === 'SR' ? 58 : 48
  const roll = () => Math.min(100, Math.round(base + Math.random() * (100 - base)))
  return {
    card_title: pick(PRESET_TITLES[rarity]),
    card_desc: pick(PRESET_DESCS[rarity]),
    card_stats: {
      cuteness: String(roll()),
      clinginess: String(roll()),
      appetite: String(roll()),
      chaos: String(Math.round(30 + Math.random() * 70)),
    },
  }
}

export function parseStatInput(value) {
  if (value === '' || value === null || value === undefined) return null
  const num = Number(String(value).trim())
  if (!Number.isFinite(num)) return null
  return Math.max(0, Math.min(100, Math.round(num)))
}

export function bytes(value) {
  const amount = Number(value || 0)
  if (amount < 1024) return `${amount} B`
  if (amount < 1024 ** 2) return `${(amount / 1024).toFixed(1)} KB`
  if (amount < 1024 ** 3) return `${(amount / 1024 ** 2).toFixed(1)} MB`
  return `${(amount / 1024 ** 3).toFixed(2)} GB`
}
