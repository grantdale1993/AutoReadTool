# -*- coding: utf-8 -*-
"""
AU5800 PDF 数据分析模块

输入：一次检测批次文件夹中的 PDF
  - photocal.pdf : 光校准监测（比色杯空白，204 杯 x 13 波长，分内部/外部）
  - 4.1.pdf      : 杂散光（1 个比色杯，每个单元 Inner/Outer 各一页）
  - 4.2.pdf      : 线性（前 11 杯重铬酸钾 340nm，后 11 杯橙黄G 480nm；每个比色杯每个单元 Inner/Outer 各一页）
  - 4.3.pdf      : 准确性（2 个比色杯标准物质，每个单元 Inner/Outer 各一页）

说明：仪器打印页面不含单元号，单元按工具打印顺序还原：
  每个比色杯固定按 单元1 Inner、单元1 Outer、单元2 Inner、单元2 Outer ... 输出。
调用方传入本次参与检测的单元列表（check_unit_num 的返回值）与准确度靶值。
"""

import os
import re

WAVELENGTHS = ["340nm", "380nm", "410nm", "450nm", "480nm", "520nm",
               "540nm", "570nm", "600nm", "660nm", "700nm", "750nm", "800nm"]
WL_340 = WAVELENGTHS.index("340nm")
WL_480 = WAVELENGTHS.index("480nm")

STRAY_MIN_OD = 2.3                 # 杂散光吸光度下限
LINEAR_TOL = 0.05                  # 线性相对偏倚绝对值上限（只看 40%~100% 七个点）
ACC_TARGETS = [(0.025, "标物1-1"), (0.07, "标物1-2")]  # 准确度误差限，按打印顺序对应 2 个标准杯
LINEAR_CONCS = [i / 10.0 for i in range(11)]           # 0% ~ 100%


class AnalysisError(Exception):
    pass


def _load_pages(path, label):
    """提取 PDF 每页文本"""
    if not os.path.exists(path):
        raise AnalysisError("未找到{}文件：{}".format(label, path))
    try:
        import pdfplumber
    except Exception:
        raise AnalysisError("缺少 pdfplumber 解析库，请执行 pip install pdfplumber")
    try:
        with pdfplumber.open(path) as pdf:
            return [(page.extract_text() or "") for page in pdf.pages]
    except Exception as e:
        raise AnalysisError("读取{}失败（{}）：{}".format(label, os.path.basename(path), e))


def _extract_values(text):
    """从一行中提取所有 4 位小数的浮点数。
    兼容两种 PDF 排版：数值以空格分隔，或数值紧挨在一起（如 6.55346.5534）。"""
    try:
        return [float(x) for x in re.findall(r"-?\d+\.\d{4}", text)]
    except ValueError:
        return None


def parse_photocal(path):
    """解析 photocal.pdf，返回 {"Inner": {单元: {cup: [13个波长值]}}, "Outer": {...}}
    兼容旧版无单元编号的格式（记为单元1）与新版带“单元编号”的格式。"""
    pages = _load_pages(path, "空白 PDF(photocal)")
    data = {"Inner": {}, "Outer": {}}
    cur_side = None
    cur_unit = None
    for text in pages:
        for line in text.splitlines():
            s = line.strip()
            m = re.search(r"比色杯\s*[:：]\s*(内部|外部)", s)
            if m:
                cur_side = "Inner" if m.group(1) == "内部" else "Outer"
                um = re.search(r"单元编号\s*[:：]\s*(\d+)", s)
                cur_unit = int(um.group(1)) if um else 1
                data[cur_side].setdefault(cur_unit, {})
                continue
            if not cur_side:
                continue
            rm = re.match(r"^(\d+)\s+(.+)$", s)
            if not rm:
                continue
            cup = int(rm.group(1))
            if not (1 <= cup <= 204):
                continue
            vals = _extract_values(rm.group(2))
            if vals is None or len(vals) != len(WAVELENGTHS):
                continue
            data[cur_side][cur_unit][cup] = vals
    for side, cn in (("Inner", "内部"), ("Outer", "外部")):
        if not data[side]:
            raise AnalysisError("photocal.pdf 解析不完整：未找到{}数据".format(cn))
        for unit, cups in data[side].items():
            if len(cups) != 204:
                raise AnalysisError("photocal.pdf 解析不完整：单元{} {}仅得到 {}/204 个比色杯".format(
                    unit, cn, len(cups)))
    return data


