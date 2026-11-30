# Cat PNG Collector · 猫咪透明素材采集工坊

独立的猫咪素材管理器。支持透明抠图与保留背景的满版图片，原图和衍生图保存在本地。审核、标签和来源授权记录写入 SQLite。照片真实性、裁切完整度、毛发质量和卡牌适用性由人工判断。

## Windows 11

需要 Python 3.11 或以上版本及 Node.js 22.12 或以上版本。在项目根目录运行：

```powershell
& 'F:\powershell7\7\pwsh.exe' -File .\start.ps1
```

打开 [本地工坊](http://127.0.0.1:18765)。首次运行会安装后端依赖并构建前端。已有前端构建时可以使用 `-SkipBuild`，也可以通过 `-Port 18766` 更换端口。停止服务按 Ctrl+C。

## Linux Docker

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f collector
```

默认监听服务器的 `127.0.0.1:8765`，适合通过 HTTPS 反向代理访问。对外部署时，请在代理侧设置访问控制，服务可修改审核和采集数据。用子路径部署时，设置 `CAT_WEB_BASE=/cats/` 重新构建，代理转发前剥离 `/cats` 前缀，并允许 SSE 流式传输。例如：

```caddyfile
redir /cats /cats/ 308
handle_path /cats/* {
    reverse_proxy 127.0.0.1:8765
}
```

可在 Compose 的 `.env` 设置以下参数。Windows 直接运行时可用进程环境变量控制采集和存储参数。

| 参数 | 默认值 |
| --- | --- |
| `CAT_BIND`、`CAT_PORT` | Docker 宿主机绑定 `127.0.0.1:8765` |
| `CAT_DOWNLOAD_WORKERS` | 全局最多 3 个下载，各适配器默认最多 1 个 |
| `CAT_MAX_BYTES` | 单图最多 20 MiB |
| `CAT_MAX_PIXELS` | 解码最多 2400 万像素 |
| `CAT_MEMORY_LIMIT` | 容器内存上限 1 GiB |
| `CAT_USER_AGENT` | 采集器标识。长时间运行可补上维护者联系方式 |
| `CAT_DATA_DIR`、`CAT_STORAGE_DIR` | Python 运行时的数据库和素材目录，默认 `data/`、`storage/` |

Docker 将数据库和素材放在 `cat_database`、`cat_storage` 命名卷。备份时保留两个卷。Windows 对应 `data/` 和 `storage/`。暂停的任务可继续，临时中断可从已记录的任务候选和下载进度恢复。源站支持 HTTP Range 且有可验证的文件标识时，从原字节位置重试，否则重新下载该文件。

## 素材来源

| 来源 | 发现方式及授权记录 |
| --- | --- |
| [Wikimedia Commons](https://commons.wikimedia.org/wiki/Category:Cats_on_transparent_background) | 优先使用 [官方 REST API](https://www.mediawiki.org/wiki/API:REST_API/Reference)，不可用时尝试允许抓取的公开分类页。保存单图的原创者和许可。 |
| [PNGimg](https://pngimg.com/images/animals/cat) | 从分类页结构化数据读取原图地址和分辨率，保留站点署名与 [CC BY-NC 4.0](https://pngimg.com/license)。 |
| [PurePNG](https://purepng.com/tags/cat) | 从公开标签和合集取单图页里的原图链接，记录上传者及单图页的许可声明。 [PurePNG 条款](https://purepng.com/page/terms-of-service) |
| [FreePNGimg](https://freepngimg.com/animals/cats) | 默认禁用。[站点条款](https://freepngimg.com/tos)限制自动访问，选入任务也会跳过并记录原因。 |

采集器遵循来源的 robots.txt、速率限制和 Retry-After。默认任务最多尝试 300 张候选，实际数量取决于来源、关键词、已有下载及站点可用性。保留透明边缘、下载原图和预览衍生图。数字分级基于长边长度，疑似棋盘格和感知哈希分组供人工核对。精确重复文件共享同一个素材 ID，同时记录各来源。

## 审核与导出

上传支持 JPG、JPEG、WebP 和 PNG。带背景的图片请选择「保留原背景（满版）」，再选择星级和「直接通过」即可入抽卡池。默认「透明抠图」沿用 Alpha 校验和裁切。旧的 API 调用若未指定画面类型，JPEG 仍会保留原背景。

新素材会生成有损 WebP，透明抠图长边最多 1200 px 并保留 Alpha，满版长边最多 1400 px。主图上限为 350 KB，缩略图长边最多 420 px，大小约 20 KB。纹理简单的图片可以更小。满版输出为不透明图，来源若有透明区域则用白色填充。

按来源、品种、毛色、姿态、分辨率或审核状态筛选素材。详情支持查看原图和 Alpha，卡面预览支持比例、安全区、破框和鼠标视差。框选或多选后可批量收藏、淘汰或添加标签。淘汰状态可恢复。

| 全屏快捷键 | 操作 |
| --- | --- |
| ← / → | 上一张 / 下一张 |
| A / D / F / S | 选中 / 淘汰 / 收藏 / 跳过 |
| Space / B / Z | 放大 / 切换预览背景 / 撤销 |
| 1–5 / Esc | 评星 / 退出 |

导出可按许可过滤。ZIP 中包含 PNG、轻量 WebP、缩略图、`cats.json`、保留各来源的 `credits.json` 和带编号的 `contact-sheet.jpg`。本地导入默认使用「本地上传授权」，采集来源缺少许可时标记为「授权未明确」。

## 抽卡程序接入

部署在 `/cats/` 时，接口根地址形如 `https://your-domain.example/cats/integration/v1/`。本地接口根地址为 `http://127.0.0.1:18765/integration/v1/`。工坊运行环境需设置 `CAT_INTEGRATION_TOKEN`。使用带 Basic Auth 的反向代理时，为 `/integration/v1/*` 交由后端独立进行 Bearer 鉴权。

抽卡程序的服务端在每个请求中发送 `Authorization: Bearer <token>`。只有「已选中」且手动评了 1–5 星的素材进入卡池。抽卡以右侧详情的「抽卡星级」为准。尺寸等级 S/A/B/C 继续提供分辨率参考。

建议抽卡程序传入数字直接指定星级。若游戏使用 `R`、`SR`、`SSR`、`UR`，接口也可接收这些档位，分别对应 1–2 星、3 星、4 星、5 星。

| 请求 | 用途 |
| --- | --- |
| `GET pool` | 读取可抽总数 `total`、已选中但未评星数 `unassigned`、各星级 `stars: [{"stars":5,"count":2}, ...]` 和映射后的 `rarities`。按授权筛选时重复传入 `licenses` 查询参数。 |
| `POST draw` | 按卡位顺序返回 `items`。一批 1–20 个卡位，同批素材 ID 唯一。 |
| `GET assets/{id}/{variant}` | 返回透明抠图或满版图片。格式为 `png`、`webp` 或 `thumbnail`，素材撤回或取消星级后返回 404。 |

```json
{
  "slots": [2, 3, 2, 4],
  "exclude_ids": [],
  "licenses": ["CC0 1.0"]
}
```

`slots` 中的数字指定准确星级，档位字符串使用上面的星级映射，`null` 允许任意已评星的素材。省略 `licenses` 或传空数组会跳过授权过滤。返回项有稳定的 `id`、人工星级 `stars`、对应的 `rarity`、处理后图片的 `width` 与 `height`、`tags`、各图片版本的 `images` 和署名授权 `sources`。画面类型通过 `artStyle` 和 `hasAlpha` 表示，分别为 `cutout` / `true` 或 `full_art` / `false`。使用 `new URL(item.images.webp.path, baseUrl)` 解析图片地址，根地址保留末尾的斜杠。

管理接口可用 `GET /api/assets?view=selected&stars=5&artStyle=full_art` 查询已入池的 5 星满版。向 `POST /api/import` 上传时，将文件放入 multipart 的 `files`，并在 `metadata` 表单项传入 JSON，例如 `{"artStyle":"full_art","rating":5,"status":"selected"}`。

批次里的任何卡位缺素材时，整次请求返回 HTTP 409，`detail.code` 为 `INSUFFICIENT_POOL`，`detail.shortages` 给出请求的星级或稀有度、需要数量和可用数量。调用方决定概率和缺货处理。401 表示令牌缺失或无效，422 表示参数格式错误。接口读取当前卡池，每次调用不会扣库存或写入抽卡历史。

本地导入的默认授权在 `sources` 中以 `license: "本地上传授权"` 和 `license_status: "declared"` 下发。接入方若按授权名称维护允许列表，可加入「本地上传授权」以接收本地上传的素材。

### 给抽卡项目的接入提示词

```text
将本项目正式抽卡用的新猫咪素材改为通过 Cat PNG Collector 获取。请先阅读现有抽卡、图片加载和渲染代码，再按以下约定接入。

从抽卡服务端环境读取 CAT_COLLECTOR_BASE_URL 与 CAT_COLLECTOR_TOKEN。部署在 /cats/ 时，接口根地址形如 https://your-domain.example/cats/integration/v1/，请使用实际部署域名。由服务端用 Authorization: Bearer <token> 调用工坊。如项目只有静态前端，实现一个同源的服务端接口，把令牌留在服务端。

沿用项目的稀有度概率、抽取数量与抽卡记录逻辑。工坊只使用「已选中」且人工评星的素材。项目先算出每个卡位所需的星级或档位，再一次 POST draw，例如 {"slots":[2,2,3,4]}。档位兼容关系为 R=1–2 星、SR=3 星、SSR=4 星、UR=5 星。根据响应 stars 读取人工星级。同批 ID 唯一，结果顺序对应 slots。发放前先确认接口和所需素材均可用。如果 HTTP 409，显示缺少的星级或档位，取消本次扣费和记账。网络失败提示重试。保留项目已有卡图供过往记录与演示模式使用。

通过 new URL(item.images.webp.path, baseUrl) 取 WebP，PNG 用于需要无损素材的管线，thumbnail 用于列表。这些路径需要 Bearer 鉴权。由抽卡服务端下载并缓存成功发放的卡图，再从本项目自己的地址提供给浏览器。根据 artStyle 和 hasAlpha 渲染。cutout 使用透明图和一致的裁切坐标驱动卡面与前景图层，full_art 使用完整背景。以工坊 id 持久化素材映射，存下 sources 的作者、源页和授权信息。通过 licenses 允许列表限定新素材的授权范围。

如果本项目是 Meowverse，检查 src/app.js 的 data/cats.json 加载及 src/gacha.js 的 R/SR/SSR/UR 四档逻辑。保持单抽、六连与最高稀有度最后揭晓的体验。将工坊返回的图和字段映射成现有卡牌结构。对有历史记录的卡牌保留稳定 ID 与缓存图像。

实测单抽、混合稀有度多抽、同批去重、空档位、失败时未记账、透明边缘正确，以及浏览器网络请求和前端产物里没有工坊令牌。
```

## 验证

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

集成测试在临时目录覆盖导入、审核、筛选、去重、任务进度、授权过滤导出、5 星满版入池和 WebP 压缩。测试数据与工坊里的真实采集素材隔离。
