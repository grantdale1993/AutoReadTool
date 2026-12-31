# -*- coding: utf-8 -*-
"""
吸光度自动读取工具 - Windows 7 兼容版（tkinter UI）
与原 main.py 的核心逻辑完全一致，仅将 Flet 界面替换为 tkinter。
依赖：pynput、pywin32(win32com)、pywinauto —— 均为 Python 3.8 + Win7 兼容。
"""
import threading
import time
import traceback
import tempfile
import sys
import shutil
import json

# 关键：必须在导入 pywinauto 之前指定 STA COM 线程模型。
# pywinauto 默认用 MTA，会导致 tkinter.filedialog.askdirectory 卡死（pywinauto issue #517）。
sys.coinit_flags = 2  # COINIT_APARTMENTTHREADED

from pynput import keyboard as pynput_keyboard
import win32com.client
import pywinauto.application as app
from pywinauto.controls import win32_controls
import os
import queue
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import au5800_analysis as au_analysis

# ========== 全局控制标志 ==========
running = False          # 是否继续运行（False 表示完全终止）
paused = True            # 初始为暂停状态，等待 F9 开始
pause_event = threading.Event()
pause_event.clear()
worker_thread = None     # 工作线程引用

# ========== UI 引用（tkinter Variable，线程安全读取） ==========
root = None
status_var = None
directory_var = None
dark_count_checkbox_var = None
nm340_checkbox_var = None
nm480_checkbox_var = None
accuracy_checkbox_var = None
dark_count_cuvette_var = None
nm340_cuvette_var = None
nm480_cuvette_var = None
accuracy_cuvette_var = None
accuracy_target1_var = None
accuracy_target2_var = None
photocal_var = None
run_dir_var = None
paused_button_ref = None

# UI 更新队列（tkinter 非线程安全，跨线程更新统一走队列 + 主线程轮询）
ui_queue = queue.Queue()


# ========== 调试日志（写到桌面 AutoReadTool_win7_debug.log） ==========
def _get_desktop_dir():
    """获取桌面目录（兼容中文/英文系统），失败则回退到临时目录"""
    try:
        import ctypes
        from ctypes import wintypes
        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        ctypes.windll.shell32.SHGetFolderPathW(None, 0, None, 0, buf)
        return buf.value
    except Exception:
        return tempfile.gettempdir()


LOG_FILE = os.path.join(_get_desktop_dir(), "AutoReadTool_win7_debug.log")