def _get_blank(photocal, unit, side, cup):
    """按单元、杯型、杯号取空白值；旧格式只有一个单元记录时对所有单元通用"""
    side_map = photocal.get(side) or {}
    unit_map = side_map.get(unit)
    if unit_map is None and len(side_map) == 1:
        unit_map = next(iter(side_map.values()))
    if unit_map is None:
        return None
    return unit_map.get(cup)


def parse_check_pdf(path, label):
    """解析 Photometer Check 报告（4.1 / 4.2 / 4.3），每页一条记录"""
    pages = _load_pages(path, label)
    records = []
    for idx, text in enumerate(pages):
        page_no = idx + 1
        m = re.search(
            r"Cuvette\s*No\.?\s*:\s*(\d+)\s*Cuvette\s*:\s*(Inner|Outer)"
            r"(?:\s*Unit\s*No\.?\s*:\s*(\d+))?", text)
        if not m:
            raise AnalysisError("{} 第 {} 页无法识别比色杯信息".format(label, page_no))
        cup = int(m.group(1))
        typ = m.group(2)
        unit_no = int(m.group(3)) if m.group(3) else None
        pm = re.search(r"打印时间\s*\[([^\]]+)\]", text)
        ptime = pm.group(1).strip() if pm else ""

        # 校验波长表头
        wl_line = ""
        for line in text.splitlines():
            if "340nm" in line and "800nm" in line:
                wl_line = line.strip()
                break
        if not wl_line:
            raise AnalysisError("{} 第 {} 页缺少波长表头".format(label, page_no))
        wls = re.findall(r"\d+nm", wl_line)
        if wls != WAVELENGTHS:
            raise AnalysisError("{} 第 {} 页波长列表异常：{}".format(label, page_no, " ".join(wls)))

        reads = []
        mean = rng = None
        for line in text.splitlines():
            s = line.strip()
            mm = re.match(r"^\d+\s*100%\s*(.*)$", s)
            if mm:
                vals = _extract_values(mm.group(1))
                if vals is not None and len(vals) == len(WAVELENGTHS):
                    reads.append(vals)
                continue
            if s.startswith("Mean"):
                mean = _extract_values(s[4:])
            elif s.startswith("Range"):
                rng = _extract_values(s[5:])

        if mean is None or len(mean) != len(WAVELENGTHS):
            raise AnalysisError("{} 第 {} 页 Mean 行异常".format(label, page_no))
        if not reads:
            raise AnalysisError("{} 第 {} 页缺少 100% 读数行".format(label, page_no))
        # 复算校验：Mean 应等于各次 100% 读数的平均值（打印保留 4 位小数，容差 0.001）
        for j in range(len(WAVELENGTHS)):
            calc = sum(r[j] for r in reads) / float(len(reads))
            if abs(calc - mean[j]) > 0.001:
                raise AnalysisError("{} 第 {} 页 {} 的 Mean 与读数不一致（数据可能打印异常）".format(
                    label, page_no, WAVELENGTHS[j]))
        if rng is not None and len(rng) == len(WAVELENGTHS):
            for j in range(len(WAVELENGTHS)):
                vals = [r[j] for r in reads]
                if abs((max(vals) - min(vals)) - rng[j]) > 0.001:
                    raise AnalysisError("{} 第 {} 页 {} 的 Range 与读数不一致".format(
                        label, page_no, WAVELENGTHS[j]))

        records.append({
            "page": page_no, "cup": cup, "type": typ, "unit": unit_no, "reads": reads,
            "mean": mean, "range": rng, "time": ptime,
        })
    if not records:
        raise AnalysisError("{} 没有可解析的页面".format(label))
    return records


