# PokeMMO 孵蛋助手

Windows 只读 OCR、素材库存与孵蛋规划工具，同时提供原生 Android APK。两端复用 Python 规划器；不控制游戏、不自动购买、不自动孵蛋。

| 平台 | 当前版本 | 功能 |
| --- | --- | --- |
| Windows | **0.2.60** | OCR、库存、规划与执行、市场行情、资料、平行五通攻略 |
| Android | **0.10.15** | 实时浮窗 / 截图 / 录屏采集、库存、规划与执行、费用与补购设置、资料、平行五通攻略 |

下载见 [GitHub Releases](https://github.com/Cruozz/pokemmo-breeder-helper/releases)。APK 文件名包含 Android 版本；Windows 标签和 APK 版本分别维护。Android 需要 Android 8.0+，支持 arm64-v8a / x86_64。覆盖安装保留数据，请勿为升级卸载应用。

手机采集操作见 [手机库存采集与 JSON 互通](docs/mobile-capture.md)：浮窗选择账号与仓位，展开确认入库或最小化自动入库；库存可导出电脑通用 JSON。

## 本次更新

- 0.2.60 / 安卓 0.10.15：库存和补购分别设置最低 V 数。例如库存选 2V、补购选不限，已有的 1V 不参与常规配对，缺材料时仍可建议买 1V。
- 「转母可用低一档百变怪」默认关闭。开启后，2V～6V 公体可用少一个 V 的匹配百变怪锁母。公体带护腕，若还要锁性格，百变怪须是目标性格并带不变之石。

- 0.2.59 / 安卓 0.10.14：平行五通总览可直达满金地道、冰之通道和西尔佛公司。点楼层看走法，点图看全层。冰之通道 B1F 只把②推入上方的洞，再从④上方跳下。原有勾选和阅读位置保留。

- 0.2.58 / 安卓 0.10.13：解除双端孵蛋路线规划对精灵实时行情挂牌的强绑定，库存不足时直接按孵蛋规则与“补购最高 V 数”给出待采购补购方案，不再因第三方精灵行情停更或断网而规划失败；同步适配 `tool.lzpoke.com` 新版拆分行情接口与日 K 历史数据，恢复电脑端「市场行情」刷新与不变之石实时道具挂牌自动报价。
- 0.2.57 / 安卓 0.10.12：安卓新增「资料」页（精灵图鉴、群怪分布、努力值纯点，带游戏时钟与“现在可遇／现在遇不到”标注）和「平行五通」攻略页，与电脑端使用同一份离线资料和攻略，阅读进度保存在手机上。平行五通换成与软件一致的 GBA 像素风；685 张配图改为 WebP（约 45 MB → 17 MB），步骤编号不变，已勾选的进度保留。攻略内容拆成可编辑的 `parallel-guide-src/`，由 `scripts/build_parallel_guide.py` 生成并校验。
- 路线导图更好拖：按住左键在任意位置（包括卡片上）拖动即可平移，单击仍看详情、勾选核销；滚轮上下滚动、Shift+滚轮左右，Ctrl+滚轮缩放（最大 200%），放大后金字塔和横向树底部的精灵都能拖到眼前。
- “路线”区固定为一屏高：页面滚到路线处，导图或文字步骤连同滚动条完整显示；滚轮先把路线区滚进屏幕，再滚动路线本身，到头后继续滚动页面。修复上方表单和说明较长时文字步骤被挤得看不见的问题。
- 重绘提速：路线文字改用轻量绘制，缩放一步约快 4 倍，页面滚动时的重绘也更快。
- 0.2.56：资料页顶部显示当前游戏时间、时段和季节（按服务器 UTC 时间推算，现实 1 小时＝游戏 4 小时，季节按月轮换），以及距下个时段还有多久；群怪分布、精灵图鉴野外分布和努力值纯点的卡片标出“现在可遇／现在遇不到”，遇不到的变灰并写明哪个时段或季节才有，小方格里红框是当前季节和时段。
- 0.2.55：修复 0.2.54 规划页出现大片空白、按钮行被拉开的问题；文字步骤每次切换都重新排版，万一绘制出错会直接显示错误并写入本机 `ui-errors.log`。
- 详见 [Windows 0.2.60](docs/releases/windows/DESKTOP_0260_NOTES.md)、[Android 0.10.15](docs/releases/android/ANDROID_0115_NOTES.md)、[Windows 0.2.59](docs/releases/windows/DESKTOP_0259_NOTES.md)、[Android 0.10.14](docs/releases/android/ANDROID_0114_NOTES.md)、[Windows 0.2.58](docs/releases/windows/DESKTOP_0258_NOTES.md)、[Android 0.10.13](docs/releases/android/ANDROID_0113_NOTES.md)、[Windows 0.2.57](docs/releases/windows/DESKTOP_0257_NOTES.md)、[Android 0.10.12](docs/releases/android/ANDROID_0112_NOTES.md)、[Windows 0.2.56](docs/releases/windows/DESKTOP_0256_NOTES.md) 与 [Windows 0.2.55](docs/releases/windows/DESKTOP_0255_NOTES.md)；孵蛋规则保持 0.2.43。

### 本地名字词典

完整名字直接确认，已核对误字自动纠正；不确定名字保留原文并给出最多 5 个候选。词典索引预先整理，重复结果使用有容量限制的缓存，无需新增识别模型。例如“拉＋恶冰”提示狃拉、玛狃拉，由用户选择完整名字。

### 右下角粒子识别（Windows 0.2.44 起）

- 修复粒子误判与漏识别：只匹配精灵详情立绘区右下角、与等级名字同行的粒子图标槽。使用面板边界和文字大小定位，排除精灵模型、背景动画、性别符号和相邻面板。
- 粒子匹配增加完整轮廓、透明背景、尺寸与候选差距校验；不再把弱匹配自动标成“带粒子”。看不清时可在录入／编辑中手动选择。
- 历史误标记录可在库存编辑中取消“带粒子”。

### 粒子与时装功能

- 粒子目录包含 40 种普通粒子和 2 种特殊身份图标，中英文名与原图见[粒子对照表](docs/particles.md)。Windows / Android 自动填写面板可见粒子，其他粒子由用户主动多选补齐。
- 规划新增指定粒子、无视粒子、同种限一次；默认保护稀有素材。严格模式按双亲全部粒子检查重复，低 V 粒子可先接入素材支线。
- 录入和库存编辑可手动标记时装；时装成品保留同一后代母系至成品，支持百变怪转母，X 位 31 保护仅在时装目标中关闭。路线、JSON 和续算保存全部约束。
- 手机名字 / IV 区域各提供有限重读；稳定详情反复识别不完整时转待审核，保存原图与仓位，不直接成为已确认库存。录入表单采用懒加载布局，编辑期间暂停后台采集处理。
- 共用规则升级到 0.2.43。安卓旧规则路线保留为备忘，已完成子代继续保留，请按新规则生成并启用路线。

## 开发

需要 Python 3.12（Windows OCR 支持 3.10–3.12）。Android 另外需要 JDK 21、Android SDK 36 和 ADB。

```powershell
$python312 = 'C:\Path\to\Python312\python.exe'
./setup.ps1 -Python $python312
$env:PYTHONPATH = "$PWD/vendor"
& $python312 -m pip install --target vendor pytest
& $python312 scripts/test-python.py
```

测试入口会执行全部测试，桌面 Tk 界面用例分别使用新进程，避免重复创建解释器及临时环境设置互相干扰；失败不会自动重试或忽略。逐组结果在 .runtime/test-results/。

Windows 启动与打包：

```powershell
./scripts/build-parallel-guide-host.ps1
& $python312 app.py
./release.ps1 -Python 'C:\Path\to\Python312\python.exe'
```

Android 构建和可选设备测试见 [Android 开发说明](android-app/README.md)。

```powershell
./scripts/build-android.ps1 -Python 'C:\Path\to\Python312\python.exe'
```

## 目录

| 路径 | 用途 |
| --- | --- |
| 根目录 Python 模块 | Windows UI 与两端共享的孵蛋规则 |
| android-app/ | Kotlin / Compose 界面与 Python JSON 桥接 |
| android-app/planner-modules.txt | APK 共享模块清单 |
| tests/ | 共享规则、桌面与移动桥接回归 |
| data/、assets/ | 离线参考数据与界面资源 |
| scripts/ | 数据维护和构建入口 |
| docs/ | 使用、维护及发布记录 |

## 协作与发布

GitHub Actions 在 main 推送及 PR 时执行 Python 回归、Android 单元测试、lint 和 APK 构建。保持 main 可构建；一次提交聚焦一组关联改动，提交前运行 Python 回归、Android 单元测试、lint 和 git diff --check；设备测试使用隔离测试包，按当前任务约定选择模拟器或真机。Windows 与 Android 分别使用版本号，孵蛋规则版本随共享规则同步。更换规则后旧路线暂停核销，库存和已完成结果继续保留，可按原目标重算。

发布步骤及持续约定见 [AGENTS.md](AGENTS.md)。每批修改同时验证 Windows 实际 EXE 和 APK；GitHub 发布使用新标签，不覆盖旧资产。源码中不提交库存、账号、签名密钥或构建目录。

### 实时采集与提前性格

- 安卓“实时浮窗 / 截图 / 录屏采集库存”支持屏幕共享授权后边浏览游戏边采集。浮窗可拖动、收起、暂停、定位识别范围，位置设置支持用户名、仓库号、格位、每仓格数和自动模式。
- 自动模式在完整六项 IV 的画面稳定后保存待核对素材；格位依序增加，满仓进入下一仓。跳格请更新位置；相同名字与 IV 无法仅靠画面可靠区分，手动“下一只”可明确追加另一只。完成后结束采集并核对入库。
- 做 5V / 4V / 3V 时，从 4V / 3V / 2V 的未锁性格步骤提供可选“提前爆出目标性格”，公母均可。实际孵完再登记，父母核销与子代保存后按原目标生成新建议，确认后启用。

提前爆性格后，4V 母固执配 5V 公锁性格；4V 公固执则先把现有母体升到 5V，再由这只公素材携带不变之石收尾。3V、4V 目标使用相同规则。
