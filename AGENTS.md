# 项目协作约定

## 必须执行的发布要求（用户确认：2026-09-15）

每次完成一批源码修改，默认必须同时完成 Windows 打包和 GitHub 上传；不能只交付本地源码。用户在当次任务明确要求不发布时除外。

1. 使用与构建依赖匹配的 Python 3.10–3.12，优先 3.12。vendor 是解释器 ABI 相关目录，不要把 3.12 vendor 混入 3.13 测试环境。
2. 更新 app.py 的 APP_VERSION、version_info.txt、发布说明和使用说明；使用新的语义版本，不覆盖已经公开发布的版本和资产。
3. 运行完整测试、语法检查及 git diff --check；失败时修复，不得带失败结果发布。
4. 使用 PowerShell 7 执行 release.ps1。它须构建单文件 Windows EXE、执行 EXE 自检、生成 ZIP 和 SHA-256。测试实际产物，不以源码测试代替打包验证。
5. 检查 git diff，确保未包含真实库存、账号数据、密钥、vendor、构建缓存或无关文件。
6. 将本批源码提交并推送到 origin（预期 Cruozz/pokemmo-breeder-helper）的 main；推送前确认远端未出现未整合的新提交。禁止强推、覆盖别人提交或重复发布旧版本。
7. 建立 v<版本号> 标签和 GitHub Release，至少上传版本 ZIP、单文件 EXE、SHA256SUMS.txt；发布前核对账号和仓库写入权限。尽量先创建 draft 并验证所有资产，再公开。
8. 核对 GitHub 上的提交、标签、资产尺寸和哈希；回复中给出发布页、下载地址、本地文件及测试结果。
9. 如果网络、凭据或构建阻塞，保留已完成工作，明确区分“已打包”“已推送源码”“已公开 Release”，不得把未完成的上传声称为完成。

这是针对后续源码修改的持续约定，不是定时任务。不要为了满足该约定擅自操作游戏或上传用户库存。

## 后续发布补充（用户确认：2026-10-12）

1. 后续更新的下载 ZIP 只保留根目录下的 `Pokemmo孵蛋助手.exe`，不放入说明、第三方声明、校验文件、自检报告或其他文件。打包时更新 `release.ps1` 的归档输入，并检查 ZIP 中只有这一个 EXE；构建验证和单文件程序内必需的数据仍须保留。
2. SHA-256、自检报告和其他构建记录保留在 ZIP 外；GitHub Release 的独立 EXE、ZIP 和校验文件发布要求继续执行。
3. 每次更新除发布 GitHub 外，还须将同一份版本 ZIP 同步上传到夸克网盘的 `全部文件 / 软件 / Pokemmo孵蛋助手` 文件夹。用户已确定目标目录；当前可操作的登录会话尚未确认，首次同步前需确认登录并验证上传；不得要求用户在对话中提供密码、Cookie 或令牌。
4. 分别核对 GitHub 和夸克的上传结果。夸克连接、登录或上传受阻时，继续完成可完成的 GitHub 发布，并明确报告夸克尚未完成，不能把同步上传声称为完成。

## 成本规划偏好（用户确认：2026-10-12）

1. 用户希望新增成本统计和最省钱孵蛋路线。默认按“总消耗价值”优先比较：实际消耗的库存素材也按估值计入，以减少素材浪费；同时显示“还需支出”，区分已有库存价值与后续购买、道具和指定性别费用。
2. 默认估值口径以用户进一步说明为准：头目行情视为对应进化家族的 2V 头目价格，库存 2V 头目可自动使用；3V 及以上头目须手动估值。普通 1V 使用对应蛋组、性别及 V 属性的蛋组 1V 行情。性格和技能等额外溢价可手动覆盖，手动估值优先；其他素材缺价标为待报价，不把缺价当作零成本。这是用户指定的默认估值口径，不要求默认行情同时包含完整性格和技能条件。
3. 成本比较仍须遵守既有孵蛋约束和素材保护规则。新增费用模型时，避免把中间子代的累计成本和其父母成本重复计入。
4. 报价采用行情自动报价＋手动补充。指定性别费用在软件内填写，无特殊情况默认 5,000；特殊性别比例须明确填写。用户夸克网页版已登录于 Edge，后续上传必须使用用户 Edge 会话；当前浏览器工具尚未连接 Edge，不能以 Codex 内置浏览器代替其登录会话。
5. 计算策略显示名为“省钱规划”，选项顺序为库存优先、步骤优先、省钱规划。成本窗口突出总消耗价格：字体放大并使用明显颜色；删除一般算法和金额说明段落，仅保留数据、待报价项目与必要操作反馈。

## 成本与补购口径更新（用户确认：2026-10-12，覆盖上文默认值）

1. 新规划默认只比较新增支出，自己的库存精灵不计成本、不要求估值；采购、护腕、不变之石和指定性别费用继续计算。库存估值计入成本作为可选项，历史执行路线保留原报价口径。
2. Windows 增加独立的“补购最高 V 数”，默认成品 V 数减 2，普通最低 1V、头目最低 2V。例如 5V 成品默认最高补购 3V，可手动调整。上限只限制购买素材，已有高 V 库存正常使用。
3. 修复低分辨率扫描窗口、预览滚动框选和 Windows DPI 截图坐标；纠正已确认的 OCR 名称错误时保留本机修正前记录，不上传库存。

## 技能母系与性格流程（用户确认：2026-10-15）