def _map_blocks(records, units, label):
    """按打印顺序还原：返回 [{cup, recs{(unit, side): rec}}, ...]
    旧版 PDF 无单元标记，按“每比色杯 unit1 Inner、unit1 Outer、unit2 Inner...”顺序还原；
    新版 PDF 页面含 UnitNo.，优先按页面单元号还原并校验。"""
    per_cup = 2 * len(units)
    if len(records) % per_cup != 0:
        raise AnalysisError("{} 页数（{}页）与单元数（{}个）不匹配，每比色杯应为{}页".format(
            label, len(records), len(units), per_cup))
    blocks = []
    for bi in range(0, len(records), per_cup):
        chunk = records[bi:bi + per_cup]
        cup = chunk[0]["cup"]
        recs = {}
        for k, rec in enumerate(chunk):
            if rec["cup"] != cup:
                raise AnalysisError("{} 第 {} 页比色杯 {} 与同组 {} 不一致（打印顺序异常）".format(
                    label, rec["page"], rec["cup"], cup))
            if rec.get("unit") is not None:
                unit = rec["unit"]
                side = rec["type"]
            else:
                unit = units[k // 2]
                side = "Inner" if k % 2 == 0 else "Outer"
            if rec["type"] != side:
                raise AnalysisError("{} 第 {} 页杯型 {} 与打印顺序不符（应为 {}）".format(
                    label, rec["page"], rec["type"], side))
            if unit not in units:
                raise AnalysisError("{} 第 {} 页单元号 {} 不在本次检测单元 {} 中".format(
                    label, rec["page"], unit, units))
            recs[(unit, side)] = rec
        for unit in units:
            for side in ("Inner", "Outer"):
                if (unit, side) not in recs:
                    raise AnalysisError("{} 比色杯 {} 缺少单元{}的{}数据".format(
                        label, cup, unit, _side_cn(side)))
        blocks.append({"cup": cup, "recs": recs})
    return blocks


def _side_cn(side):
    return "内圈" if side == "Inner" else "外圈"


def _linear_bias(ods):
    """前 4 点(0%~30%)拟合直线，返回 40%~100% 7 点的 [(浓度, 偏倚), ...]"""
    xs = LINEAR_CONCS[:4]
    ys = ods[:4]
    mx = sum(xs) / 4.0
    my = sum(ys) / 4.0
    denom = sum((x - mx) ** 2 for x in xs)
    if denom == 0:
        raise AnalysisError("线性拟合异常：浓度点无效")
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom
    intercept = my - slope * mx
    result = []
    for i in range(4, 11):
        pred = slope * LINEAR_CONCS[i] + intercept
        if abs(pred) < 1e-12:
            raise AnalysisError("线性拟合异常：{:.0%} 点预测吸光度为 0".format(LINEAR_CONCS[i]))
        result.append((LINEAR_CONCS[i], (ods[i] - pred) / pred))
    return result


def analyze_run(run_dir, enabled, units, targets=None):
    """
    分析一次检测批次。
    enabled: {"stray": bool, "line340": bool, "line480": bool, "accuracy": bool}
    units: 参与检测的单元号列表，如 [1] 或 [1, 2]
    targets: (标物1-1 靶值, 标物1-2 靶值)，accuracy 启用时必填
    返回 {"rows": [...], "passed": bool, "fail_count": int, "run_dir": run_dir}
    """
    if not units:
        units = [1]
    enabled = enabled or {}
    if not any(enabled.get(k) for k in ("stray", "line340", "line480", "accuracy")):
        raise AnalysisError("本次没有启用任何检测项")
    if enabled.get("accuracy") and (targets is None or targets[0] is None or targets[1] is None):
        raise AnalysisError("未填写准确度靶值，无法判定准确性")

    photocal = parse_photocal(os.path.join(run_dir, "photocal.pdf"))

    rows = []

    # ---- 杂散光 4.1 ----
    if enabled.get("stray"):
        recs = parse_check_pdf(os.path.join(run_dir, "4.1.pdf"), "4.1.pdf(杂散光)")
        blocks = _map_blocks(recs, units, "4.1.pdf")
        if len(blocks) != 1:
            raise AnalysisError("4.1.pdf 应只有 1 个比色杯，实际解析到 {} 个".format(len(blocks)))
        blk = blocks[0]
        cup = blk["cup"]
        for unit in units:
            for side in ("Inner", "Outer"):
                blank = _get_blank(photocal, unit, side, cup)
                if blank is None:
                    raise AnalysisError("photocal.pdf 中缺少单元{}比色杯 {} 的{}空白".format(
                        unit, cup, _side_cn(side)))
                od = blk["recs"][(unit, side)]["mean"][WL_340] - blank[WL_340]
                rows.append({
                    "unit": unit, "item": "杂散光", "side": _side_cn(side),
                    "measured": "OD={:.4f}".format(od),
                    "criteria": "≥ {:.1f}".format(STRAY_MIN_OD),
                    "passed": od >= STRAY_MIN_OD - 1e-9,
                    "order": (0, 0),
                })

    # ---- 线性 4.2 ----
    if enabled.get("line340") or enabled.get("line480"):
        recs = parse_check_pdf(os.path.join(run_dir, "4.2.pdf"), "4.2.pdf(线性)")
        blocks = _map_blocks(recs, units, "4.2.pdf")
        groups = []
        if enabled.get("line340"):
            groups.append(("重铬酸钾线性(340nm)", WL_340, 0))
        if enabled.get("line480"):
            groups.append(("橙黄G线性(480nm)", WL_480, 1))
        expect_cups = 11 * len(groups)
        if len(blocks) != expect_cups:
            raise AnalysisError("4.2.pdf 比色杯数量不符：解析到 {} 个，按当前勾选应为 {} 个（已打印 {} 页）".format(
                len(blocks), expect_cups, len(recs)))
        for gi, (name, widx, gorder) in enumerate(groups):
            grp = blocks[gi * 11:(gi + 1) * 11]
            for unit in units:
                for side in ("Inner", "Outer"):
                    ods = []
                    for blk in grp:
                        cup = blk["cup"]
                        blank = _get_blank(photocal, unit, side, cup)
                        if blank is None:
                            raise AnalysisError("photocal.pdf 中缺少单元{}比色杯 {} 的{}空白".format(
                                unit, cup, _side_cn(side)))
                        ods.append(blk["recs"][(unit, side)]["mean"][widx] - blank[widx])
                    biases = _linear_bias(ods)
                    fails = [(c, b) for c, b in biases if abs(b) >= LINEAR_TOL - 1e-12]
                    side_cn = _side_cn(side)
                    if not fails:
                        measured = "{}线性通过".format(side_cn)
                    else:
                        measured = "{}不通过：{}".format(
                            side_cn,
                            "；".join("{}%点偏倚{:.2f}%".format(
                                "{:.0f}".format(c * 100), abs(b) * 100) for c, b in fails))
                    rows.append({
                        "unit": unit, "item": name, "side": side_cn,
                        "measured": measured,
                        "criteria": "<5%",
                        "passed": not fails,
                        "order": (0, 1 + gorder),
                    })

    # ---- 准确性 4.3 ----
    if enabled.get("accuracy"):
        recs = parse_check_pdf(os.path.join(run_dir, "4.3.pdf"), "4.3.pdf(准确性)")
        blocks = _map_blocks(recs, units, "4.3.pdf")
        if len(blocks) != 2:
            raise AnalysisError("4.3.pdf 应为 2 个标准物质比色杯，实际解析到 {} 个".format(len(blocks)))
        for ci in range(2):
            tol, std_name = ACC_TARGETS[ci]
            target = float(targets[ci])
            blk = blocks[ci]
            cup = blk["cup"]
            for unit in units:
                for side in ("Inner", "Outer"):
                    blank = _get_blank(photocal, unit, side, cup)
                    if blank is None:
                        raise AnalysisError("photocal.pdf 中缺少单元{}比色杯 {} 的{}空白".format(
                            unit, cup, _side_cn(side)))
                    od = blk["recs"][(unit, side)]["mean"][WL_340] - blank[WL_340]
                    err = od - target
                    rows.append({
                        "unit": unit, "item": "准确性({})".format(std_name), "side": _side_cn(side),
                        "measured": "OD={:.4f} 误差={:+.4f}".format(od, err),
                        "criteria": "±{:.3f}（靶值 {:.4f}）".format(tol, target),
                        "passed": abs(err) <= tol + 1e-9,
                        "order": (0, 3 + ci),
                    })

    # 按 单元 -> 检测项 -> 内圈/外圈 排序
    side_order = {"内圈": 0, "外圈": 1}
    rows.sort(key=lambda r: (units.index(r["unit"]) if r["unit"] in units else 99,
                             r["order"], side_order.get(r["side"], 9)))
    fail_count = sum(1 for r in rows if not r["passed"])
    return {
        "rows": rows,
        "passed": fail_count == 0,
        "fail_count": fail_count,
        "run_dir": run_dir,
    }
