import threading
import time
from pynput import keyboard as pynput_keyboard
import flet as ft
import win32com.client
import pywinauto.application as app
import os
import ssl
import sys
import tempfile
import traceback
## ========== 全局控制标志 ==========
running = False  # 是否继续运行（False 表示完全终止）
paused = True  # 初始为暂停状态，等待 F9 开始
pause_event = threading.Event()
pause_event.clear()
worker_thread = None  # 工作线程引用
page_ref = None  # 页面引用
status_text_ref = None  # 状态文本引用
current_dialog = None  # 当前显示的对话框
dark_count_checkbox_ref = None
nm340_checkbox_ref = None
nm480_checkbox_ref = None
accuracy_checkbox_ref = None
dark_count_cuvette_ref = None
nm340_cuvette_ref = None
nm480_cuvette_ref = None
accuracy_cuvette_ref = None
pdf_output_path = r"C:\Users\Administrator\Desktop"
darkcount_output_path = os.path.join(pdf_output_path, "4.1.pdf")
line_output_path = os.path.join(pdf_output_path, "4.2.pdf")
accuracy_output_path = os.path.join(pdf_output_path, "4.3.pdf")

# ========== 调试日志 ==========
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

LOG_FILE = os.path.join(_get_desktop_dir(), "AutoReadTool_debug.log")