1. 普通可异性繁殖的蛋组保留目标母系，IV、技能和性格父本允许其他兼容物种；技能可在升 V 时分步传入并沿母系保留，不要求起点母体或每个父本都带齐全部技能。头目目标仍要求双亲为头目。
2. 已有母体或库存公体可转母时，不默认补购同种双技能素材；只有明确手动报价后才把现成技能采购作为备选。库存优先保留原补购数量、步骤、库存利用优先级，同等条件用报价比较；省钱规划仍按新增支出比较。
3. 升级、回忆、写生等只能根据明确的技能来源资料规划为待执行准备，不能当成当前库存已经会、出生时自动获得或免费动作。技能准备单独手动报价，未知留待报价；导图、文字步骤、执行快照和核销提示须一致。
4. 新母体规划在满目标 IV 时才确认随机性格；未命中后保留携带技能的母体，再制作同蛋组性格手并按原分阶段保底流程收尾。旧执行路线保留原提示阈值，重算后使用新流程。

## 发布与技能候选补充（用户确认：2026-10-15）

1. 后续发布只同步 GitHub，不再上传夸克网盘；本条覆盖此前全部夸克同步要求。
2. 技能支线允许使用库存进化形态与雌性辅助母体；分别核验实际亲本与孵出物种的技能。原 X 位带 V 库存保护继续生效。
3. 自动采购先检查公开行情的家族、头目与性别挂牌情况；无挂牌或缺少可用数据时不默认推荐，手动明确报价可作为备选。基础行情不保证指定 V 位或现成遗传技能，升级／回忆等准备继续明确列出并单独报价。
4. 本批不新增库存未入选原因界面。

## 实时采集与提前性格（用户确认：2026-11-10）

1. 两端新路线都提供可选的提前性格登记：目标 5V 从 4V、4V 从 3V、3V 从 2V 开始，公母均可；只在未使用不变之石且明确设置目标性格时提供。未选择继续原路线；选择后先原子核销父母、保存子代真实性格，再按原最终目标生成建议，用户确认后替换路线。满目标母体的主动性格询问继续保留。
2. 安卓使用系统屏幕共享授权与前台服务采集，通过悬浮窗填写用户名、仓库、格位和每仓格数，提供手动采集、下一只与自动模式。只读取用户允许的画面，不操作游戏。稳定画面自动保存待核对素材与位置；不确定结果不自动成为已核对库存。画面完全相同的不同精灵支持手动下一只，跳格须修改位置。
3. 后续版本继续发布 GitHub，并同步 Windows ZIP 与 Android APK 到夸克网盘 `文件 / 软件 / Pokemmo相关 / Pokemmo孵蛋助手`；本条覆盖 2026-10-15 的不上传夸克规则。新文件核验成功后才删除同项目同平台旧版发布包，不清空回收站、不动其他文件；用户当次明确选择自行上传时交付文件并如实说明。
4. 测试默认使用隔离的模拟器应用；真机安装授权不自动扩展为真机测试授权。

## 手机库存体验补充（用户确认：2026-11-10）

用户要求浮窗小字、像天王辅助一样选择用户名并填写仓库页格、识别提速、浅色非黑绿界面、识别后直接入库及电脑通用JSON。实时采集默认直接写入库存并保留待确认状态；完整性不足保留草稿，已占仓位不得静默覆盖。截图／录屏也提供直接入库入口。此条覆盖此前仅保存草稿的默认行为。

## 浮窗交互补充（用户确认：2026-11-10）

最小化为小按钮时自动识别入库；展开时冻结识别预览，下一只确认入库后才继续，最后一只提供保存并结束。相同完整资料继续等待新画面，下一只不得清空上一只去重记录；此条覆盖此前允许同画面手动重复录入的行为。结果包含名字、性别、性格、六项IV，公蓝、母粉、31绿；自动提示五秒或游戏触摸关闭且不得吞游戏点击。主界面调节透明度、字号及自适应／手动宽高。

## 粒子与时装（用户确认：2026-11-14）

1. 粒子随配种子代持续保留；严格去重比较双亲实际粒子集合。已带 A、B 的后代继续作为亲本不算重复，但不可再加入独立携带 A 或 B 的素材。所有附带粒子均参与检查，不仅检查用户所选目标。
2. 默认保护粒子素材；另提供指定目标粒子多选、无视粒子、同种粒子限一次。无视模式可当普通素材消耗，其他模式不猜测未知粒子。多粒子补选仅用户主动打开，不干扰连续录入。
3. 时装始终默认保护。时装目标保留同一后代母系至成品；公体可用百变怪转母。仅该次规划取消目标 X 位 31 的素材保护。当前五个时装进化家族见 docs/particles.md。
4. 粒子优先用于升 V 或锁性格；无用 V 粒子允许先以真实配种接入低 V 支线。路线重算不得丢失粒子要求或替换原时装母系。
5. 安卓稳定详情经过有限重读仍缺名字或 IV 时保存原图、仓位到待审核，避免重复草稿；不能自动成为已核对库存。编辑表单时暂停后台采集处理，降低掉帧。

## Windows 批量入库与按需补充（用户确认：2026-11-15）

1. 连续识别与批量识别是两个独立入口。批量从指定账号、仓库页及起始格连续选择 1～20 只，读取仓库和放生确认名单，不操作游戏。
2. 批量识别默认直接保存库存并显示“未审核”，未审核状态本身不阻止作为素材使用。识别到什么先保存什么，不强制手填性格、粒子、时装等项目，名字、性别或 IV 未读全也允许入库；数量、范围和占用仓位冲突仍须拦截，不能错配或覆盖已有库存。
3. 性格和其他资料按客户需要，在库存编辑或批量结果中补充同一条记录；不设置必须登记的性格名单，不要求全部项目填满才保存或标为已审核。空性格不作为已知目标性格，规划只使用已知资料；名字、性别和仓位证据不足时等待必要信息补齐。
4. 已知粒子、时装等保护继续执行。补填只更新相应项目，不清除其他已知资料，不重复入库，不恢复已消耗的素材。图片、草稿与真实库存只保存在本机。
5. 当前只发布 Windows；Android 旧签名未解决前不发布新 APK。共享模型及规划模块有改动时仍完成 Android 兼容构建、单元测试与 lint 检查。

