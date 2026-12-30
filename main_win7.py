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
from tkinter import filedialog, messagebox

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
    global paused, worker_thread, running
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

    if accuracy_checkbox_var and accuracy_checkbox_var.get():
        valid, _ = validate_cuvette_input(accuracy_cuvette_var.get(), "准确度")
        if not valid:
            return

    # 如果程序已终止，重置标志，保证点了停止再点开始可以重新运行
    if not running:
        running = True
        paused = True
    if paused:
        paused = False
        pause_event.set()
        update_status("状态: 运行中")

        # 如果工作线程未启动或已结束，则启动新线程
        if worker_thread is None or not worker_thread.is_alive():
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
    global running, paused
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

        if dark_count_checkbox_var and dark_count_checkbox_var.get():
            if start_window.exists():
                units = check_unit_num()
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

        # 测试正常完成：重置运行状态并更新状态栏
        running = False
        paused = False
        pause_event.set()
        update_status("状态: 测试完成")
        show_warning("测试完成")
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


# ========== 选择输出目录 ==========
def choose_directory():
    global pdf_output_path, darkcount_output_path, line_output_path, accuracy_output_path
    selected = filedialog.askdirectory(initialdir=pdf_output_path)
    if selected:
        directory_var.set(selected)
        pdf_output_path = selected
        darkcount_output_path = os.path.join(pdf_output_path, "4.1.pdf")
        line_output_path = os.path.join(pdf_output_path, "4.2.pdf")
        accuracy_output_path = os.path.join(pdf_output_path, "4.3.pdf")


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
    global paused_button_ref

    root = tk.Tk()
    root.title("吸光度自动读取工具")
    root.resizable(False, False)
    root.geometry("620x500")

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

    # 启动 UI 队列轮询
    root.after(50, process_ui_queue)

    root.mainloop()


if __name__ == '__main__':
    main()
