# -*- coding: utf-8 -*-
"""人工对照核查：规则字段完整性、结论/等级口径、对照表列一致性。

只做结构校验，不做语义判断；不读时钟、不联网。
"""

from __future__ import annotations

import re
from pathlib import Path

RISK_LEVELS = {"高", "中", "低"}
# 规则表用「中」，输出契约用「中（待核验）」；映射固定，不得新增等级
LEVEL_TO_OUTPUT = {"高": "高", "中": "中（待核验）", "低": "低"}
CONCLUSIONS = {"符合", "存在风险", "待核验", "不适用"}
CATEGORIES = {"合同风险": 108, "数量配比": 16, "参数核实": 63}
SHEET_COLUMNS = [
    "序号", "类别", "编号", "审核要点", "关键核查点", "技能初判", "核查结论",
    "问题描述／原文摘录", "条款／材料位置", "风险等级", "整改建议", "责任人",
    "完成日期", "闭环状态", "规则依据",
]


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def load_rules(root) -> list[dict]:
    """解析三组规则表，返回统一记录；缺列或编号非法直接抛 ValueError。"""
    base = Path(root) / "rules"
    records: list[dict] = []

    def rows(path: Path, pattern: str):
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.match(pattern, line):
                yield _cells(line)

    for cells in rows(base / "checkitems-risk.md", r"^\| [A-T]\d{2} \|"):
        if len(cells) != 9:
            raise ValueError("合同风险行应为 9 列（含可能后果）: " + cells[0])
        records.append({
            "qualified_id": "RISK-" + cells[0],
            "category": "合同风险",
            "bare_id": cells[0],
            "point": cells[2],
            "signal": cells[3],
            "consequence": cells[4],
            "method": cells[5],
            "level": cells[6],
            "owner": cells[7],
        })

    for cells in rows(base / "checkitems-quantity.md", r"^\| R\d{2} \|"):
        if len(cells) != 8:
            raise ValueError("数量配平行应为 8 列: " + cells[0])
        records.append({
            "qualified_id": "QTY-" + cells[0],
            "category": "数量配比",
            "bare_id": cells[0],
            "point": cells[1],
            "driver": cells[2],
            "consequence": "",
            "method": cells[4],
            "level": "",
        })

    for cells in rows(base / "checkitems-parameter.md", r"^\| P\d{2} \|"):
        if len(cells) != 9:
            raise ValueError("参数核实行应为 9 列: " + cells[0])
        records.append({
            "qualified_id": "PARAM-" + cells[0],
            "category": "参数核实",
            "bare_id": cells[0],
            "point": cells[1],
            "param": cells[2],
            "signal": cells[3],
            "method": cells[4],
            "consequence": cells[7],
            "level": "",
        })

    return records


def validate(records: list[dict]) -> list[str]:
    """校验条数、编号唯一、关键字段非空、等级与结论口径。"""
    errors = []
    if len(records) != 187:
        errors.append("规则总数应为 187，实际 %d" % len(records))

    counts = {key: 0 for key in CATEGORIES}
    seen = set()
    for rec in records:
        qid = rec["qualified_id"]
        cat = rec["category"]
        counts[cat] = counts.get(cat, 0) + 1
        if qid in seen:
            errors.append("技能编号重复: " + qid)
        seen.add(qid)
        if not rec.get("point", "").strip():
            errors.append(qid + " 审核要点为空")

        if cat == "合同风险":
            if not rec.get("consequence", "").strip():
                errors.append(qid + " 可能后果为空")
            if rec.get("level") not in RISK_LEVELS:
                errors.append(qid + " 等级非法: %r" % rec.get("level"))
        elif cat == "数量配比":
            if not rec.get("method", "").strip():
                errors.append(qid + " 核算方法为空")
            if rec.get("level"):
                errors.append(qid + " 数量配比不应预设等级")
        else:
            if not rec.get("consequence", "").strip():
                errors.append(qid + " 关联风险（影响）为空")
            if rec.get("level"):
                errors.append(qid + " 参数核实不应预设等级")

    for cat, expected in CATEGORIES.items():
        if counts.get(cat) != expected:
            errors.append("%s 条数应为 %d，实际 %d" % (cat, expected, counts.get(cat)))

    return errors


def sheet_columns(template_path) -> list[str]:
    for line in Path(template_path).read_text(encoding="utf-8").splitlines():
        if line.startswith("| 序号 |"):
            return _cells(line)
    return []


def validate_sheet(template_path) -> list[str]:
    columns = sheet_columns(template_path)
    if columns != SHEET_COLUMNS:
        return ["人工对照表列不一致：期望 %s，实际 %s" % (",".join(SHEET_COLUMNS), ",".join(columns))]
    return []


def summary(records: list[dict]) -> dict:
    counts = {key: 0 for key in CATEGORIES}
    for rec in records:
        counts[rec["category"]] = counts.get(rec["category"], 0) + 1
    return {
        "total": len(records),
        "counts": counts,
        "consequence_filled": sum(1 for r in records if r.get("consequence", "").strip()),
        "levels_filled": sum(1 for r in records if r.get("level", "").strip()),
    }