## 批次接续与头目缩略图（用户确认：2026-11-15）

1. 完整入库后点击“新批次”时从下一格接续，保留原先每批数量（默认 20），满页后接续下一页；页尾剩余不足时只录剩余格，下一页恢复原数量。未全部入库、失败、空批次或旧结果参数已变更时不得自动跳格，上批资料仍可恢复。
2. 批量头目识别以每格精灵缩略图外层红边为证据，严格限制在单格精灵区域，排除邻格、数字、性别、蓝钻和选中边框。需检查颜色、环绕分布与轮廓，不能把天然红色身体当作头目；证据不足保持未填写，不妨碍按前述规则先入库。

## 高亮提示与指定仓位（用户反馈：2026-11-15）

1. 仓库当前光标、单格蓝框和局部高亮不能作为整批选择范围的可靠证据，只作提示。数量一致时按用户填写的仓库页、起始格与数量对应，不因高亮不同阻止入库或清空已经读取的仓位、性别、等级与头目信息。
2. 名单数量不符、非法或跨页范围、已有仓位占用继续拦截，不能以修复高亮误判为由覆盖库存。结果页应可直接重用已保存截图重新识别，帮助恢复旧版因高亮拦截的批次，不要求重新手填性别或所有补充资料。

## Qt 界面迁移（分支 ui-qt，用户确认：2026-11-21）

用户要求把电脑端界面从 Tk 全部迁到 Qt（PySide6），外观采用 GBA/PokeMMO 像素风（红色标题栏、青色背景、深色像素窗框、黄色主按钮、Fusion Pixel 像素字体）。本批**不发布、不推送、不建 Release**，只在本地分支开发并给用户测试包；上方“必须执行的发布要求”在用户明确同意前暂停适用。

### 位置与运行
- 工作树：`F:\Codex\pokemmo-breeder-helper-qt`（分支 `ui-qt`，基于 origin/main v0.2.51）。旧副本 `F:\Codex\pokemmo-breeder-helper` 是用户自己的旧工作，不要改动。
- `.runtime`、`vendor` 是指向旧副本的目录联接；PySide6-Essentials 6.11.3 装在 `vendor-qt`，pytest 8.3.5 装在 `vendor-test`（均已加入 .gitignore）。
- 启动预览：双击 `启动新界面预览.bat`，或 `.\.runtime\python312\python.exe qt_app.py`。预览读写真实库存，启动前自动备份到 `%LOCALAPPDATA%\PokeMMO-Breeder-Helper\qt-preview-backups`（保留 5 份）。
- 原 Tk 程序 `app.py` 保持可用、不改业务逻辑；Qt 入口是 `qt_app.py`。

### 架构（复用原逻辑，只换界面）
- `qt_ui/tk_shim.py`：在导入 `app` 之前把 tkinter 的 StringVar/BooleanVar/IntVar、messagebox、filedialog 和 `PIL.ImageTk.PhotoImage` 换成 Qt 实现。**任何导入 app.py 的代码都必须先 `tk_shim.install()`**（`qt_ui/qt_app_window.py` 已在顶部处理）。
- `qt_ui/compat.py`：Var（get/set/trace_add + Qt 信号）、Scheduler（after/after_idle/after_cancel→QTimer）、RootAdapter（Tk root 的 title/geometry/bind/winfo_* 等）、messagebox/filedialog。
- `qt_ui/tk_widgets.py`：带 Tk 接口的 Qt 控件（Label/Button/Entry/Combobox/Spinbox/Checkbutton/Text/Listbox/Progressbar/Treeview/Frame/PhotoImage），支持 configure(text/state/style/values)、pack_forget/grid_remove、insert/delete/selection 等，原 App 方法可直接操作它们。
- `qt_ui/tk_canvas.py`：基于 QGraphicsView 的 tk.Canvas（图片、矩形、折线、文字、tags、current、find_overlapping、bbox、scan_mark/dragto、Tk 风格事件绑定）。实时预览、思维导图、文字步骤都靠它跑原绘制代码。
- `qt_ui/route_views.py`：继承原 `mind_map.BreedingMindMap`、`route_view.BreedingTextSteps/BreedingRouteView` 的 Qt 宿主，只换外框和工具栏。
- `qt_ui/qt_app_window.py`：`QtApp(QtDialogsMixin, app.App)`，重写各 `build_*` 为 Qt 布局，并把属性名保持与原版一致（status_label、inventory_tree、plan_map 等）。原响应式布局方法改为空操作。
- `qt_ui/app_dialogs.py`：ChildWindow（替代 Toplevel）和已迁移的弹窗；`qt_ui/account_order.py`：账号排序。
- `qt_ui/theme.py`：调色板、QSS（九宫格贴图在 `assets/ui/*.png`，Qt 拉伸不平铺）、像素字体（无抗锯齿，缩放取整）。字体由 `scripts/build_pixel_font.py` 生成，许可证随附。
- `qt_ui/inventory_page.py`、`qt_ui/main_window.py` 是早期只读预览，已被 QtApp 取代，可删除。

