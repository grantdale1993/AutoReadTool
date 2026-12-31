# 吸光度自动读取工具（Beckman AU5800）WIN7 兼容版

面向 Beckman AU5800 全自动生化分析仪的辅助工具：自动操作仪器诊断读数界面（`Photometer Check`），按设定比色杯范围批量读取光度计数据，通过 Bullzip PDF 打印机输出 PDF 报告（`4.1.pdf` / `4.2.pdf` / `4.3.pdf`），并在打印完成后自动解析 PDF 判定检测项目是否通过。

> 本项目为个人开发的实验室辅助工具，非 Beckman Coulter 官方产品，与贝克曼库尔特公司无任何隶属或授权关系。Beckman、AU5800 为其各自权利人的商标。

## 功能

- **自动读取**：通过 `pywinauto` 驱动仪器诊断读数窗口，自动设置比色杯号、测量次数、检测单元（1~4 号单元）与 Inner/Outer 比色杯类型，点击读取并等待完成。
- **自动打印**：通过 `Bullzip.PdfSettings` COM 接口配置 PDF 打印机，无需人工干预输出 PDF 报告（同名文件自动合并，Inner/Outer 写入同一文件）。
- **四类检测项**
  - 杂散光（读取 1 个比色杯，输出 `4.1.pdf`）
  - 340nm读数(重铬酸钾)（连续 11 个比色杯，输出 `4.2.pdf`）
  - 480nm读数(橙黄G)（连续 11 个比色杯，输出 `4.2.pdf`）
  - 准确度（连续 2 个比色杯，输出 `4.3.pdf`）
- **PDF 自动分析判定**
  - 检测完成后自动解析 PDF 并弹窗显示每个单元内圈/外圈的判定结果（支持 1~4 个单元）。
  - 空白扣除：按“单元 + 内/外圈 + 比色杯号”匹配 `photocal.pdf` 空白值。
  - 杂散光：OD ≥ 2.3；线性：40%~100% 共 7 点 |偏倚| < 5%（通过时显示“内圈/外圈线性通过”，不通过时列出不通过的点及偏倚）；准确度：误差在 ±0.025 / ±0.07 内。
  - 准确度靶值默认预填 标准物质1-1 = `0.494`、标准物质1-2 = `0.989`，可在界面修改。
  - 支持单独点击「分析」按钮重新分析当前批次；支持分步打印（如先打印杂散光、再打印准确度）后合并分析。
  - 兼容仪器常见的两种 PDF 打印排版（紧凑/空格分隔、带/不带 `UnitNo.`、单/多单元 `photocal.pdf`）。
- **圆盘范围提示**：比色杯编号按 1–204 首尾相接的圆盘处理，界面实时显示范围与数量；输入起始编号如 `5` 显示 `范围 5-15（共11个）`，输入 `200` 显示 `范围 200-204, 1-6（共11个）`，实际读取顺序同样超过 204 自动回到 1。
- **批次文件夹**：每轮检测自动在保存路径下新建时间戳文件夹，复制 `photocal.pdf` 并输出 PDF 与 `run_info.json` 打印记录，避免与历史数据混淆。
- **快捷键**：`F9` 开始、`F10` 暂停、`F11` 停止。
- **界面**：`main_win7.py`，tkinter 界面（32 位打包），兼容 Windows 7 / 8 / 10 / 11。

## 运行环境