def debug_log(msg):
    """写调试日志（追加模式，线程安全）"""
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write("[{}] {}\n".format(time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def _init_log():
    """每次程序启动时清空旧日志"""
    try:
        with open(LOG_FILE, "w", encoding="utf-8") as f:
            f.write("[{}] === AutoReadTool_win7 调试日志 ===\n".format(time.strftime("%Y-%m-%d %H:%M:%S")))
    except Exception:
        pass


_init_log()

pdf_output_path = r"C:\Users\Administrator\Desktop"
darkcount_output_path = os.path.join(pdf_output_path, "4.1.pdf")
line_output_path = os.path.join(pdf_output_path, "4.2.pdf")
accuracy_output_path = os.path.join(pdf_output_path, "4.3.pdf")
photocal_path = ""              # 空白 PDF(photocal.pdf) 路径，开始检测时复制到批次目录
current_run_dir = ""            # 当前批次文件夹
current_enabled = {}            # 本次启用的检测项
current_targets = (None, None)  # 准确度靶值（标物1-1，标物1-2）
analyzing = False               # 是否正在分析结果


# ========== 线程安全的 UI 调度 ==========
def schedule_ui(func):
    """把 UI 操作放入队列，由主线程执行（可从任意线程调用）"""
    ui_queue.put(func)


def process_ui_queue():
    """主线程轮询队列，执行排队的 UI 操作"""
    try:
        while True:
            func = ui_queue.get_nowait()
            func()
    except queue.Empty:
        pass
    root.after(50, process_ui_queue)


# ========== 提示框 ==========
def show_warning(error_msg):
    """线程安全的错误提示框"""
    def _show():
        messagebox.showerror("错误", error_msg)
    schedule_ui(_show)


# ========== 更新状态 ==========
def update_status(text):
    """线程安全的状态文本更新"""
    def _update():
        status_var.set(text)
    schedule_ui(_update)


# ========== 输入校验 ==========
def validate_cuvette_input(value_str, field_name):
    """验证比色杯编号输入"""
    if not value_str or not value_str.strip():
        show_warning("请输入{}的比色杯编号".format(field_name))
        return False, None
    try:
        cuv_value = int(value_str.strip())
    except ValueError:
        show_warning("{}比色杯编号必须是数字".format(field_name))
        return False, None
    if cuv_value > 204:
        show_warning("{}比色杯编号必须小于205".format(field_name))
        return False, None
    return True, cuv_value


# ========== 开始测试（鼠标点击或 F9 触发） ==========
def start_test():
    """启动测试（可由按钮点击或 F9 键触发）"""
    global paused, worker_thread, running, current_enabled, current_targets
    if analyzing:
        show_warning("正在分析结果，请稍候")
        return
    # 至少勾选一项
    any_checked = any(v and v.get() for v in (
        dark_count_checkbox_var, nm340_checkbox_var, nm480_checkbox_var, accuracy_checkbox_var))
    if not any_checked:
        show_warning("请至少勾选一项检测项目")
        return

    # 判断是否选中，输入是否合格
    if dark_count_checkbox_var and dark_count_checkbox_var.get():
        valid, _ = validate_cuvette_input(dark_count_cuvette_var.get(), "杂散光")
        if not valid:
            return

    if nm340_checkbox_var and nm340_checkbox_var.get():
        valid, _ = validate_cuvette_input(nm340_cuvette_var.get(), "340nm读数(重铬酸钾)")
        if not valid:
            return

    if nm480_checkbox_var and nm480_checkbox_var.get():
        valid, _ = validate_cuvette_input(nm480_cuvette_var.get(), "480nm读数(橙黄G)")
        if not valid:
            return

    acc_t1 = acc_t2 = None
    if accuracy_checkbox_var and accuracy_checkbox_var.get():
        valid, _ = validate_cuvette_input(accuracy_cuvette_var.get(), "准确度")
        if not valid:
            return
        try:
            acc_t1 = float(accuracy_target1_var.get().strip())
            acc_t2 = float(accuracy_target2_var.get().strip())
        except Exception:
            show_warning("请填写准确度靶值（标准物质1-1、标准物质1-2，必须是数字）")
            return

    if not photocal_path or not os.path.exists(photocal_path):
        show_warning("请先选择空白 PDF（photocal.pdf）文件")
        return

    current_enabled = {
        "stray": bool(dark_count_checkbox_var and dark_count_checkbox_var.get()),
        "line340": bool(nm340_checkbox_var and nm340_checkbox_var.get()),
        "line480": bool(nm480_checkbox_var and nm480_checkbox_var.get()),
        "accuracy": bool(accuracy_checkbox_var and accuracy_checkbox_var.get()),
    }
    current_targets = (acc_t1, acc_t2)

    # 如果程序已终止，重置标志，保证点了停止再点开始可以重新运行
    if not running:
        running = True
        paused = True
    if paused:
        paused = False
        pause_event.set()
        update_status("状态: 运行中")

        # 如果工作线程未启动或已结束，则新建本轮批次文件夹并启动新线程
        if worker_thread is None or not worker_thread.is_alive():
            prepare_run_folder(
                current_enabled,
                targets=current_targets if current_enabled.get("accuracy") else None)
            worker_thread = threading.Thread(target=test_worker, daemon=True)
            worker_thread.start()


# ========== 暂停测试 ==========
def pause_test():
    global paused
    if running:
        if not paused:
            paused = True
            pause_event.clear()
            if paused_button_ref:
                paused_button_ref.config(text="继续(F10)")
            update_status("状态: 已暂停")
        else:
            paused = False
            pause_event.set()
            if paused_button_ref:
                paused_button_ref.config(text="暂停(F10)")
            update_status("状态: 运行中")


# ========== 停止测试 ==========
def stop_test():
    """停止测试"""
    global running, paused
    running = False
    paused = False
    pause_event.set()  # 唤醒线程以便退出
    update_status("状态: 已终止")


# ========== 键盘监听回调 ==========
def on_press(key):
    global paused
    try:
        if key == pynput_keyboard.Key.f9:
            start_test()
        elif key == pynput_keyboard.Key.f10:
            pause_test()
        elif key == pynput_keyboard.Key.f11:
            stop_test()
    except AttributeError:
        pass


# ========== ComboBox 选择封装（绕开 UIA 子项枚举） ==========
def select_combo_item(combo, item):
    """可靠地选择 ComboBox 项。

    优先用 Win32 原生消息（CB_SETCURSEL）选择，绕开 UIA 的 ListItem 子项枚举。
    原因：32 位环境（comtypes 1.4.12）在 Win10 上通过 UIA 枚举 ComboBox 子项
    可能失败，导致 combo.select() 抛 "item ... not found"。
    """
    try:
        hwnd = combo.handle
    except Exception:
        hwnd = 0
    if hwnd:
        try:
            win32_controls.ComboBoxWrapper(hwnd).select(item)
            return
        except Exception:
            pass
    combo.select(item)


# ========== 测试工作线程（与原版完全一致，仅引用读取方式不同） ==========
def test_worker():
    global running, paused, analyzing
    try:
        userif = app.Application(backend="uia").connect(title_re="UserIF")
        dlg = userif.window(title_re="UserIF")
        start_window = dlg.child_window(title_re="开始", control_type="Window")
        combo = dlg.child_window(auto_id="comboBox1CMB", control_type="ComboBox")
        buttom_print = dlg.child_window(auto_id="printBTN", control_type="Button")

        # 单元数量检测
        def check_unit_num():
            unit_num = [1]
            debug_log("check_unit_num 开始，unit1 默认加入")
            try:
                for num in range(2, 5):
                    unit_btn = dlg.child_window(auto_id="unit{}BTN".format(num), control_type="RadioButton")
                    if not unit_btn.exists(timeout=1):
                        debug_log("  unit{}BTN 不存在，认定没有更多单元".format(num))
                        break
                    enabled = unit_btn.is_enabled()
                    visible = unit_btn.is_visible()
                    debug_log("  unit{}BTN: enabled={}, visible={}".format(num, enabled, visible))
                    if enabled and visible:
                        unit_num.append(num)
                    else:
                        debug_log("  unit{}BTN 不满足条件，停止检查".format(num))
                        break
            except Exception as e:
                debug_log("  check_unit_num 检查异常: {}（当前 unit_num={}）".format(e, unit_num))
            debug_log("check_unit_num 识别结果: {}".format(unit_num))
            return unit_num

        def read_result(cuvette_num):
            debug_log("read_result 读取比色杯编号: {}".format(cuvette_num))
            edit = dlg.child_window(auto_id="editBox1TXT", control_type="Edit")
            # 等待输入框就绪：第二次循环时窗口可能还在刷新，直接 set_edit_text 会找不到对象
            edit.wait('enabled', timeout=10)
            time.sleep(0.3)
            edit.set_edit_text(str(cuvette_num))
            debug_log("  已设置 editBox1TXT = {}".format(cuvette_num))
            ok_button = dlg.child_window(auto_id="okBTN", control_type="Button")
            ok_button.click()
            debug_log("  已点击 okBTN，等待读取完成...")
            ok_button.wait('enabled', timeout=50)
            debug_log("  比色杯 {} 读取完成".format(cuvette_num))

        def setting_printer(output_path):
            """配置 Bullzip PDF 打印机设置"""
            settings = win32com.client.Dispatch("Bullzip.PdfSettings")
            settings.SetValue("Output", output_path)
            # 关闭所有弹窗，实现无干预打印
            settings.SetValue("ShowSettings", "never")
            settings.SetValue("ShowPDF", "no")
            settings.SetValue("ShowProgress", "no")
            settings.SetValue("ShowProgressFinished", "no")
            settings.SetValue("SuppressErrors", "yes")
            settings.SetValue("ConfirmOverwrite", "no")
            settings.SetValue("PrinterName", "Bullzip PDF Printer")
            # 是否合并打印，是否覆盖文件
            settings.SetValue("MergeFile", output_path)
            settings.WriteSettings(True)
            time.sleep(0.5)

        def print_result(output_path):
            if buttom_print.is_enabled():
                pause_event.wait()
                setting_printer(output_path)
                combo.wait('enabled', timeout=5)
                select_combo_item(combo, "Inner")
                buttom_print.click()
                dlg.child_window(auto_id="commandBTN1", control_type="Button").click()
                combo.wait('enabled', timeout=5)
                select_combo_item(combo, "Outer")
                setting_printer(output_path)
                pause_event.wait()
                time.sleep(0.2)
                buttom_print.click()
                dlg.child_window(auto_id="commandBTN1", control_type="Button").click()
                time.sleep(0.5)

        run_units = None
        if dark_count_checkbox_var and dark_count_checkbox_var.get():
            if start_window.exists():
                units = check_unit_num()
                run_units = units
                _update_run_info(current_run_dir, units=units)
                times = dlg.child_window(auto_id="editBox2TXT", control_type="Edit")
                times.set_edit_text("3")
                pause_event.wait()
                start_num = int(dark_count_cuvette_var.get())
                read_result(start_num)
                for num in units:
                    if not running:
                        return
                    pause_event.wait()
                    try:
                        unit_btn = dlg.child_window(auto_id="unit{}BTN".format(num), control_type="RadioButton")
                        unit_btn.wait('enabled', timeout=1).click()
                    except Exception:
                        pass
                    print_result(darkcount_output_path)
            else:
                show_warning("未找到诊断读数窗口")
                stop_test()
                return

        if nm340_checkbox_var and nm340_checkbox_var.get():
            if start_window.exists():
                units = check_unit_num()
                run_units = units
                _update_run_info(current_run_dir, units=units)
                times = dlg.child_window(auto_id="editBox2TXT", control_type="Edit")
                times.set_edit_text("5")
                start_num = int(nm340_cuvette_var.get())
                for i in range(11):
                    if not running:
                        return
                    pause_event.wait()
                    read_result(start_num)
                    start_num = start_num + 1 if start_num < 204 else 1
                    for num in units:
                        if not running:
                            return
                        pause_event.wait()
                        try:
                            unit_btn = dlg.child_window(auto_id="unit{}BTN".format(num), control_type="RadioButton")
                            unit_btn.wait('enabled', timeout=1).click()
                        except Exception:
                            pass
                        print_result(line_output_path)
            else:
                show_warning("未找到诊断读数窗口")
                stop_test()
                return

        if nm480_checkbox_var and nm480_checkbox_var.get():
            if start_window.exists():
                units = check_unit_num()
                run_units = units
                _update_run_info(current_run_dir, units=units)
                times = dlg.child_window(auto_id="editBox2TXT", control_type="Edit")
                times.set_edit_text("5")
                start_num = int(nm480_cuvette_var.get())
                for i in range(11):
                    if not running:
                        return
                    pause_event.wait()
                    read_result(start_num)
                    start_num = start_num + 1 if start_num < 204 else 1
                    for num in units:
                        if not running:
                            return
                        pause_event.wait()
                        try:
                            unit_btn = dlg.child_window(auto_id="unit{}BTN".format(num), control_type="RadioButton")
                            unit_btn.wait('enabled', timeout=1).click()
                        except Exception:
                            pass
                        print_result(line_output_path)
            else:
                show_warning("未找到诊断读数窗口")
                stop_test()
                return

        if accuracy_checkbox_var and accuracy_checkbox_var.get():
            if start_window.exists():
                units = check_unit_num()
                run_units = units
                _update_run_info(current_run_dir, units=units)
                times = dlg.child_window(auto_id="editBox2TXT", control_type="Edit")
                times.set_edit_text("3")
                start_num = int(accuracy_cuvette_var.get())
                debug_log("准确度测试开始，起始比色杯: {}".format(start_num))
                for i in range(2):
                    debug_log("准确度第 {} 次循环，准备读取比色杯 {}".format(i + 1, start_num))
                    if not running:
                        return
                    pause_event.wait()
                    read_result(start_num)
                    start_num = start_num + 1 if start_num < 204 else 1
                    for num in units:
                        if not running:
                            return
                        pause_event.wait()
                        try:
                            unit_btn = dlg.child_window(auto_id="unit{}BTN".format(num), control_type="RadioButton")
                            unit_btn.wait('enabled', timeout=1).click()
                        except Exception:
                            pass
                        print_result(accuracy_output_path)
            else:
                show_warning("未找到诊断读数窗口")
                stop_test()
                return

        # 测试正常完成：重置运行状态并更新状态栏，然后自动分析 PDF 结果
        running = False
        paused = False
        pause_event.set()
        analyzing = True
        update_status("状态: 正在分析结果...")
        result = None
        err = None
        try:
            result = au_analysis.analyze_run(current_run_dir, current_enabled,
                                             run_units or [1], current_targets)
        except Exception as ae:
            err = str(ae)
            debug_log("分析失败: {}".format(ae))
            debug_log(traceback.format_exc())
        update_status("状态: 测试完成")
        if result is not None:
            debug_log("分析完成，通过={}，不通过项={}".format(result["passed"], result["fail_count"]))

            def _show_auto(r=result):
                global analyzing
                analyzing = False
                show_result_window(r)
            schedule_ui(_show_auto)
        else:
            analyzing = False
            show_warning("测试完成，但结果分析失败：{}".format(err))
    except Exception as e:
        error_msg = "未找到程序进程: {}".format(str(e))
        debug_log("=" * 60)
        debug_log("发生异常：{}".format(e))
        debug_log("完整堆栈：")
        debug_log(traceback.format_exc())
        debug_log("=" * 60)
        show_warning(error_msg)
        stop_test()


# ========== 启动键盘监听线程 ==========
def start_keyboard_listener():
    """在后台启动键盘监听"""
    with pynput_keyboard.Listener(on_press=on_press) as listener:
        listener.join()


# ========== 输出目录 / 空白PDF / 批次文件夹 ==========
def _set_photocal(path):
    """记录空白 PDF 路径并更新界面显示"""
    global photocal_path
    photocal_path = path or ""

    def _upd():
        if photocal_var is not None:
            if photocal_path:
                photocal_var.set("{}（{}）".format(os.path.basename(photocal_path),
                                                   os.path.dirname(photocal_path)))
            else:
                photocal_var.set("未选择")
    try:
        if threading.current_thread() is threading.main_thread():
            _upd()
        else:
            schedule_ui(_upd)
    except Exception:
        pass


def choose_directory():
    global pdf_output_path, darkcount_output_path, line_output_path, accuracy_output_path, current_run_dir
    selected = filedialog.askdirectory(initialdir=pdf_output_path)
    if selected:
        if os.path.abspath(selected) != os.path.abspath(pdf_output_path):
            current_run_dir = ""
            if run_dir_var is not None:
                run_dir_var.set("当前批次: -")
        directory_var.set(selected)
        pdf_output_path = selected
        darkcount_output_path = os.path.join(pdf_output_path, "4.1.pdf")
        line_output_path = os.path.join(pdf_output_path, "4.2.pdf")
        accuracy_output_path = os.path.join(pdf_output_path, "4.3.pdf")
        candidate = os.path.join(pdf_output_path, "photocal.pdf")
        if os.path.exists(candidate):
            _set_photocal(candidate)


def choose_photocal():
    """选择空白 PDF（photocal.pdf）"""
    init_dir = os.path.dirname(photocal_path) if photocal_path else pdf_output_path
    selected = filedialog.askopenfilename(
        title="选择空白 PDF（photocal.pdf）", initialdir=init_dir,
        filetypes=[("PDF 文件", "*.pdf"), ("所有文件", "*.*")])
    if selected:
        _set_photocal(selected)


def _read_run_info(run_dir):
    """读取批次打印记录（记录已打印的项目、单元数、准确度靶值）"""
    info = {"enabled": {}, "units": None, "targets": [None, None]}
    try:
        with open(os.path.join(run_dir, "run_info.json"), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            en = data.get("enabled") or {}
            for k in ("stray", "line340", "line480", "accuracy"):
                info["enabled"][k] = bool(en.get(k))
            u = data.get("units")
            if isinstance(u, list) and u:
                info["units"] = [int(x) for x in u]
            t = data.get("targets")
            if isinstance(t, list) and len(t) >= 2:
                info["targets"] = [t[0], t[1]]
    except Exception:
        pass
    return info


def _write_run_info(run_dir, info):
    try:
        with open(os.path.join(run_dir, "run_info.json"), "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=2)
    except Exception as e:
        debug_log("写入批次打印记录失败: {}".format(e))


def _update_run_info(run_dir, enabled=None, units=None, targets=None):
    """更新批次打印记录（分步打印时按项目累加）"""
    if not run_dir or not os.path.isdir(run_dir):
        return
    info = _read_run_info(run_dir)
    if enabled:
        for k in ("stray", "line340", "line480", "accuracy"):
            if enabled.get(k):
                info["enabled"][k] = True
    if units:
        info["units"] = [int(u) for u in units]
    if targets is not None:
        t = list(info.get("targets") or [None, None])
        for i in (0, 1):
            if i < len(targets) and targets[i] is not None:
                t[i] = float(targets[i])
        info["targets"] = t
    _write_run_info(run_dir, info)


def prepare_run_folder(enabled=None, targets=None):
    """准备输出目录：
    同一批次内分步打印（如先杂散光、再准确度）会沿用当前批次文件夹；
    若本次要打印的项目与当前批次已有 PDF 冲突，则视为新一轮，自动新建批次文件夹。"""
    global current_run_dir, darkcount_output_path, line_output_path, accuracy_output_path
    enabled = enabled or {}
    try:
        if not os.path.isdir(pdf_output_path):
            os.makedirs(pdf_output_path)
    except Exception:
        pass

    need_files = []
    if enabled.get("stray"):
        need_files.append("4.1.pdf")
    if enabled.get("line340") or enabled.get("line480"):
        need_files.append("4.2.pdf")
    if enabled.get("accuracy"):
        need_files.append("4.3.pdf")

    reuse = False
    if current_run_dir and os.path.isdir(current_run_dir):
        reuse = all(not os.path.exists(os.path.join(current_run_dir, fn)) for fn in need_files)

    if reuse:
        run_dir = current_run_dir
        debug_log("分步打印，沿用当前批次目录: {}".format(run_dir))
    else:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        run_dir = os.path.join(pdf_output_path, stamp)
        suffix = 1
        while os.path.exists(run_dir):
            run_dir = os.path.join(pdf_output_path, "{}_{}".format(stamp, suffix))
            suffix += 1
        os.makedirs(run_dir)
        current_run_dir = run_dir
        debug_log("新建批次目录: {}".format(run_dir))

    darkcount_output_path = os.path.join(run_dir, "4.1.pdf")
    line_output_path = os.path.join(run_dir, "4.2.pdf")
    accuracy_output_path = os.path.join(run_dir, "4.3.pdf")
    if photocal_path and os.path.exists(photocal_path):
        dst_photo = os.path.join(run_dir, "photocal.pdf")
        if not os.path.exists(dst_photo):
            try:
                shutil.copyfile(photocal_path, dst_photo)
            except Exception as e:
                debug_log("复制空白PDF到批次目录失败: {}".format(e))
    _update_run_info(run_dir, enabled=enabled or None, targets=targets)

    def _upd():
        if run_dir_var is not None:
            run_dir_var.set("当前批次: " + os.path.basename(run_dir))
    try:
        if threading.current_thread() is threading.main_thread():
            _upd()
        else:
            schedule_ui(_upd)
    except Exception:
        pass


# ========== 手动分析当前批次 ==========
def _pdf_page_count(path):
    try:
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            return len(pdf.pages)
    except Exception:
        return None


def _find_analyze_dir():
    """定位待分析的批次目录：优先当前批次，其次最新批次，最后保存路径根目录"""
    if current_run_dir and os.path.isdir(current_run_dir):
        candidates = [current_run_dir]
    else:
        candidates = []
        try:
            subs = [os.path.join(pdf_output_path, d) for d in os.listdir(pdf_output_path)
                    if os.path.isdir(os.path.join(pdf_output_path, d))]
        except Exception:
            subs = []
        subs.sort(key=lambda p: os.path.basename(p), reverse=True)
        candidates.extend(subs)
        candidates.append(pdf_output_path)
    for d in candidates:
        if any(os.path.exists(os.path.join(d, fn)) for fn in ("4.1.pdf", "4.2.pdf", "4.3.pdf")):
            return d
    return ""


def _enabled_from_info_and_files(run_dir, info):
    en = dict(info.get("enabled") or {})
    if os.path.exists(os.path.join(run_dir, "4.1.pdf")):
        en["stray"] = True
    if os.path.exists(os.path.join(run_dir, "4.3.pdf")):
        en["accuracy"] = True
    if os.path.exists(os.path.join(run_dir, "4.2.pdf")) and not (
            en.get("line340") or en.get("line480")):
        en["line340"] = True
        en["line480"] = True
    return {k: bool(en.get(k)) for k in ("stray", "line340", "line480", "accuracy")}


def _resolve_units(run_dir, enabled, info):
    """从批次记录取单元数；无记录时按 PDF 页数反推"""
    units = info.get("units")
    if units:
        return [int(u) for u in units]
    p1 = _pdf_page_count(os.path.join(run_dir, "4.1.pdf")) if enabled.get("stray") else None
    p3 = _pdf_page_count(os.path.join(run_dir, "4.3.pdf")) if enabled.get("accuracy") else None
    p2 = (_pdf_page_count(os.path.join(run_dir, "4.2.pdf"))
          if (enabled.get("line340") or enabled.get("line480")) else None)
    groups = (1 if enabled.get("line340") else 0) + (1 if enabled.get("line480") else 0)
    candidates = []
    for u in (1, 2, 3, 4):
        if p1 is not None and p1 != 2 * u:
            continue
        if p3 is not None and p3 != 4 * u:
            continue
        if p2 is not None and (groups <= 0 or p2 != 22 * u * groups):
            continue
        candidates.append(u)
    if len(candidates) == 1:
        # candidates 中是单元数量，还原为单元号列表 [1..n]
        return list(range(1, candidates[0] + 1))
    return None


def _get_ui_targets():
    try:
        t1 = float(accuracy_target1_var.get().strip())
        t2 = float(accuracy_target2_var.get().strip())
        return (t1, t2)
    except Exception:
        return None


def analyze_current():
    """手动分析当前批次已打印的 PDF（支持分步打印后合并分析）"""
    global analyzing
    if running:
        show_warning("检测仍在进行中，请等待检测完成后再分析")
        return
    if analyzing:
        show_warning("正在分析结果，请稍候")
        return
    run_dir = _find_analyze_dir()
    if not run_dir:
        show_warning("没有找到可分析的 PDF（4.1/4.2/4.3），请先打印或选择正确的保存路径")
        return
    info = _read_run_info(run_dir)
    enabled = _enabled_from_info_and_files(run_dir, info)
    if not any(enabled.values()):
        show_warning("当前批次没有可分析的 PDF（4.1/4.2/4.3）")
        return
    units = _resolve_units(run_dir, enabled, info)
    if not units:
        show_warning("无法确定批次单元数量（PDF 页数与打印记录不符），请检查 PDF 是否完整")
        return

    targets = None
    if enabled.get("accuracy"):
        targets = _get_ui_targets()
        if targets is None:
            stored = info.get("targets") or [None, None]
            if stored[0] is not None and stored[1] is not None:
                targets = (float(stored[0]), float(stored[1]))
            else:
                show_warning("请填写准确度靶值（标准物质1-1、标准物质1-2）后再分析")
                return

    photo_in_run = os.path.join(run_dir, "photocal.pdf")
    if not os.path.exists(photo_in_run):
        if photocal_path and os.path.exists(photocal_path):
            try:
                shutil.copyfile(photocal_path, photo_in_run)
            except Exception as e:
                show_warning("复制空白 PDF 到批次目录失败：{}".format(e))
                return
        else:
            show_warning("批次目录 {} 缺少 photocal.pdf，且未选择空白 PDF".format(run_dir))
            return

    analyzing = True
    update_status("状态: 正在分析结果...")
    debug_log("手动分析批次: {}，enabled={}，units={}，targets={}".format(
        run_dir, enabled, units, targets))

    def _worker():
        result = None
        err = None
        try:
            result = au_analysis.analyze_run(run_dir, enabled, units, targets)
        except Exception as e:
            err = str(e)
            debug_log("手动分析失败: {}".format(e))
            debug_log(traceback.format_exc())

        def _done():
            global analyzing
            analyzing = False
            if result is not None:
                debug_log("手动分析完成，通过={}，不通过项={}".format(
                    result["passed"], result["fail_count"]))
                update_status("状态: 分析完成")
                show_result_window(result)
            else:
                update_status("状态: 分析失败")
                show_warning("结果分析失败：{}".format(err))
        schedule_ui(_done)

    threading.Thread(target=_worker, daemon=True).start()


# ========== 分析结果窗口 ==========
def show_result_window(result):
    """显示每个单元内圈/外圈的通过情况"""
    win = tk.Toplevel(root)
    win.title("分析结果")
    win.resizable(False, False)
    try:
        win.iconbitmap(_resource_path("app.ico"))
    except Exception:
        pass

    rows = result["rows"]
    passed_all = result["passed"]
    fail_count = result["fail_count"]
    if passed_all:
        head_text, head_color = "全部通过", "#1a7f37"
    else:
        head_text, head_color = "{} 项不通过".format(fail_count), "#c62828"

    tk.Label(win, text=head_text, font=("Microsoft YaHei", 16, "bold"),
             fg=head_color).pack(pady=(12, 2))
    tk.Label(win, text="批次: {}".format(result.get("run_dir", "")),
             font=("Microsoft YaHei", 9), fg="gray").pack()

    try:
        import tkinter.font as tkfont
        _measure_font = tkfont.Font(family="Microsoft YaHei", size=9)
        measured_w = max([270] + [_measure_font.measure(str(r["measured"])) + 28 for r in rows])
    except Exception:
        measured_w = 420
    other_w = 60 + 165 + 55 + 170 + 65
    try:
        max_win_w = win.winfo_screenwidth() - 40
    except Exception:
        max_win_w = 1200
    need_hscroll = (other_w + measured_w + 40) > max_win_w
    if need_hscroll:
        measured_w = max(270, max_win_w - other_w - 40)

    frame = tk.Frame(win)
    frame.pack(padx=12, pady=8, fill="both", expand=True)
    columns = [("unit", "单元", 60), ("item", "检测项目", 165), ("side", "杯型", 55),
               ("measured", "实测值", measured_w), ("criteria", "判定标准", 170),
               ("verdict", "结论", 65)]
    tv = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings",
                      height=min(14, max(4, len(rows))))
    for cid, text, width in columns:
        tv.heading(cid, text=text)
        tv.column(cid, width=width, minwidth=width, anchor="center", stretch=False)
    tv.tag_configure("ok", foreground="#1a7f37")
    tv.tag_configure("ng", foreground="#c62828")
    scroll = ttk.Scrollbar(frame, orient="vertical", command=tv.yview)
    tv.configure(yscrollcommand=scroll.set)
    scroll.pack(side=tk.RIGHT, fill="y")
    if need_hscroll:
        hscroll = ttk.Scrollbar(frame, orient="horizontal", command=tv.xview)
        tv.configure(xscrollcommand=hscroll.set)
        hscroll.pack(side=tk.BOTTOM, fill="x")
    tv.pack(side=tk.LEFT, fill="both", expand=True)
    for r in rows:
        tv.insert("", "end", values=(
            "单元{}".format(r["unit"]), r["item"], r["side"], r["measured"],
            r["criteria"], "通过" if r["passed"] else "不通过"),
            tags=("ok" if r["passed"] else "ng",))

    tk.Button(win, text="关闭", command=win.destroy, width=12,
              font=("Microsoft YaHei", 11)).pack(pady=(0, 12))
    win.update_idletasks()
    try:
        x = root.winfo_rootx() + (root.winfo_width() - win.winfo_width()) // 2
        y = root.winfo_rooty() + (root.winfo_height() - win.winfo_height()) // 2
        win.geometry("+{}+{}".format(max(0, x), max(0, y)))
    except Exception:
        pass
    win.transient(root)
    win.lift()
    win.focus_force()


# ========== 打包资源路径 ==========
def _resource_path(relative):
    """获取打包资源路径（兼容 PyInstaller 打包后的 _MEIPASS 与源码运行）"""
    base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, relative)


# ========== tkinter 主函数 ==========
def main():
    global root, status_var, directory_var
    global dark_count_checkbox_var, nm340_checkbox_var, nm480_checkbox_var, accuracy_checkbox_var
    global dark_count_cuvette_var, nm340_cuvette_var, nm480_cuvette_var, accuracy_cuvette_var
    global accuracy_target1_var, accuracy_target2_var, photocal_var, run_dir_var
    global paused_button_ref

    root = tk.Tk()
    root.title("吸光度自动读取工具")
    root.resizable(False, False)
    root.geometry("700x610")

    # 设置窗口图标（与 win10 版一致，使用 app.ico）
    try:
        root.iconbitmap(_resource_path("app.ico"))
    except Exception:
        pass

    # 启动键盘监听线程
    keyboard_thread = threading.Thread(target=start_keyboard_listener, daemon=True)
    keyboard_thread.start()

    # 状态文本
    status_var = tk.StringVar(value="状态: 未启动")
    status_label = tk.Label(root, textvariable=status_var, font=("Microsoft YaHei", 16, "bold"))
    status_label.pack(pady=(20, 10))

    # 输出目录行
    directory_var = tk.StringVar(value=pdf_output_path)
    dir_frame = tk.Frame(root)
    dir_frame.pack(pady=(0, 10))
    tk.Label(dir_frame, text="保存路径:", font=("Microsoft YaHei", 10)).pack(side=tk.LEFT)
    dir_text = tk.Label(dir_frame, textvariable=directory_var, fg="blue", font=("Microsoft YaHei", 9))
    dir_text.pack(side=tk.LEFT, padx=(5, 10))
    tk.Button(dir_frame, text="浏览", command=choose_directory, width=8).pack(side=tk.LEFT)

    # 当前批次目录
    run_dir_var = tk.StringVar(value="当前批次: -")
    tk.Label(root, textvariable=run_dir_var, font=("Microsoft YaHei", 9), fg="gray").pack(
        pady=(0, 2))

    # 空白 PDF（photocal.pdf）
    photocal_var = tk.StringVar(value="未选择")
    photo_frame = tk.Frame(root)
    photo_frame.pack(pady=(4, 0))
    tk.Label(photo_frame, text="空白PDF:", font=("Microsoft YaHei", 10)).pack(side=tk.LEFT)
    tk.Label(photo_frame, textvariable=photocal_var, fg="blue", width=34, anchor="w",
             font=("Microsoft YaHei", 9)).pack(side=tk.LEFT, padx=(5, 6))
    tk.Button(photo_frame, text="选择", command=choose_photocal, width=6).pack(side=tk.LEFT)
    _candidate = os.path.join(pdf_output_path, "photocal.pdf")
    if os.path.exists(_candidate):
        _set_photocal(_candidate)

    # 数字输入校验（只允许数字）
    def _validate_number(P):
        return P == "" or P.isdigit()

    vcmd = (root.register(_validate_number), '%P')

    # 复选框变量
    dark_count_checkbox_var = tk.BooleanVar(value=True)
    nm340_checkbox_var = tk.BooleanVar(value=True)
    nm480_checkbox_var = tk.BooleanVar(value=True)
    accuracy_checkbox_var = tk.BooleanVar(value=True)

    # 输入框变量
    dark_count_cuvette_var = tk.StringVar()
    nm340_cuvette_var = tk.StringVar()
    nm480_cuvette_var = tk.StringVar()
    accuracy_cuvette_var = tk.StringVar()

    # 中间：4 行（复选框 + 输入框 + 读数范围）
    grid_frame = tk.Frame(root)
    grid_frame.pack(pady=10)

    # 表头
    tk.Label(grid_frame, text="起始编号", font=("Microsoft YaHei", 9), fg="gray").grid(
        row=0, column=1, padx=(30, 0), pady=(0, 4))
    tk.Label(grid_frame, text="读数范围", font=("Microsoft YaHei", 9), fg="gray").grid(
        row=0, column=2, padx=(16, 0), pady=(0, 4), sticky="w")

    # 每行：说明文字、复选框变量、起始编号变量、该测试占用的比色杯数量（杂散光仅 1 个不显示范围）
    rows = [
        ("杂散光", dark_count_checkbox_var, dark_count_cuvette_var, 1),
        ("340nm读数(重铬酸钾)", nm340_checkbox_var, nm340_cuvette_var, 11),
        ("480nm读数(橙黄G)", nm480_checkbox_var, nm480_cuvette_var, 11),
        ("准确度", accuracy_checkbox_var, accuracy_cuvette_var, 2),
    ]

    def _update_range(var, label, count):
        """根据输入的起始编号实时刷新读数范围（count<=1 时不显示）
        比色杯转盘编号 1-204 首尾相接，超出 204 时从 1 继续"""
        text = var.get().strip()
        if count <= 1 or not text:
            label.config(text="", fg="gray")
            return
        start = int(text)
        if start < 1 or start > 204:
            label.config(text="编号需 1-204", fg="red")
            return
        def _seg(a, b):
            return str(a) if a == b else "{}-{}".format(a, b)

        end = start + count - 1
        if end <= 204:
            rng = _seg(start, end)
        else:
            rng = "{}, {}".format(_seg(start, 204), _seg(1, end - 204))
        label.config(text="范围 {}（共{}个）".format(rng, count), fg="gray")

    for i, (label, cb_var, entry_var, count) in enumerate(rows):
        row = i + 1
        tk.Checkbutton(grid_frame, text=label, variable=cb_var,
                       font=("Microsoft YaHei", 11)).grid(row=row, column=0, sticky="w", pady=6)
        entry = tk.Entry(grid_frame, textvariable=entry_var, width=10, font=("Microsoft YaHei", 11),
                         validate="key", validatecommand=vcmd)
        entry.grid(row=row, column=1, padx=(30, 0), pady=6)
        range_label = tk.Label(grid_frame, text="", width=22, anchor="w",
                               font=("Microsoft YaHei", 10), fg="gray")
        range_label.grid(row=row, column=2, padx=(16, 0), pady=6, sticky="w")
        entry_var.trace_add("write", lambda *args, v=entry_var, lbl=range_label, c=count: _update_range(v, lbl, c))
        _update_range(entry_var, range_label, count)

    # 准确度靶值输入（标准物质1-1、1-2）
    accuracy_target1_var = tk.StringVar(value="0.494")
    accuracy_target2_var = tk.StringVar(value="0.989")
    target_frame = tk.Frame(root)
    target_frame.pack(pady=(6, 0))
    tk.Label(target_frame, text="准确度靶值:", font=("Microsoft YaHei", 10)).pack(side=tk.LEFT)
    tk.Label(target_frame, text="标物1-1", font=("Microsoft YaHei", 10)).pack(
        side=tk.LEFT, padx=(8, 2))
    tk.Entry(target_frame, textvariable=accuracy_target1_var, width=8,
             font=("Microsoft YaHei", 10)).pack(side=tk.LEFT)
    tk.Label(target_frame, text="标物1-2", font=("Microsoft YaHei", 10)).pack(
        side=tk.LEFT, padx=(14, 2))
    tk.Entry(target_frame, textvariable=accuracy_target2_var, width=8,
             font=("Microsoft YaHei", 10)).pack(side=tk.LEFT)
    tk.Label(target_frame, text="（误差限 ±0.025 / ±0.07）", font=("Microsoft YaHei", 9),
             fg="gray").pack(side=tk.LEFT, padx=(8, 0))

    # 底部：三个按钮
    btn_frame = tk.Frame(root)
    btn_frame.pack(pady=20)

    start_button = tk.Button(btn_frame, text="开始(F9)", command=start_test, width=12,
                             font=("Microsoft YaHei", 11, "bold"))
    start_button.pack(side=tk.LEFT, padx=8)

    paused_button = tk.Button(btn_frame, text="暂停(F10)", command=pause_test, width=12,
                              font=("Microsoft YaHei", 11, "bold"))
    paused_button.pack(side=tk.LEFT, padx=8)
    paused_button_ref = paused_button

    end_button = tk.Button(btn_frame, text="停止(F11)", command=stop_test, width=12,
                           font=("Microsoft YaHei", 11, "bold"))
    end_button.pack(side=tk.LEFT, padx=8)

    analyze_button = tk.Button(btn_frame, text="分析", command=analyze_current, width=10,
                               font=("Microsoft YaHei", 11, "bold"))
    analyze_button.pack(side=tk.LEFT, padx=8)

    # 启动 UI 队列轮询
    root.after(50, process_ui_queue)

    root.mainloop()


if __name__ == '__main__':
    main()