### 已完成
- 全部电脑端界面已迁至 Qt（PySide6）GBA 像素风：扫描工作区（连续识别与批量识别 `BulkCaptureWorkspace`）、素材库存页、孵蛋规划页、像素调色板思维导图/文字步骤、独立路线窗口、实时情报（当前头目/变化洞窟/市场行情与走势图）、资料（群怪分布/精灵图鉴/努力值）、并行指南（`ParallelGuideWorkspace`，通过 `QWidget.winId()` 嵌入 WebView2 宿主进程）、作者页；
- 全部弹窗已迁至 Qt：弹出预览（`QtPreviewZoomWindow`）、成本与报价（`QtCostDialog`）、性格、遗传技能、分布与遗传技能、新建账号、收款码、重复检查、账号排序、粒子选择、粒子/时装规则、批量核对编辑弹窗；
- 路线思维导图（用户 2026-11-23 要求“好查看”）：Qt 版由 `qt_ui/route_map.py` 的 `PixelRouteMapMixin` 绘制紧凑像素卡片（280×74；公蓝/母粉/灰底色、左侧路线色条、定位＝账号＋仓位、性格、个体值格直接显示 31/X/具体数值（用户不要 HABCDS 字母）、携带道具、状态角标），默认横向树，可切金字塔，带“适应窗口”。`MindMapNode` 新增仅供显示的 `location/nature/held_item` 字段，Tk 版绘制不受影响。像素字体的合成粗体会裁掉首列像素，导图文字统一走 `Canvas.create_text(margin=1)`。回归探针：`scripts\qt_dev\route_map_steps.py`（合成数据，经 run_limited 运行）；
- 文字步骤（用户 2026-11-23 指定设计稿 B「Pokéball Pop」看板风）：`qt_ui/route_steps.py` 的 `KanbanTextStepsMixin`，按 `route_view.text_steps` 的阶段分“第 N 轮”泳道，泳道随窗口宽度换行；卡片含属性 chip、状态印章（已孵出/可以孵啦/孵化中/待采购/等待中/待启用）、亲本行（精灵、性格·31 项、定位、道具），可执行步骤带“孵出并核销”按钮（走 `on_step_activate` → `_activate_plan_step_number`）。回归探针：`scripts\qt_dev\route_steps_steps.py`；
- 窗口自适应：规划页的按钮行（`QtApp._bar`）和导图工具栏/图例改用 `qt_ui/widgets.py` 的 `FlowLayout`，窗口变窄时自动换行而不是被截掉（滚动区禁用了横向滚动条）。回归探针：`scripts\qt_dev\planner_reflow_steps.py`（700/900/1100/1400 宽，断言控件右边缘不超出视口）；
- 全局快捷键（`<Return>/<KP_Enter>/<space>/<F8>`）通过 `QShortcut` + `_BatchShortcutGate` 接入 `QtApp`；
- 本地打包脚本 `scripts/build-qt-exe.ps1`（输出至 `dist-qt/Pokemmo孵蛋助手.exe` 与仅含根目录单 EXE 的 `dist-qt/Pokemmo孵蛋助手V<版本>.zip`，校验与自检报告保留在 ZIP 外，支持 `--plan-worker` 与 `--self-test`，未推送/未发布）；默认同时把该版本 ZIP 复制一份到当前用户桌面（`[Environment]::GetFolderPath('Desktop')`）。脚本带 UTF-8 BOM，Windows PowerShell 5 靠它读中文文件名，改脚本时保留 BOM；刚打包的 EXE 第一次自检偶尔因系统扫描超时，直接重跑即可；
- 安卓端已套用浅色 GBA 像素主题（浅薄荷白底非黑绿、Fusion Pixel 像素字体、像素直角描边、红色 GBA 顶栏及同步浅色像素悬浮窗）。
- 导入ZIP（2026-11-28；用户要求按钮与弹窗名称叫“导入ZIP”，不要叫“导入游戏导出”；上次成功读取的 dump.zip 路径存于 inventory.db metadata `game_dump_path`，再次点开文件框默认选中它）：库存页“导入ZIP”读取 PokeMMO 自带的 设置 → 工具 → 转存可编辑资源 → 勾选“已拥有的宝可梦” 生成的 `游戏目录\dump\resources\dump.zip`（内含 `data/monsters.json`）。逻辑在 `game_dump.py`（解析、按账号合并计划 `plan_import`、账号推荐 `suggest_account`），弹窗在 `qt_ui/game_import.py`，保存用 `storage.save_imported_inventory`（单事务；导入前整库 JSON 备份到 `%LOCALAPPDATA%\PokeMMO-Breeder-Helper\import-backups` 保留 5 份，删除的行进“撤销删除”）。已用用户真实导出核实：`slot` 为全局格号，每仓 60 格、行优先每行 10 格（仓＝slot//60+1，格＝slot%60+1）；仓号是仓库原始编号，玩家在游戏里拖动调换仓库顺序后显示页会变而导出不变（FiveBit 实测导出第 2 仓＝游戏第 8 页，仓内格位不变），客户端配置里也没有仓库顺序，所以弹窗有“仓库页对照”：`infer_box_pages` 用该账号库存里同一只精灵（游戏 id 或种类＋完整 IV、同格）投票推断，其余默认同号由用户核对，页码重复时禁止导入，`remap_boxes` 应用后再 `plan_import`；`alpha`＝头目、`hidden_ability`＝梦特、`gender` 0 公/1 母/-1 无；性格名带模组装饰（如 `◆爽朗◆(Jolly)`）按括号内英文映射；物种按 `species_id`（全国图鉴号）取本地名，模组名后缀（`'草`、` 飘`、`♀`）不可直接用；`form_name` 含时装名（如 `忍者(Ninja)`），季节形态不算时装；`accountPC` 目前与 `pc` 逐条相同，按 `object_id` 去重；导出不含角色名，需用户选账号。合并：同 `object_id` → 同格同种且 IV 相容 → 账号内完整 IV 唯一匹配（换格）→ 其余新增；被别的精灵占用的格为“仓位冲突”，账号内游戏已没有的为“游戏中已不在”，两者默认不删、需勾选。导入记录标已审核，保留本机 id、备注、规划进度、时装母系，`Monster.game_object_id` 记录游戏 id。测试：`tests/test_game_dump.py`，界面探针 `scripts\qt_dev\game_import_steps.py`（`GAME_DUMP` 环境变量可指向真实导出预览）。
- 软件图标（用户 2026-11-28 从 8 个候选里选了“5 蛋壳帽”：粉色圆角底、百变怪头戴半个蛋壳）：由 `scripts/build_app_icon.py` 在 32×32 网格上绘制，只做整数倍最近邻放大（ICO 的 16/48 用 BOX 缩小）→ `assets/app-icon.png`（1024）与 `assets/app-icon.ico`（16/32/48/64/128/256）。Qt 窗口图标用 .ico，标题栏用 PNG 最近邻缩到 32；安卓启动图标由同一脚本生成：自适应图标层 `drawable-nodpi/breeder_launcher.png` 为满版粉底＋无边框图案（按 66dp 安全圆取最大整数倍），旧版 mipmap 用带边框的整图（安卓 0.10.6 起）。改图标请改脚本里的像素图再重新运行。本机没有 PowerShell 7，`scripts/build-android.ps1` 跑不了，直接在 android-app 用 `gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug -PplannerBuildPython=<.runtime python312>`，JAVA_HOME＝`F:\Codex\.tools\temurin21\jdk-21.0.12.1+1`，ANDROID_HOME＝`%LOCALAPPDATA%\Android\Sdk`。Windows 换图标后同路径旧 EXE 可能因图标缓存仍显示旧图，可运行 `ie4uinit.exe -show` 刷新。
- 实时情报（2026-11-28 排查）：Alphapedia（alpha.pokemmotools.org）首页与 /rotations 仍正常；头目每天 4 个时段（UTC 00/06/12/18 起，前 4 小时 45 分内出现，持续 75 分），`alpha_status` 据此提示“本时段还没人上报/已出现过/下一只最早几点”。打开实时情报页时对过期的头目和洞窟各补一次请求（`LiveWorkspace.catch_up`，即使用户暂停了自动刷新），之后仍按定时/固定时段/手动刷新。10-29 游戏更新后变化洞窟单遇被官方暂时移除，来源只提供群怪，界面会注明。行情来源 tool.lzpoke.com：道具价格正常更新，宝可梦行情（pokemonQueries，`stale`/`sourceUpdatedAt`）停在 2026-10-30；已查 MMOBreeder、PokeMMO Hub、fiereu 价格 API 均只有道具、没有宝可梦行情，暂无替代来源。底部状态会写明宝可梦行情停在哪天；不变之石等道具自动报价改为只看该道具报价时间，不再被整体 `stale` 拦截。
- 资料页像素图鉴风（用户 2026-11-28 嫌原表格版“素”，参考 dex.pokemon.cn 与 dex.pokedream.cn，选定“像素图鉴风”、本轮只做三个原生页、群怪要“按精灵＋按地点”）：`qt_ui/guide_workspace.py` 重写为纯 Qt 的 `PokedexPage`/`HordePage`/`EffortPage`，不再继承 Tk 的 `guide_views.QueryPage`（Tk 版 app.py 不受影响）；`QtGuideWorkspace` 仍提供 `show(mode, species_id)`、`pages`、`destroy()`。绘制组件在 `qt_ui/dex_widgets.py`（属性/能力/地区/时段配色、共享 `SpriteCache`（从 `pokemon_atlas.png` 裁切去透明边，整数倍最近邻放大，小图标才平滑缩小）、`CardGrid`/`CardList` 只画可见卡片、`ChipCloud`、`StatBars`、`GenderBar`、`PortraitDisc`、`EvolutionChain`、季节×时段 4×3 小方格）。数据辅助在根目录 `dex_data.py`（无 UI）：PokeMMO 无妖精属性且钢仍抵抗幽灵/恶，相性用第 2–5 世代表；进化树与中文进化条件；招式按升级/遗传/教学/学习器/其他分组；`horde_spots`（按地点，成员列出该点全部群怪并高亮搜索命中）、`species_horde_spots`（带“同群”）、`effort_spots`（纯点按地点聚合，纯度沿用 `GuideDatabase.pure_effort_conditions`，按每群努力值排序）。测试 `tests/test_dex_data.py`；界面探针 `scripts\qt_dev\dex_pages_steps.py`（760/1100/1440 截图、横向溢出检查、点击/键盘/跨页跳转断言）。