| 项目 | 要求 |
| --- | --- |
| 系统 | Windows 7 SP1 / Windows 8 / Windows 10 / Windows 11（32 位、64 位均可） |
| Python（源码运行 / 打包） | Python 3.8.x（32 位，最后一个支持 Win7 的版本） |
| 仪器软件 | Beckman AU5800 配套软件，运行时需处于 `Photometer Check` 诊断读数界面 |
| PDF 打印机 | [Bullzip PDF Printer](https://www.bullzip.com/products/pdf/info.php)（需事先安装） |
| PyInstaller（打包） | 5.13.2（6.x 不支持 Win7） |
| Inno Setup（编译安装程序） | 6.x |

## 快速开始

### 1. 安装依赖

```powershell
pip install -r requirements_win7.txt
```

### 2. 运行

```powershell
python main_win7.py
```

### 3. 使用步骤

完整说明见仓库内 [使用说明.txt](使用说明.txt)。简要流程：

1. 打开 AU5800 诊断读数窗口（`Photometer Check`），保持不关闭、不最小化。
2. 启动工具，勾选需要执行的检测项，填写各自的比色杯起始编号（范围提示会实时显示）。
3. 点击「浏览」选择 PDF 输出保存目录；确认空白 PDF（`photocal.pdf`）已自动识别或手动选择。
4. 如勾选准确度，核对靶值（默认 1-1=0.494、1-2=0.989）。
5. 按 `F9` 或点击「开始(F9)」启动；运行中可按 `F10` 暂停、`F11` 停止。
6. 程序在新建批次文件夹中输出 `4.1.pdf`、`4.2.pdf`、`4.3.pdf` 与 `photocal.pdf`，完成后自动分析并弹出结果窗口。
7. 如只需重新判定或分步打印后合并判定，点击「分析」即可。

> 说明：每轮检测会自动新建批次文件夹，不会与旧批次混合；但同一批次内分步打印时，重复打印同一项目仍会追加到已有 PDF。分析所需的 `photocal.pdf` 会自动复制到批次文件夹。

## 分析判定规则

| 项目 | 判定依据 | 通过标准 |
| --- | --- | --- |
| 杂散光 | 340nm OD = 实测均值 − 对应单元/杯型/杯号空白 | ≥ 2.3 |
| 线性（340nm / 480nm） | 前 4 点（0%~30%）拟合直线，计算 40%~100% 共 7 点相对偏倚 | 每点 \|偏倚\| < 5% |
| 准确度（标物1-1 / 1-2） | 误差 = OD − 界面录入靶值 | ±0.025 / ±0.07 |

- 结果按“单元 → 检测项目 → 内圈/外圈”分行显示，标题汇总“全部通过”或“N 项不通过”。
- 线性通过时仅显示“内圈线性通过”/“外圈线性通过”；不通过时列出所有不通过的点及偏倚。
- 数据缺页、单元不匹配或数值自检异常时直接报错，不会误判为通过。

## 打包

仓库提供现成的打包脚本（脚本默认使用项目目录下的本地 Python 3.8 32 位运行时 `.python38_x86`，可按实际路径调整）：

```bat
REM 打包主程序（PyInstaller 32 位，自动包含 pdfplumber/pdfminer）
build_win7.bat

REM 编译安装程序（Inno Setup，需先安装 Inno Setup 6）
make_installer.bat
```

**关于安装程序中的 Bullzip 组件**：`installer_win7_x86.iss` 引用了 `pdfprinter/` 目录下的 Bullzip PDF Printer、Ghostscript Lite 与 Xpdf 安装包。因第三方许可限制，本仓库 **不包含** 这些二进制文件。若需自行编译安装程序，请先在本目录创建 `pdfprinter\` 并放入以下文件：

- `Setup_BullzipPDFPrinter_2026_1_0_3002.exe`（Bullzip PDF Printer 安装包）
- `gslite.exe`（Ghostscript Lite，Bullzip 安装包附带）
- `xpdfsetup.exe`（Xpdf Lite，Bullzip 安装包附带）

或直接使用 Release 中已集成上述组件的安装程序。

## 已打包版本下载

请前往本仓库的 [Releases](../../releases) 页面下载：

- `AutoReadTool_win7_x86_Setup.exe`：Windows 7/8/10/11 通用安装程序（32 位程序，已内置 Bullzip PDF Printer 安装组件）
- `AutoReadTool_win7_x86.exe`：免安装单文件版本

## 目录结构

```text
.
├── main_win7.py               # 主程序（tkinter 界面，Win7 兼容）
├── au5800_analysis.py         # PDF 解析与检测结果判定模块
├── requirements_win7.txt      # 运行与打包依赖
├── build_win7.bat             # 主程序打包脚本
├── make_installer.bat         # 安装程序编译脚本
├── installer_win7_x86.iss     # Inno Setup 安装脚本
├── version_info_win7.txt      # exe 版本信息
├── app.ico                    # 应用图标
├── 使用说明.txt                # 使用说明书
└── LICENSE
```

## 免责声明

本工具仅用于实验室内部数据读取、报告整理与结果辅助判定，不修仪器测量结果，不替代人工审核。使用前请确认所属单位的信息安全与仪器操作规范；因使用本工具产生的任何数据或操作风险由使用者自行承担。

## License

[MIT](LICENSE) © 2026 Deng XingGuo