def debug_log(msg):
    """写调试日志到桌面 AutoReadTool_debug.log（追加模式，线程安全）"""
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write("[{}] {}\n".format(time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def _init_log():
    """每次程序启动时清空旧日志"""
    try:
        with open(LOG_FILE, "w", encoding="utf-8") as f:
            f.write("[{}] === AutoReadTool 调试日志 ===\n".format(time.strftime("%Y-%m-%d %H:%M:%S")))
    except Exception:
        pass

_init_log()

#显示提示框
def show_warning(error_msg):
    if page_ref:
        def _show():
            global current_dialog
            # 如果存在旧的对话框，先关闭
            if current_dialog is not None:
                try:
                    current_dialog.open = False
                    page_ref.update()
                except:
                    pass

            dialog = ft.AlertDialog(
                title=ft.Text("错误", size=20, weight=ft.FontWeight.BOLD),
                title_text_style=ft.TextStyle(color=ft.Colors.RED),
                content=ft.Text(error_msg),
                content_text_style=ft.TextStyle(color=ft.Colors.RED),
                actions=[ft.TextButton("确定", on_click=lambda e: close_dialog(dialog))],
            )
            current_dialog = dialog  # 保存当前对话框引用
            page_ref.show_dialog(dialog)

        page_ref.run_thread(_show)


def close_dialog(dialog):
    """关闭对话框的辅助函数"""
    if page_ref:
        dialog.open = False
        page_ref.update()


#更新状态
def update_status(text):
    """线程安全的 UI 更新"""
    if status_text_ref and page_ref:
        def do_update():
            status_text_ref.value = text
            page_ref.update()

        # 检查当前是否在 flet 主线程，键盘处于主线程中，则直接更新
        try:
            # 确保在主线程执行
            page_ref.run_thread(do_update)
        except:
            # 备用方案：直接更新（如果在主线程）
            do_update()


def validate_cuvette_input(value_str, field_name):
    """验证比色杯编号输入"""
    if not value_str or not value_str.strip():
        show_warning(f"请输入{field_name}的比色杯编号")
        return False, None
    cuv_value = int(value_str.strip())
    if cuv_value > 204:
        show_warning(f"{field_name}比色杯编号必须小于205")
        return False, None
    return True, cuv_value

#开始测试（鼠标点击或F9触发）
def start_test():
    """启动测试（可由按钮点击或F9键触发）"""
    global paused, worker_thread, running
    #判断是否选中，输入是否合格
    if dark_count_checkbox_ref and dark_count_checkbox_ref.value:
        valid, _ = validate_cuvette_input(dark_count_cuvette_ref.value, "暗值计数")
        if not valid:
            return

    if nm340_checkbox_ref and nm340_checkbox_ref.value:
        valid, _ = validate_cuvette_input(nm340_cuvette_ref.value, "340nm读数")
        if not valid:
            return

    if nm480_checkbox_ref and nm480_checkbox_ref.value:
        valid, _ = validate_cuvette_input(nm480_cuvette_ref.value, "480nm读数")
        if not valid:
            return
    if accuracy_checkbox_ref and accuracy_checkbox_ref.value:
        valid, _ = validate_cuvette_input(accuracy_cuvette_ref.value, "准确度")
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

#暂停测试
def pause_test(e):
    global paused
    button = e.control
    if running:
        if not paused:
            paused = True
            pause_event.clear()
            button.content = "继续(F10)"
            update_status("状态: 已暂停")
        else:
            paused = False
            pause_event.set()
            button.content = "暂停(F10)"
            update_status("状态: 运行中")

#停止测试
def stop_test():
    """停止测试"""
    global running, paused
    running = False
    paused = False
    pause_event.set()  # 唤醒线程以便退出
    update_status("状态: 已终止")

#flet页面主函数

def main(page: ft.Page):
    global page_ref, status_text_ref
    global dark_count_checkbox_ref, nm340_checkbox_ref, nm480_checkbox_ref, accuracy_checkbox_ref
    global dark_count_cuvette_ref, nm340_cuvette_ref, nm480_cuvette_ref,accuracy_cuvette_ref
    global pdf_output_path

    keyboard_thread = threading.Thread(target=start_keyboard_listener, daemon=True)
    keyboard_thread.start()


    page_ref = page  # 保存页面引用到全局变量
    page.title = "吸光度自动读取工具"
    page.vertical_alignment = ft.MainAxisAlignment.SPACE_EVENLY
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
    page.theme_mode = ft.ThemeMode.LIGHT
    page.theme = ft.Theme(
        color_scheme_seed=ft.Colors.BLUE_GREY,
        use_material3=True,
    )
    page.window.title = "吸光度自动读取工具"
    page.window.resizable = False
    page.window.width = 500
    page.window.height = 550

    # 添加dark_count字段
    dark_count_cuvette = ft.TextField(
        label="比色杯起始编号",
        input_filter=ft.NumbersOnlyInputFilter(),
        width=230,
    )

    # 添加 nm340 字段
    nm340_cuvette = ft.TextField(
        label="比色杯起始编号",
        input_filter=ft.NumbersOnlyInputFilter(),
        width = 230,
    )

    # 添加 nm480 字段
    nm480_cuvette = ft.TextField(
        label="比色杯起始编号",
        input_filter=ft.NumbersOnlyInputFilter(),
        width=230,
    )
    #添加准确度字段
    accuracy_cuvette = ft.TextField(
        label="比色杯起始编号",
        input_filter=ft.NumbersOnlyInputFilter(),
        width=230,
    )

    # 添加按钮

    start_button = ft.Button(
        content="开始(F9)",
        on_click=lambda e: start_test(),
        width=120,
        style=ft.ButtonStyle(
            text_style=ft.TextStyle(size=14, weight=ft.FontWeight.BOLD)
        )
    )
    end_button = ft.Button(
        content="停止(F11)",
        on_click=lambda e: stop_test(),
        width=120,
        style=ft.ButtonStyle(
            text_style=ft.TextStyle(size=14, weight=ft.FontWeight.BOLD)
        )
    )
    paused_button = ft.Button(
        content="暂停(F10)",
        on_click=pause_test,
        width=120,
        style=ft.ButtonStyle(
            text_style=ft.TextStyle(size=14, weight=ft.FontWeight.BOLD)
        )
    )



    # 添加选择框
    dark_count_checkbox = ft.Checkbox(label="暗值计数", value=True, )
    nm340_checkbox = ft.Checkbox(label="340nm读数", value=True)
    nm480_checkbox = ft.Checkbox(label="480nm读数", value=True)
    accuracy_checkbox = ft.Checkbox(label="准确度", value=True)

    status_text = ft.Text("状态: 未启动", size=20, weight=ft.FontWeight.BOLD)
    status_text_ref = status_text  # 保存到全局引用

    # PDF保存路径设置
    directory_path = ft.Text(r"C:\Users\Administrator\Desktop")
    async def handle_get_directory_path():
        global pdf_output_path, darkcount_output_path, line_output_path,accuracy_output_path
        selected_path = await ft.FilePicker().get_directory_path()
        if selected_path:
            directory_path.value = selected_path
            pdf_output_path = selected_path
            darkcount_output_path = os.path.join(pdf_output_path, "4.1.pdf")
            line_output_path = os.path.join(pdf_output_path, "4.2.pdf")
            accuracy_output_path = os.path.join(pdf_output_path, "4.3.pdf")
            page.update()

    # 保存 checkbox 引用
    dark_count_checkbox_ref = dark_count_checkbox
    nm340_checkbox_ref = nm340_checkbox
    nm480_checkbox_ref = nm480_checkbox
    accuracy_checkbox_ref = accuracy_checkbox
    dark_count_cuvette_ref = dark_count_cuvette
    nm340_cuvette_ref = nm340_cuvette
    nm480_cuvette_ref = nm480_cuvette
    accuracy_cuvette_ref = accuracy_cuvette
    page.add(

        status_text,

        ft.Container(
            content=ft.Row(
                controls=[
                    directory_path,
                    ft.Button(
                        content="浏览",
                        icon=ft.Icons.FOLDER_OPEN,
                        on_click=handle_get_directory_path,
                    ),
                ],
                spacing=20,
                alignment=ft.MainAxisAlignment.CENTER,
            ),
            padding=ft.Padding(left=0, top=0, right=0, bottom=0)
        ),

        ft.Row(
            controls=[
                # 左侧：checkbox 列
                ft.Column(
                    controls=[
                        dark_count_checkbox,
                        nm340_checkbox,
                        nm480_checkbox,
                        accuracy_checkbox,
                    ],
                    spacing=18,
                    width=100,
                    alignment = ft.MainAxisAlignment.START,
                ),
                # 右侧：输入框列
                ft.Column(
                    controls=[
                        ft.Row(
                            controls=[dark_count_cuvette],
                            alignment=ft.MainAxisAlignment.START,
                            spacing=5
                        ),
                        ft.Row(
                            controls=[nm340_cuvette],
                            alignment=ft.MainAxisAlignment.START,
                            spacing=5
                        ),
                        ft.Row(
                            controls=[nm480_cuvette],
                            alignment=ft.MainAxisAlignment.START,
                            spacing=5
                        ),
                        ft.Row(
                            controls=[accuracy_cuvette],
                            alignment=ft.MainAxisAlignment.START,
                            spacing=5
                        ),
                    ],
                    spacing=10
                ),
            ],
            alignment=ft.MainAxisAlignment.START,
            spacing=50
        ),
        ft.Row(
            controls=[start_button, paused_button, end_button],
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=20
        ),
    )


# ========== 键盘监听回调 ==========
def on_press(key):
    global paused
    try:
        if key == pynput_keyboard.Key.f9:
            start_test()
        elif key == pynput_keyboard.Key.f10:
            if not paused:
                paused = True
                pause_event.clear()
                update_status("状态: 已暂停")
            else:
                paused = False
                pause_event.set()
                update_status("状态: 运行中")
        elif key == pynput_keyboard.Key.f11:
            stop_test()
    except AttributeError:
        pass

# ========== 测试工作线程 ==========
def test_worker():
    global running,paused
    debug_log("=" * 60)
    debug_log("test_worker 启动，开始连接 UserIF...")
    try:
        userif = app.Application(backend="uia").connect(title_re="UserIF")
        dlg = userif.window(title_re="UserIF")
        debug_log("连接 UserIF 成功")
        start_window = dlg.child_window(title_re="开始", control_type="Window")
        combo = dlg.child_window(auto_id="comboBox1CMB", control_type="ComboBox")
        buttom_print = dlg.child_window(auto_id="printBTN", control_type="Button")
        # 单元数量检测
        def check_unit_num():
            unit_num = [1]
            debug_log("check_unit_num 开始，unit1 默认加入")
            try:
                for num in range(2, 5):
                    unit_btn = dlg.child_window(auto_id=f"unit{num}BTN", control_type="RadioButton")
                    if not unit_btn.exists(timeout=1):
                        debug_log(f"  unit{num}BTN 不存在，认定没有更多单元")
                        break
                    enabled = unit_btn.is_enabled()
                    visible = unit_btn.is_visible()
                    debug_log(f"  unit{num}BTN: enabled={enabled}, visible={visible}")
                    if enabled and visible:
                        unit_num.append(num)
                    else:
                        debug_log(f"  unit{num}BTN 不满足条件，停止检查")
                        break
            except Exception as e:
                debug_log(f"  check_unit_num 检查异常: {e}（当前 unit_num={unit_num}）")
            debug_log(f"check_unit_num 识别结果: {unit_num}")
            return unit_num


        def read_result(cuvette_num):
            debug_log(f"read_result 读取比色杯编号: {cuvette_num}")
            edit = dlg.child_window(auto_id="editBox1TXT", control_type="Edit")
            time.sleep(0.3)
            edit.set_edit_text(str(cuvette_num))
            ok_button = (dlg.child_window(auto_id="okBTN", control_type="Button"))
            ok_button.click()
            if ok_button.wait('enabled', timeout=50):
                debug_log(f"  比色杯 {cuvette_num} 读取完成（okBTN 已恢复 enabled）")

        def setting_printer(output_path):
            """配置 Bullzip PDF 打印机设置"""
            # 1. 创建COM对象
            settings = win32com.client.Dispatch("Bullzip.PdfSettings")
            # 2. 设置输出PDF的完整路径及名称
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
            debug_log(f"print_result 开始，输出文件: {output_path}")
            if buttom_print.is_enabled():
                debug_log("  printBTN 可用，准备打印 Inner...")
                pause_event.wait()
                setting_printer(output_path)
                combo.wait('enabled', timeout=5).select("Inner")
                debug_log("  已选 Inner，点击打印按钮")
                buttom_print.click()
                dlg.child_window(auto_id="commandBTN1", control_type="Button").click()
                debug_log("  Inner 打印完成，准备打印 Outer...")
                combo.wait('enabled', timeout=5).select("Outer")
                setting_printer(output_path)
                pause_event.wait()
                time.sleep(0.2)
                debug_log("  已选 Outer，点击打印按钮")
                buttom_print.click()
                dlg.child_window(auto_id="commandBTN1", control_type="Button").click()
                time.sleep(0.5)
                debug_log("  Outer 打印完成")
            else:
                debug_log("  【警告】printBTN 不可用（is_enabled=False），本次打印被跳过！")

        if dark_count_checkbox_ref and dark_count_checkbox_ref.value:
            if  start_window.exists():
                units = check_unit_num()
                debug_log(f"暗值计数测试开始，识别到单元: {units}")
                times = dlg.child_window(auto_id="editBox2TXT", control_type="Edit")
                times.set_edit_text("3")
                pause_event.wait()
                start_num = int(dark_count_cuvette_ref.value)
                read_result(start_num)
                for num in units:
                    if not running:
                        return
                    pause_event.wait()
                    try:
                        unit_btn = dlg.child_window(auto_id=f"unit{num}BTN", control_type="RadioButton")
                        unit_btn.wait('enabled', timeout=1).click()
                        debug_log(f"  已切换到 unit{num}")
                    except Exception as e:
                        debug_log(f"  切换 unit{num} 异常: {e}")
                    print_result(darkcount_output_path)
            else:
                debug_log("未找到诊断读数窗口（start_window 不存在）")
                show_warning("未找到诊断读数窗口")
                stop_test()
                return

        if nm340_checkbox_ref and nm340_checkbox_ref.value:
            if start_window.exists():
                units = check_unit_num()
                debug_log(f"340nm 测试开始，识别到单元: {units}")
                times = dlg.child_window(auto_id="editBox2TXT", control_type="Edit")
                times.set_edit_text("5")
                start_num = int(nm340_cuvette_ref.value)
                for i in range(11):
                    if not running:
                        return
                    pause_event.wait()
                    read_result(start_num)
                    start_num = start_num + 1
                    for num in units:
                        if not running:
                            return
                        pause_event.wait()
                        try:
                            unit_btn = dlg.child_window(auto_id=f"unit{num}BTN", control_type="RadioButton")
                            unit_btn.wait('enabled', timeout=1).click()
                            debug_log(f"  已切换到 unit{num}")
                        except Exception as e:
                            debug_log(f"  切换 unit{num} 异常: {e}")
                        print_result(line_output_path)
            else:
                debug_log("未找到诊断读数窗口（start_window 不存在）")
                show_warning("未找到诊断读数窗口")
                stop_test()
                return

        if nm480_checkbox_ref and nm480_checkbox_ref.value:
            if start_window.exists():
                units = check_unit_num()
                debug_log(f"480nm 测试开始，识别到单元: {units}")
                times = dlg.child_window(auto_id="editBox2TXT", control_type="Edit")
                times.set_edit_text("5")
                start_num = int(nm480_cuvette_ref.value)
                for i in range(11):
                    if not running:
                        return
                    pause_event.wait()
                    read_result(start_num)
                    start_num = start_num + 1
                    for num in units:
                        if not running:
                            return
                        pause_event.wait()
                        try:
                            unit_btn = dlg.child_window(auto_id=f"unit{num}BTN", control_type="RadioButton")
                            unit_btn.wait('enabled', timeout=1).click()
                            debug_log(f"  已切换到 unit{num}")
                        except Exception as e:
                            debug_log(f"  切换 unit{num} 异常: {e}")
                        print_result(line_output_path)
            else:
                debug_log("未找到诊断读数窗口（start_window 不存在）")
                show_warning("未找到诊断读数窗口")
                stop_test()
                return
        if accuracy_checkbox_ref and accuracy_checkbox_ref.value:
            if start_window.exists():
                units = check_unit_num()
                debug_log(f"准确度测试开始，识别到单元: {units}")
                times = dlg.child_window(auto_id="editBox2TXT", control_type="Edit")
                times.set_edit_text("3")
                start_num = int(accuracy_cuvette_ref.value)
                for i in range(2):
                    if not running:
                        return
                    pause_event.wait()
                    read_result(start_num)
                    start_num = start_num + 1
                    for num in units:
                        if not running:
                            return
                        pause_event.wait()
                        try:
                            unit_btn = dlg.child_window(auto_id=f"unit{num}BTN", control_type="RadioButton")
                            unit_btn.wait('enabled', timeout=1).click()
                            debug_log(f"  已切换到 unit{num}")
                        except Exception as e:
                            debug_log(f"  切换 unit{num} 异常: {e}")
                        print_result(accuracy_output_path)
            else:
                debug_log("未找到诊断读数窗口（start_window 不存在）")
                show_warning("未找到诊断读数窗口")
                stop_test()
                return
        # 测试正常完成：重置运行状态并更新状态栏
        running = False
        paused = False
        pause_event.set()
        update_status("状态: 测试完成")
        debug_log("测试完成")
        show_warning("测试完成")
    except Exception as e:
        error_msg = f"未找到程序进程: {str(e)}"
        debug_log("=" * 60)
        debug_log(f"发生异常：{e}")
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


if __name__ == '__main__':
    ssl._create_default_https_context = ssl._create_unverified_context
    # 设置离线模式,避免运行时下载
    if getattr(sys, 'frozen', False):
        # 打包后的环境
        application_path = os.path.dirname(sys.executable)
        os.environ['FLET_RUNTIME_DIR'] = os.path.join(application_path, '_internal')
    ft.run(main)