- 遗传技能与粒子规划修复（用户 2026-11-28 报 5V 固执始祖大鸟：不选技能、不选粒子有路线；选双刃头锤＋掉包、或选灵棺粒子、或两者都选都没有路线）。复现用用户真实库存的只读副本（放 `%TEMP%` 沙盒，设 LOCALAPPDATA），关键前提：宝可梦行情自 10-30 停更，交易行补购全部不可用，路线只能来自库存；用户百变怪全是头目，需要“普通目标允许使用头目素材”。两处原因：① 库存里能靠升级／回忆／写生学会技能的素材（如直冲熊 Lv1 掉包）不算携带者，跨蛋组遗传链（直冲熊→浮潜鼬♀→泳圈鼬→铁螯龙虾♀→龙虾小兵→始祖小鸟）无法起步。用户规则：库存里能学会的素材视为可先在游戏里回忆再配种。`find_chain_candidates` 现在为**与目标不同蛋组**的库存素材额外生成一份“配种前准备”变体（同 used_ids，导图／文字步骤／成本显示为技能准备，待报价）；同蛋组供体和目标线仍由 IV 搜索里的 `_with_prepared_moves` 处理（对全部素材加变体会挤掉更优路线，曾导致两项旧测试失败）。② 只开“百变怪转母”（不开百变怪）时，转母只挑与目标同为普通的百变怪，忽略已允许的头目百变怪，于是改买虚拟百变怪，带灵棺的头目百变怪永远用不上；现在已允许头目素材时头目百变怪也可用于转母（子代仍为普通）。测试：`tests/test_egg_moves.py::...relearn...`、`tests/test_cosmetics.py::test_conversion_only_ditto...`。`scripts/qt_dev/run_limited.py` 新增 `--cpu N`（默认仍 40 秒），只跑规划时可放宽到数百秒（单次规划在用户库存上要 1–6 分钟 CPU）。
  - 用户实际设置（截图）是不勾“普通目标允许使用头目素材”、只勾“仅用百变怪转换母体”：此时双刃头锤只能经太阳珊瑚、掉包只能经龙虾小兵／铁螯龙虾传入，而用户这两种全是头目或目标 X 项 31 受保护，没有可用路线是正确结果。补充：① 规划失败时报告新增“遗传技能缺口”（`planner._egg_move_gap_lines`：每个技能的入口物种、可用／头目／X 项保护数量、勾选头目素材提示、行情过期无法补购提示）；② 修复失败原因被刷新冲掉的显示问题（`refresh_plan_status` 以前不带报告重绘，面板退回“尚未生成规划”），现在用 `last_plan_report` 保留。PokeMMO 回忆只能恢复该精灵孵化时就带的蛋招式，不能给任意素材教蛋招式；用户若确知某素材孵化时带过，可在库存里补录该技能。
