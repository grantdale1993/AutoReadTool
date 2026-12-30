# 吸光度自动读取工具（Beckman AU5800）

面向 Beckman AU5800 全自动生化分析仪的辅助读取工具：自动操作仪器诊断读数界面（`Photometer Check`），按设定比色杯范围批量读取光度计数据，并通过 Bullzip PDF 打印机自动输出 PDF 数据报告（`4.1.pdf` / `4.2.pdf` / `4.3.pdf`），替代人工逐项点击读取、打印和整理数据。

> 本项目为个人开发的实验室辅助工具，非 Beckman Coulter 官方产品，与贝克曼库尔特公司无任何隶属或授权关系。Beckman、AU5800 为其各自权利人的商标。

## 功能

- **自动读取**：通过 `pywinauto` 驱动仪器诊断读数窗口，自动设置比色杯号、测量次数、检测单元（1号/2号单元）与 Inner/Outer 比色杯类型，点击读取并等待完成。
- **自动打印**：通过 `Bullzip.PdfSettings` COM 接口配置 PDF 打印机，无需人工干预输出 PDF 报告（同名文件自动合并，Inner/Outer 写入同一文件）。
- **四类检测项**
  - 杂散光（读取 1 个比色杯，输出 `4.1.pdf`）
  - 340nm读数(重铬酸钾)（连续 11 个比色杯，输出 `4.2.pdf`）
  - 480nm读数(橙黄G)（连续 11 个比色杯，输出 `4.2.pdf`）
  - 准确度（连续 2 个比色杯，输出 `4.3.pdf`）
- **圆盘范围提示**：比色杯编号按 1–204 首尾相接的圆盘处理，界面实时显示范围与数量；输入起始编号如 `5` 显示 `范围 5-15（共11个）`，输入 `200` 显示 `范围 200-204, 1-6（共11个）`，实际读取顺序同样超过 204 自动回到 1。
- **快捷键**：`F9` 开始、`F10` 暂停、`F11` 停止。
- **两套界面**
  - `main.py`：Windows 10/11 版（Flet 界面，64 位）。
  - `main_win7.py`：Windows 7 兼容版（tkinter 界面，可用 32 位 Python 打包，兼容 Win7/8/10/11）。

## 运行环境

| 项目 | 要求 |
| --- | --- |
| 系统 | Windows 7 SP1 / Windows 10 / Windows 11 |
| Python（源码运行） | WIN10 版建议 3.10+；WIN7 版必须使用 Python 3.8.x（最后一个支持 Win7 的版本） |
| 仪器软件 | Beckman AU5800 配套软件，运行时需处于 `Photometer Check` 诊断读数界面 |
| PDF 打印机 | [Bullzip PDF Printer](https://www.bullzip.com/products/pdf/info.php)（需事先安装） |
| PyInstaller（打包） | 5.13.2（6.x 不支持 Win7） |
| Inno Setup（编译安装程序） | 6.x |

## 快速开始

### 1. 安装依赖

```powershell
# Windows 10/11 版
pip install -r requirements.txt

# Windows 7 兼容版（32 位 Python 3.8）
pip install -r requirements_win7.txt
```

### 2. 运行

```powershell
# Windows 10/11 版
python main.py

# Windows 7 兼容版
python main_win7.py
```

### 3. 使用步骤

完整说明见仓库内 [使用说明.txt](使用说明.txt)。简要流程：

1. 打开 AU5800 诊断读数窗口（`Photometer Check`），保持不关闭、不最小化。
2. 启动工具，勾选需要执行的检测项，填写各自的比色杯起始编号（范围提示会实时显示）。
3. 点击「浏览」选择 PDF 输出目录。
4. 按 `F9` 或点击「开始(F9)」启动；运行中可按 `F10` 暂停、`F11` 停止。
5. 程序依次读取并打印：杂散光 → `4.1.pdf`，340nm / 480nm 读数 → `4.2.pdf`，准确度 → `4.3.pdf`。

> 注意：Bullzip 会把新打印内容合并到已存在的同名 PDF 中，重复检测前请先删除或移走旧的 `4.1.pdf`、`4.2.pdf`、`4.3.pdf`，或每次使用新的输出目录。

## 打包

仓库提供现成的打包脚本（脚本默认使用项目目录下的本地 Python 运行时，可按实际路径调整）：

```bat
REM Windows 10/11 版（flet pack）
build.bat

REM Windows 7 兼容版（PyInstaller 32 位）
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
├── main.py                    # Windows 10/11 版（Flet）
├── main_win7.py               # Windows 7 兼容版（tkinter）
├── requirements.txt           # WIN10 版依赖
├── requirements_win7.txt      # WIN7 版依赖
├── build.bat / build_win7.bat # 打包脚本
├── make_installer.bat         # 安装程序编译脚本
├── installer.iss              # WIN10 版 Inno Setup 脚本
├── installer_win7_x86.iss     # WIN7 版 Inno Setup 脚本
├── version_info_win7.txt      # exe 版本信息
├── make_promo_video.py        # 宣传视频生成脚本
├── app.ico                    # 应用图标
├── 使用说明.txt                # 使用说明书
└── LICENSE
```

## 免责声明

本工具仅用于实验室内部数据读取与报告整理，不修改仪器测量结果，不参与仪器校准判定。使用前请确认所属单位的信息安全与仪器操作规范；因使用本工具产生的任何数据或操作风险由使用者自行承担。

## License

[MIT](LICENSE) © 2026 Deng XingGuo
