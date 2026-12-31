# 平行五通攻略源文件

电脑端「平行五通攻略」和安卓端「攻略」页读取的是 `assets/parallel-guide/reader-data.js`。这个文件和 `manifest.json` 都由本目录生成，不要手改。

| 文件 | 内容 |
| --- | --- |
| `guide.json` | 发行信息、五个地区、道具、港口、资料来源 |
| `phases/NN-<id>.json` | 一个阶段一份：阶段卡片（`phase`）、本段目标（`routePlans`）、逐步清单（`detailGuides`）、原文截图顺序（`docxScreenshots`） |
| `atlas.json` | 所有地图图片的尺寸与来源 |
| `map-notes.json` | 地图默认标注点 |
| `route-guides.json` | 复杂山洞的社区路线图 |

`detailGuides` 里每一步依次是：`place`（地点）、`action`（动作说明）、`npc`（必打对战编号）、`gain`（获得）、`visuals`（这一步的截图与地图标注），可选 `mapNotes`（这一步地图上的标点）和 `keyShots`（关键剧情配图）。

- `id` 是阅读进度的保存键，修改内容时不要改；新增步骤用新的 `id`，并让 `baseIndex` 等于它在本阶段的位置（从 0 开始），阶段 `route[].guideIndices` 指向这些位置。
- 复杂步骤可加 `trail`，按玩家经过的顺序写路段。每段用 `title` 标出楼层或机关，`lines` 列行动，`tip` 提醒易错点；`map` 引用这一步 `visuals.maps` 的地图 ID，回程可以复用。`frame` 可用百分比 `[左, 上, 宽, 高]` 聚焦当前房间，点图仍可查看全层。没有整层地图时，用 `path` 列出至少两个实地地标，用 `detour` 注明第一个岔口的支路。
- `short` 用作阶段内的步骤跳转，`featured` 把重点步骤放到总览。楼层切换不改完成进度。走法依据放在 `routePlans.references`（`title`、`url`）。增减图片时同步 `visualOrder`，每个 `visualId` 出现一次。
- 新截图放进 `assets/parallel-guide/assets/docx/`，在 `visuals.shots[].src` 里写相对路径；PNG/JPG 可用 `--webp` 统一转换。

```powershell
$env:PYTHONPATH = 'vendor'
.\.runtime\python312\python.exe scripts\build_parallel_guide.py          # 生成 reader-data.js 与 manifest.json
.\.runtime\python312\python.exe scripts\build_parallel_guide.py --check  # 只检查是否已同步（测试也会检查）
.\.runtime\python312\python.exe scripts\build_parallel_guide.py --webp   # 把新加的 PNG/JPG 转成 WebP 并更新引用
```

生成时会检查：阶段顺序、步骤 `id` 不重复、地图编号存在于 `atlas.json`、所有引用的图片文件存在。样式在 `assets/parallel-guide/pixel.css`（像素风，最后加载，覆盖 `styles.css` 与 `reader.css`）。