- 时装＋粒子与导图 V 数（用户 2026-12-04 报 5V 爽朗时装路卡利欧：选灵棺＋只开“百变怪转母”规划不出；只选时装时导图出现“0V＋2V→1V”“1V＋2V→2V”）。复现结论：① 用户全部 22 只灵棺携带者都是头目或忍者时装猫老大（时装素材保护），未勾头目素材时没有灵棺来源，规划却在 `_structured_search` 兜底里空算约 606 秒 CPU 才笼统失败。现在 `find_chain_candidates` 在建好 `confirmed_inventory` 后检查目标粒子是否至少有一只可用携带者（粒子只来自库存，补购叶子不带粒子），没有就直接返回；`planner._particle_gap_lines` 在报告顶部列“目标粒子缺口”，按原因分组列出携带者。原因文字与叶子过滤同源：`chain_planner.leaf_block_reason`（`confirmed_inventory` 也用它）＋ `CosmeticPolicy.block_reason`（`allowed()` 即 `not block_reason()`）。② 那条路线本身正确：时装规划关闭 X 位 31 保护，`effective_material_v` 只算目标需要的项，16/21/31/31/11/29 的百变怪对 31/31/31/X/31/31 只算 1V；问题在导图按全部 31 计数并全标绿。`MindMapNode.iv_target`（各项是否需要 31，空＝旧行为）＋ `mind_map.off_target_perfect`／`counted_perfect_ivs`，库存素材卡（`App._material_iv_view`）、执行中路线（`execution_view`，取 `candidate_snapshot["target_ivs"]`）、Qt 导图／看板、Tk 导图／文字步骤统一只计目标项，目标为 X 的 31 显示灰色。另：头目叶子 `material_v` 至少 2，时装 0V 公体不能用头目百变怪一步转母（“不低于双方档位”），属既有保护。测试：`tests/test_cosmetics.py::test_target_particle_without_usable_carrier...`、`tests/test_route_map_fields.py::...off_target...`。
- 路线操作（用户 2026-12-04：拖动卡顿；放大后横向树底部、金字塔看不到也拖不动；文字步骤不显示内容）。原因：规划页是整页滚动区，页面最小高度写死 1250，导图又把滚轮全用来缩放，路线区下半截和导图滚动条在屏幕外却滚不到；左键只在空白处平移，放大后几乎没有空白；文字步骤画布没有最小高度，上方表单／高级规则／长说明一多就被挤成一条缝。现在：`widgets.ViewportHeight` 让“路线”框始终等于页面可视高度减 20（最小 520），去掉 1250；`tk_canvas.Canvas.wheel_scroll` 先把画布完整滚进页面、再滚画布、到头交还页面（独立窗口无外层滚动区时只滚画布）；导图滚轮上下、Shift 左右、Ctrl 缩放（0.4–2.0）；导图与看板左键任意处拖动超过 4px 即平移，原地按下松开才算单击（选中、勾选核销、“孵出并核销”都在松开时执行；双击的第二次松开没有对应按下，不会再次核销）。性能：`create_text` 不换行时用 `QGraphicsSimpleTextItem`（不建 QTextDocument，缩放一步约 90→22 ms），只有带 width 的换行文字仍用 `QGraphicsTextItem`；`qt_font`／`font_metrics` 带缓存；画布视口设 `WA_OpaquePaintEvent`。离屏测得导图内平移每步只重画 3px 条带和滚动条条带，推测卡顿主要来自整页滚动、缩放重绘和“只能在空白处拖”的操作方式（用户真机未逐项测）。探针：`scripts/qt_dev/route_interaction_steps.py`（另有 route_map／route_steps／planner_reflow 探针已改为同时识别两种文字项）。Tk 版 `mind_map.BreedingMindMap` 仍是滚轮缩放，未改。
  - 0.2.55 补充（用户截图：0.2.54 规划页大片空白、按钮行被拉开，文字步骤仍显示“暂无可显示的路线”）：`FlowLayout.minimumSize` 按“每项各占一行”累加高度（按钮栏报 560，实际 134），QScrollArea 用这个最小值撑高页面，以前靠页面 1250 固定高度＋路线框 stretch 掩盖；0.2.54 去掉后多余高度摊到各行。`ViewportHeight` 现在同时监听页面 LayoutRequest，把页面 minimumHeight 设为 `layout.heightForWidth(视口宽)`（显式最小值会覆盖 minimumSizeHint）。文字步骤：按用户目标（5V 普通路卡利欧、爽朗、时装、仅百变怪转母、不选粒子、省钱规划→18 步）用真实库存副本、真实“生成规划方案”流程，离屏与 Windows 平台插件都能正常显示，未能复现用户的空白；因此 `QtBreedingTextSteps` 的 set_root／_resize／_draw 加了保护（出错时在画布显示错误并写入 `%LOCALAPPDATA%\PokeMMO-Breeder-Helper\ui-errors.log`，见 `qt_ui/diagnostics.py`），`QtBreedingRouteView._show_mode` 每次切到文字步骤都重建，`qt_app.main` 安装 excepthook 记日志；EXE 自检新增内置示例路线在导图和文字步骤都要有图元。若用户仍看到空白，先要 ui-errors.log。
- 游戏时钟（用户 2026-12-04：在精灵分布显示现在能／不能遇到的精灵；选定“资料页顶部时钟”＋“全部显示并标注”，季节／时段筛选不自动跟随）。`game_clock.py`（无界面）：游戏分钟＝UTC 当日秒数×4/60 mod 1440（UTC 00/06/12/18 点为游戏 00:00），清晨 04:00–10:59、白天 11:00–20:59、夜晚 21:00–03:59，季节按 UTC 月份 (月-1)%4 → 春夏秋冬；闪光大赛等活动加速季节未建模。来源：PokeMMO 官方论坛时间与季节指南、PikaMMO 时钟与季节页、中文论坛北京时间对照表（测试里用它校对）。`QtGuideWorkspace` 顶部 `clock_label` 每 15 秒更新，时段或季节变化时重画所有 CardGrid／CardList；画卡时用 `guide_workspace._now()`。`dex_widgets.draw_condition_grid(..., now)` 给当前格画红框，`draw_now_mark` 最后调用：遇不到则整卡蒙灰，并画“现在可遇／现在遇不到 · X才有”（`game_clock.unavailable_hint`）。按精灵卡片用该精灵全部群怪记录判断（`HordePage.horde_conditions` 缓存），其余卡片用卡片本身的条件（受筛选影响，与小方格一致）；努力值纯点只蒙灰＋红框，不画字。测试：`tests/test_game_clock.py`。

- 平行五通与安卓资料页（2026-12-05，Windows 0.2.57 / Android 0.10.12；用户要求“手机版移植电脑端功能、优化两端平行五通”，选定移植资料页与平行五通、平行五通做到“拆源文件＋像素风”、配图转 WebP）：
  - 攻略源文件在仓库根目录 `parallel-guide-src/`（不进 assets，不打包）：`guide.json`、每阶段 `phases/NN-<id>.json`（阶段卡片、本段目标、逐步清单；每一步的 `visuals`／`mapNotes`／`keyShots` 合并在该步里）、`atlas.json`、`map-notes.json`、`route-guides.json`。`scripts/build_parallel_guide.py` 生成 `assets/parallel-guide/reader-data.js` 与 `manifest.json`（`--check` 只检查，`--webp` 转新图，`--extract` 从 reader-data 反推源文件）；拆分时已验证重建结果与原 reader-data.js 逐字节一致。步骤 `id` 是阅读进度键，补写内容时不要改。`draft_sha256` 是上游完成稿的标识，不是本文件哈希，保持原值。
  - 配图 685 张已转 WebP（580 无损、105 有损 q85：无损不超过有损 1.15 倍时取无损），约 45 MB → 15 MB；`atlas/manifest.json` 里的 sha256 仍是原始下载 PNG 的哈希。原 PNG 可从 git 历史找回。
  - 像素风在 `assets/parallel-guide/pixel.css`（最后加载，覆盖 styles.css／reader.css；字体 `assets/fonts/fusion-pixel.ttf` 随附许可证）。`?embedded=1` 为电脑嵌入、`&platform=android` 为手机（浅色顶栏、隐藏打印）。`app.js` 新增 `window.guideBack()` 供安卓返回键使用。`self-test.js` 在 700／1280／390 宽度均通过。
  - 安卓：顶部标签改为可滑动的四页（素材库存、孵蛋规划、资料、平行五通）。资料页 `ui/reference/`（`ReferenceViewModel`＋`ReferenceScreen`），数据来自 `android-app/app/src/main/python/mobile_reference.py`（复用 `guide_data`／`dex_data`，已加入 planner-modules.txt）；属性／地区／方式／努力值配色已从 `qt_ui/dex_widgets.py` 移到 `dex_data.py` 两端共用。游戏时钟 Kotlin 版 `data/GameClock.kt`，单元测试与 `tests/test_game_clock.py` 同一组参考值。`PokemonPortrait` 每个实例都会重新解码 1536×3936 图集，资料页改用 `LocalAtlas` 只解码一次。攻略页 `ui/guide/ParallelGuide.kt`：WebView 以 `https://appassets.androidplatform.net/parallel-guide/` 拦截请求从 APK assets 提供文件（无需 androidx.webkit，localStorage 进度可持久），字体直接读 `R.font.fusion_pixel`；Gradle 用 Variant API `addGeneratedSourceDirectory` 同步攻略（AGP 9 禁止向 SourceSet 加 Provider），不打包 self-test.js、manifest.json 和字体。

- 孵蛋规划解绑精灵行情与新版市场接口适配（2026-12-07，Windows 0.2.58 / Android 0.10.13，用户确认）：全网目前无可用实时宝可梦 GTL 行情（`tool.lzpoke.com` 宝可梦数据停在 2026-10-30），两端规划默认关闭 `require_market_availability`（`app.py`、`MainScreenViewModel.kt`、`breeding_cost.load_price_book`），库存不足时直接按补购最高 V 数与孵蛋规则生成待采购路线；`PriceBook.stone_quote` 在未手填不变之石单价时按需拉取道具实时挂牌价（离线不阻塞规划）。同步适配 `tool.lzpoke.com` 新版拆分接口（`?view=items`、`?view=pokemon`、OHLC 日 K 历史与 gzip 压缩），保留旧缓存与测试快照格式兼容。

### 桌面交付约定（用户确认：2026-11-21）
- 后续每次更新打包新版本后，须将对应的版本 ZIP 包同步复制一份到当前用户桌面（本机为 `D:\LNS\Desktop`），方便用户直接试用；`scripts/build-qt-exe.ps1` 已默认自动复制（无需额外参数）。

### 待做
- 由用户试用桌面版 ZIP（内含 `Pokemmo孵蛋助手.exe`）与安卓包并确认细节；用户明确同意前仍不推送、不发布、不建 Release。
- 版本号约定（用户 2026-12-01）：每次交付新包都要同时升电脑版和安卓版版本号，不再沿用旧号；文件名和窗口标题不带“Qt”“测试版”字样。电脑版改 `app.py` 的 `APP_VERSION`、`version_info.txt`、`README.md`、`DISTRIBUTION_README.txt`、`docs/releases/windows/DESKTOP_<版本>_NOTES.md` 与 `docs/releases/README.md`；安卓改 `android-app/app/build.gradle.kts` 的 `versionName`／`versionCode`、`android-app/README.md` 和 `docs/releases/android/ANDROID_<版本>_NOTES.md`。孵蛋规则号 `RULES_VERSION`（mobile_bridge.py，当前 0.2.43）只在旧路线必须作废时才改，改了手机上保存的路线会变成备忘。桌面交付：`Pokemmo孵蛋助手V<电脑版>.zip`（构建脚本自动复制）和 `Pokemmo孵蛋助手-安卓版V<安卓版>.zip`（内含同名 .apk，取自 `app/build/outputs/apk/debug/app-debug.apk`）。2026-12-07 起：电脑版 0.2.58，安卓 0.10.13（versionCode 31）。
- 平行五通（用户 2026-11-28：样式要同样有宝可梦感，且有人反馈部分步骤不够详细，后续会收集反馈让我改）。2026-12-05 已完成拆源文件＋生成脚本与像素风（见上方“已完成”）；剩下按用户收集的反馈补写步骤内容，改 `parallel-guide-src/phases/*.json` 后运行生成脚本。以下为当时的现状与计划：`assets/parallel-guide` 是 WebView2 内嵌的离线 HTML，内容全在压缩成一行的 `reader-data.js`（26 阶段、132 个详细步骤，动作说明中位数仅 33 字；72 步有地图标注、121 步有截图），`manifest.json` 记录每个文件 SHA-256，`parallel_guide.verify_guide_assets` 会校验。计划：先把内容拆成每阶段一个可读写的源文件并加生成脚本（重建 reader-data.js 与 manifest、检查图片与 ID），步骤 ID 保持不变以保留阅读进度；再按反馈逐步补写（目标、按序走法、必打对战、可跳过、获得道具/秘传、注意事项、截图/地图标注）；最后换成与软件一致的像素风 CSS（像素字体、红顶栏、青底、地区色、徽章进度）。

### 必须遵守的稳定性规则（用户电脑曾因测试进程卡死两次）
- 本机构建环境（2026-12-05 实测）：没有 PowerShell 7，`scripts/build-android.ps1`（`#requires -Version 7.0`）不能直接运行，改为在 `android-app` 里设 `JAVA_HOME=F:\Codex\.tools\temurin21\jdk-21.0.12.1+1`、`ANDROID_HOME=%LOCALAPPDATA%\Android\Sdk` 后执行 `.\gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug -PplannerBuildPython=<.runtime\python312\python.exe 绝对路径>`。PyCharm 自带的 JBR 缺 jlink，不能用来编译安卓。模拟器验证用 SDK 自带 AVD `DustLoop_API34`（x86_64），装 `-PisolatedDeviceTests=true` 构建的 `.devtest` 包，测完卸载；WebView 内容在 uiautomator 里没有文字节点，只能按坐标点击。之后要重新构建不带该参数的用户 APK。
- **所有 Qt/应用测试一律用 `scripts\qt_dev\run_limited.py` 包起来运行**（Job Object：单进程 1GB 内存、40 秒 CPU、超时强杀、低优先级）。示例：`.\.runtime\python312\python.exe scripts\qt_dev\run_limited.py --timeout 45 -- .\.runtime\python312\python.exe scripts\qt_dev\probe.py scripts\qt_dev\example_steps.py`。
- `scripts\qt_dev\probe.py`：离屏渲染（QT_QPA_PLATFORM=offscreen）、LOCALAPPDATA 指向临时沙盒、自动应答对话框、伪造窗口列表（不截到用户真实窗口标题），截图存 `%TEMP%\qt-probe`。不要用全屏截图。
- 加载了 PySide6 + OCR 栈后，**Python/DLL 正常退出会卡死并占满 CPU**；不要用 `os._exit` 或自然退出，统一在保存完成后调用 `qt_app.end_process()`（TerminateProcess）。
- ChildWindow 关闭时只隐藏+屏蔽信号，**不要设 WA_DeleteOnClose**：在 App 运行时删除带嵌套布局的弹窗会让 Qt 空转约 20 秒并无限申请内存。
- 在 closeEvent 里不能嵌套调用 close()，回调用 `QTimer.singleShot(0, ...)`（已实现）。
- 继承原 Tk 类做 Qt 宿主时：Qt 基类会按 MRO 协作调用 `__init__`，需在 MRO 中放 `_StopInit` 截断；与 QWidget 重名的方法（如 render、destroy）要显式指回原实现。
- 运行原 pytest 全量测试：`$env:PYTHONPATH="vendor-test;vendor"; .\.runtime\python312\python.exe -m pytest tests -q -p no:cacheprovider`（基线 811 项通过，约 9 分钟；2026-12-05 起 874 项，`test_particle_vision.py` 单文件需 `--cpu 850` 以上，约 6 分钟；Tk 用例偶发 `tcl_findLibrary`／找不到 tk.tcl，单独重跑即过）。整套放进一个 run_limited 进程会在约第 287 项碰到 1GB 内存上限（pytest 格式化报错时 MemoryError），要套 run_limited 就按测试文件逐个运行。本机禁止直接执行 .ps1，用 `powershell -NoProfile -ExecutionPolicy Bypass -File <脚本>`。

