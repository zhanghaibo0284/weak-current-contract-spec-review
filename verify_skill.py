#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""weak-current-contract-spec-review 结构一致性校验器。

用途：
    改动规则 / 模板 / 配置后运行，确认没有破坏编号、枚举、引用与清单一致性。

用法：
    python verify_skill.py                 # 全量校验
    python verify_skill.py --checksum      # 只输出 {{RULESET_CHECKSUM}}
    python verify_skill.py --ledger F.md   # 额外校验覆盖台账文件
    python verify_skill.py --run DIR       # 校验一次审查产物（清单/记录/指纹）

退出码：0=全部通过；1=存在失败项。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# 规则集定义：文件、前缀、期望条数与连续编号规则
RULE_SETS = {
    "RISK": {
        "file": "rules/checkitems-risk.md",
        "prefix": None,  # 单字母类别 A~T
        "letters": {
            "A": 6, "B": 6, "C": 6, "D": 6, "E": 6,
            "F": 5, "G": 5, "H": 6, "I": 6, "J": 5,
            "K": 6, "L": 5, "M": 6, "N": 5, "O": 5,
            "P": 5, "Q": 4, "R": 5, "S": 4, "T": 6,
        },
        "total": 108,
    },
    "QTY": {
        "file": "rules/checkitems-quantity.md",
        "prefix": "R",
        "total": 16,
    },
    "PARAM": {
        "file": "rules/checkitems-parameter.md",
        "prefix": "P",
        "total": 63,
    },
}

CORE_FIELDS = [
    ("f1", "问题编号"),
    ("f2", "对应条款或材料位置"),
    ("f3", "问题描述"),
    ("f4", "判定依据"),
    ("f5", "风险等级"),
    ("f6", "影响分析"),
    ("f7", "整改建议"),
]

SEVERITY_ENUM = {"高", "中（待核验）", "低", "不适用"}

ROW_RE = re.compile(r"^\|\s*([A-Z]{1,2})(\d{2})\s*\|")
QUALIFIED_RE = re.compile(r"(RISK|QTY|PARAM)-([A-Z]{1,2})(\d{2})")
PLACEHOLDER_RE = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")
SKILL_PATH_RE = re.compile(r"^\|\s*`([^`]+)`\s*\|")
# 仅匹配「指向本技能旧章节」的引用动词，避免误伤规格书自身的「第 9 章」
CHAPTER_RE = re.compile(r"(?:按|见|套用|并入|落入|执行|实现|调用|依据|参照)\s*第\s*\d+(?:\.\d+)?\s*章")

results: list[tuple[str, bool, str]] = []


def ok(name: str, detail: str = "") -> None:
    results.append((name, True, detail))


def fail(name: str, detail: str) -> None:
    results.append((name, False, detail))


def warn(name: str, detail: str) -> None:
    results.append((f"{name}（告警）", True, detail))


def read_text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def load_json(rel: str):
    return json.loads(read_text(rel))


def parse_rule_ids(rel: str) -> list[str]:
    ids = []
    for line in read_text(rel).splitlines():
        m = ROW_RE.match(line)
        if m:
            ids.append(f"{m.group(1)}{m.group(2)}")
    return ids


# ---------------------------------------------------------------- 1. 文件完整性
REQUIRED_FILES = [
    "SKILL.md", "README.md", "PORTING.md", "MANIFEST.md",
    "rules/capability.md", "rules/inputs.md", "rules/parsing.md",
    "rules/workflow.md", "rules/dimensions.md", "rules/severity.md",
    "rules/cross-checks.md", "rules/adjudication.md", "rules/indexes.md",
    "rules/configuration.md", "rules/limitations.md",
    "rules/checkitems-risk.md", "rules/checkitems-quantity.md",
    "rules/checkitems-parameter.md", "rules/standards-index.md",
    "rules/glossary.md", "rules/config.json", "rules/rule-record.schema.json",
    "templates/output-schema.json", "templates/issue-list-template.md",
    "templates/issue-record.yaml", "templates/auxiliary-tables.md",
    "templates/review-report.md", "templates/coverage-ledger.md",
    "templates/coverage-schema.json", "templates/rfi-list.md",
    "templates/cost-model.md",
    "templates/run-manifest.schema.json",
    "guard/canonical.py", "guard/validate.py",
    "guard/evolve.py", "guard/selftest.py",
    "guard/golden.py", "guard/versions.py", "guard/evolve_cli.py",
    "guard/manual.py",
    "templates/manual-check-sheet.md",
    "evolve/README.md", "evolve/golden/schema.json", "evolve/golden/index.json",
    "evolve/golden/cases/G-001.json", "evolve/golden/cases/G-002.json",
    "evolve/golden/cases/G-003.json",
]


def check_files() -> None:
    missing = [f for f in REQUIRED_FILES if not (ROOT / f).is_file()]
    if missing:
        fail("文件存在性", "缺失：" + ", ".join(missing))
    else:
        ok("文件存在性", f"{len(REQUIRED_FILES)} 个必备文件齐全")

    # SKILL 文件索引中的路径必须真实存在
    broken = []
    for line in read_text("SKILL.md").splitlines():
        m = SKILL_PATH_RE.match(line)
        if not m:
            continue
        rel = m.group(1)
        if "/" not in rel and not rel.endswith((".md", ".py", ".json", ".yaml")):
            continue
        if rel.startswith(("http://", "https://")):
            continue
        if not (ROOT / rel).exists():
            broken.append(rel)
    if broken:
        fail("SKILL 索引可达性", "索引指向不存在的文件：" + ", ".join(sorted(set(broken))))
    else:
        ok("SKILL 索引可达性")


# ---------------------------------------------------------------- 2. JSON 合法
def check_json() -> None:
    for rel in [
        "rules/config.json",
        "rules/rule-record.schema.json",
        "templates/output-schema.json",
        "templates/coverage-schema.json",
    ]:
        try:
            load_json(rel)
            ok(f"JSON 解析 {rel}")
        except Exception as exc:  # noqa: BLE001
            fail(f"JSON 解析 {rel}", str(exc))


# ---------------------------------------------------------------- 3. 规则编号
def check_rules() -> dict[str, set[str]]:
    ids_by_set: dict[str, set[str]] = {}
    for set_name, spec in RULE_SETS.items():
        rel = spec["file"]
        ids = parse_rule_ids(rel)
        ids_by_set[set_name] = set(ids)

        if len(ids) != spec["total"]:
            fail(f"{set_name} 规则条数", f"期望 {spec['total']}，实际 {len(ids)}")
        else:
            ok(f"{set_name} 规则条数", f"{len(ids)} 条")

        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            fail(f"{set_name} 编号唯一", "重复：" + ", ".join(dup))
        elif len(ids) == len(set(ids)):
            ok(f"{set_name} 编号唯一")

        # 编号连续性
        gaps = []
        if set_name == "RISK":
            for letter, count in spec["letters"].items():
                got = {i for i in ids if i.startswith(letter)}
                expected = {f"{letter}{n:02d}" for n in range(1, count + 1)}
                if got != expected:
                    gaps.append(f"{letter}: 期望 {count} 条，实际 {len(got)}")
            # 是否出现未声明的类别
            declared = set(spec["letters"])
            extra = {i[0] for i in ids} - declared
            if extra:
                gaps.append("未声明类别：" + ",".join(sorted(extra)))
        else:
            prefix = spec["prefix"]
            expected = {f"{prefix}{n:02d}" for n in range(1, spec["total"] + 1)}
            if set(ids) != expected:
                missing = sorted(expected - set(ids))
                extra = sorted(set(ids) - expected)
                if missing:
                    gaps.append("缺：" + ",".join(missing))
                if extra:
                    gaps.append("多：" + ",".join(extra))
        if gaps:
            fail(f"{set_name} 编号连续性", "；".join(gaps))
        else:
            ok(f"{set_name} 编号连续性")

    # 前缀冲突只能通过规则集区分，确认消歧文档存在
    indexes = read_text("rules/indexes.md")
    if "A.4" in indexes and "编号命名空间" in indexes:
        ok("编号消歧说明", "indexes.md 附录 A.4 存在")
    else:
        fail("编号消歧说明", "rules/indexes.md 缺少 A.4 编号命名空间章节")

    return ids_by_set


# ---------------------------------------------------------------- 4. 交叉引用
def check_cross_refs(ids_by_set: dict[str, set[str]]) -> None:
    bad = []
    for rel in ["rules/adjudication.md", "rules/cross-checks.md", "rules/indexes.md"]:
        for line_no, line in enumerate(read_text(rel).splitlines(), 1):
            for set_name, letter, num in QUALIFIED_RE.findall(line):
                rid = f"{letter}{num}"
                if rid not in ids_by_set.get(set_name, set()):
                    bad.append(f"{rel}:{line_no} → {set_name}-{rid}")
    if bad:
        fail("交叉引用可解析", "无法解析的引用：" + "; ".join(bad[:20]))
    else:
        ok("交叉引用可解析")

    # 关键引用文件必须使用带前缀形式
    for rel in ["rules/adjudication.md", "rules/cross-checks.md"]:
        text = read_text(rel)
        if not QUALIFIED_RE.search(text):
            fail(f"{rel} 编号前缀", "未使用 RISK-/QTY-/PARAM- 前缀")
        else:
            ok(f"{rel} 编号前缀")


# ---------------------------------------------------------------- 5. 枚举一致
def check_enums() -> None:
    schema = load_json("templates/output-schema.json")
    fields = schema.get("fields", [])
    got = [(f.get("key"), f.get("name")) for f in fields]
    if got == CORE_FIELDS:
        ok("7 字段契约", "字段名与顺序未变")
    else:
        fail("7 字段契约", f"实际：{got}")

    f5 = fields[4].get("enum", []) if len(fields) > 4 else []
    if set(f5) == SEVERITY_ENUM:
        ok("风险等级枚举", "高/中（待核验）/低/不适用")
    else:
        fail("风险等级枚举", f"output-schema f5 = {f5}")

    severity_md = read_text("rules/severity.md")
    if "中高风险" in severity_md or "中/高" in severity_md:
        fail("等级定义自洽", "severity.md 仍出现未定义的「中高」等级")
    else:
        ok("等级定义自洽", "仅使用已定义三级")

    # 全库扫描「升级为/至中高」这类非法定级动作，防止回退
    bad_upgrade = []
    for path in sorted(ROOT.rglob("*.md")):
        if path.name == "MANIFEST.md":
            continue
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if stripped := line.strip():
                if stripped.startswith(">"):
                    continue
                if re.search(r"升级[为至][^，。；]{0,8}中高", line):
                    bad_upgrade.append(f"{path.relative_to(ROOT)}:{line_no}")
    if bad_upgrade:
        fail("升级动作合法", "出现非法定级：" + ", ".join(bad_upgrade))
    else:
        ok("升级动作合法", "无「升级为中高」类表述")

    if "判定结论与风险等级" in severity_md:
        ok("结论/等级语义区分", "severity.md 7.4 存在")
    else:
        fail("结论/等级语义区分", "缺少 severity.md 7.4")

    skill = read_text("SKILL.md")
    if "风险等级枚举：高 / 中（待核验）/ 低 / 不适用" in skill:
        ok("SKILL 枚举声明")
    else:
        fail("SKILL 枚举声明", "SKILL.md 第 5 节枚举声明缺失或被改写")


# ---------------------------------------------------------------- 6. 边界声明
def check_limitations() -> None:
    text = read_text("rules/limitations.md")
    items = re.findall(r"^\s*\d+\.\s+", text, re.M)
    if len(items) >= 7:
        ok("边界声明条数", f"{len(items)} 条")
    else:
        fail("边界声明条数", f"期望 ≥7，实际 {len(items)}")

    for rel in ["SKILL.md", "templates/review-report.md", "templates/issue-list-template.md"]:
        if "limitations" in read_text(rel):
            ok(f"边界声明引用 {rel}")
        else:
            fail(f"边界声明引用 {rel}", "未引用 rules/limitations.md")


# ---------------------------------------------------------------- 7. 占位符闭环
def check_placeholders() -> None:
    catalog: set[str] = set()
    for line in read_text("PORTING.md").splitlines():
        if line.startswith("|"):
            m = PLACEHOLDER_RE.search(line)
            if m and "`{{" in line:
                catalog.add(m.group(1))
    if not catalog:
        fail("占位符目录", "PORTING.md 未解析到占位符")
        return
    ok("占位符目录", f"{len(catalog)} 个")

    config = load_json("rules/config.json")
    runtime = set(config.get("placeholders", {}).get("runtime_required", []))
    missing = sorted(runtime - catalog)
    if missing:
        fail("运行期占位符登记", "未在 PORTING 目录登记：" + ", ".join(missing))
    else:
        ok("运行期占位符登记", f"{len(runtime)} 个")

    used: set[str] = set()
    for path in ROOT.rglob("*"):
        if path.suffix.lower() not in {".md", ".json", ".yaml"}:
            continue
        if path.name == "verify_skill.py":
            continue
        used |= set(PLACEHOLDER_RE.findall(path.read_text(encoding="utf-8")))
    known = catalog | {"SKILL_ROOT"}
    unknown = sorted(used - known)
    if unknown:
        warn("未登记占位符", ", ".join(unknown))
    else:
        ok("占位符全部登记")


# ---------------------------------------------------------------- 8. 断链章节引用
def check_stale_chapters() -> None:
    offenders = []
    for path in sorted(ROOT.rglob("*.md")):
        if path.name == "MANIFEST.md":
            continue
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith(">"):
                continue  # 溯源说明块
            if CHAPTER_RE.search(stripped):
                offenders.append(f"{path.relative_to(ROOT)}:{line_no}")
    if offenders:
        fail("断链章节引用", "正文仍引用旧章节号：" + ", ".join(offenders))
    else:
        ok("断链章节引用", "正文无旧章节号")


# ---------------------------------------------------------------- 9. 台账校验
def check_ledger(rel: str, expected: int = 187) -> None:
    path = Path(rel)
    if not path.is_absolute():
        path = ROOT / rel
    if not path.is_file():
        fail("覆盖台账", f"文件不存在：{rel}")
        return
    text = path.read_text(encoding="utf-8")
    rids = QUALIFIED_RE.findall(text)
    ids = [f"{s}-{l}{n}" for s, l, n in rids]
    if not ids:
        fail("覆盖台账", "未解析到任何规则编号")
        return
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        fail("台账编号唯一", "重复：" + ", ".join(dup[:10]))
    elif len(ids) < expected:
        fail("台账完整性", f"期望 ≥{expected} 行，实际 {len(ids)}")
    else:
        ok("台账完整性", f"{len(ids)} 行")
    if "结论" in text and "不适用" in text:
        ok("台账结论列")
    else:
        warn("台账结论列", "未识别到结论列")


# ---------------------------------------------------------------- 10. MANIFEST
def check_manifest() -> None:
    rel = "MANIFEST.md"
    if not (ROOT / rel).is_file():
        fail("MANIFEST", "文件不存在")
        return
    text = read_text(rel)
    m = re.search(r"共\s*(\d+)\s*个文件[，,]\s*合计\s*(\d+)\s*行", text)
    if not m:
        fail("MANIFEST 统计行", "缺少「共 N 个文件，合计 M 行」")
        return
    declared_files, declared_lines = int(m.group(1)), int(m.group(2))
    actual = [
        p for p in ROOT.rglob("*")
        if p.is_file()
        and p.suffix.lower() in {".md", ".json", ".yaml"}
        and p.name != "MANIFEST.md"
    ]
    actual_files = len(actual)
    actual_lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in actual)
    if (declared_files, declared_lines) != (actual_files, actual_lines):
        fail("MANIFEST 统计行",
             f"声明 {declared_files} 文件/{declared_lines} 行，实际 {actual_files} 文件/{actual_lines} 行")
    else:
        ok("MANIFEST 统计行", f"{actual_files} 文件 / {actual_lines} 行")


# ---------------------------------------------------------------- 11. 校验和
def compute_checksum() -> str:
    files = sorted(
        (p for p in ROOT.rglob("*")
         if p.is_file() and p.suffix.lower() in {".md", ".json", ".yaml"}),
        key=lambda p: p.relative_to(ROOT).as_posix().encode("utf-8"),
    )
    h = hashlib.sha256()
    for p in files:
        rel = p.relative_to(ROOT).as_posix().encode("utf-8")
        h.update(rel)
        h.update(b"\0")
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


# ---------------------------------------------------------------- 11. 运行产物
def check_run(run_dir: str) -> None:
    """校验一次运行产物的清单与问题记录（CON C1/C5）。"""
    sys.path.insert(0, str(ROOT / "guard"))
    try:
        from validate import validate_records, verify_output_hash
    except Exception as exc:  # noqa: BLE001
        fail("运行产物", f"无法加载 guard 校验模块：{exc}")
        return

    base = Path(run_dir)
    manifest_path = base / "run_manifest.json"
    issues_path = base / "issues.json"
    if not manifest_path.is_file():
        fail("运行清单", "缺少 run_manifest.json")
        return
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        fail("运行清单", f"JSON 解析失败：{exc}")
        return

    required = {"input_hash", "params_hash", "ruleset_checksum", "output_hash",
                "review_date", "stance", "profile"}
    missing = sorted(required - set(manifest))
    if missing:
        fail("运行清单字段", "缺少：" + ", ".join(missing))
    else:
        ok("运行清单字段", "7 项必备指纹与参数齐全")

    if not issues_path.is_file():
        warn("运行产物", "未找到 issues.json，跳过记录校验")
        return
    try:
        payload = json.loads(issues_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        fail("问题清单", f"JSON 解析失败：{exc}")
        return
    records = payload.get("issues", payload) if isinstance(payload, dict) else payload
    if not isinstance(records, list):
        fail("问题清单", "issues.json 结构应为数组或 {issues: [...]}")
        return
    errors = validate_records(records)
    if errors:
        fail("问题记录契约", "；".join(errors[:5]))
    else:
        ok("问题记录契约", f"{len(records)} 条通过 7 字段与枚举校验")

    core = {k: manifest[k] for k in ("input_hash", "params_hash", "ruleset_checksum")}
    claimed = str(manifest.get("output_hash", ""))
    ledger_path = base / "ledger.json"
    ledger = []
    if ledger_path.is_file():
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    mismatches = verify_output_hash(records, ledger, core, claimed)
    if mismatches:
        fail("产物指纹", "；".join(mismatches))
    else:
        ok("产物指纹", "output_hash 重算一致")


# ---------------------------------------------------------------- 12. 黄金集
GOLDEN_REQUIRED = {"case_id", "title", "materials", "params", "expected"}
GOLDEN_PARAMS = {"stance", "profile", "recall", "review_date", "rule_version", "locale"}
GOLDEN_CONCLUSIONS = {"符合", "存在风险", "待核验", "不适用"}
GOLDEN_SEVERITIES = {"高", "中（待核验）", "低", "不适用"}
GOLDEN_REF_RE = re.compile(r"^(RISK-[A-T]\d{2}|QTY-R\d{2}|PARAM-P\d{2})$")


def check_golden() -> None:
    """黄金集索引与用例：文件数一致、必备字段齐全、编号与枚举合法。"""
    try:
        index = load_json("evolve/golden/index.json")
    except Exception as exc:  # noqa: BLE001
        fail("黄金集索引一致性", str(exc))
        return

    case_dir = ROOT / "evolve" / "golden" / "cases"
    files = sorted(p.name for p in case_dir.glob("*.json"))
    entries = index.get("cases") or []
    listed = sorted(Path(str(e.get("file", ""))).name for e in entries)
    if files and files == listed and len(entries) == len(files):
        ok("黄金集索引一致性", f"{len(files)} 例")
    else:
        fail(
            "黄金集索引一致性",
            f"索引 {len(entries)} 条 / 文件 {len(files)} 个"
            f"（磁盘={','.join(files)}；索引={','.join(listed)}）",
        )

    problems = []
    rows_total = 0
    for name in files:
        case = json.loads((case_dir / name).read_text(encoding="utf-8"))
        missing = GOLDEN_REQUIRED - set(case)
        if missing:
            problems.append(f"{name} 缺字段 {','.join(sorted(missing))}")
        params = case.get("params") or {}
        lost = GOLDEN_PARAMS - set(params)
        if lost:
            problems.append(f"{name} 缺参数 {','.join(sorted(lost))}")
        rows = case.get("expected") or []
        rows_total += len(rows)
        seen = set()
        for i, row in enumerate(rows):
            rid = str(row.get("编号", "")).strip()
            if not GOLDEN_REF_RE.match(rid):
                problems.append(f"{name}[{i}] 编号非法 {rid}")
            if rid in seen:
                problems.append(f"{name}[{i}] 编号重复 {rid}")
            seen.add(rid)
            if row.get("结论") not in GOLDEN_CONCLUSIONS:
                problems.append(f"{name}[{i}] 结论非法")
            if row.get("风险等级") not in GOLDEN_SEVERITIES:
                problems.append(f"{name}[{i}] 等级非法")

    if problems:
        fail("黄金集用例字段", "；".join(problems[:6]))
    else:
        ok("黄金集用例字段", f"{rows_total} 行期望结论")


# ---------------------------------------------------------------- 13. 进化白名单
def check_evolve_whitelist() -> None:
    """A 类键必须在 config.json 中真实存在，且不得与不可变项交集。"""
    sys.path.insert(0, str(ROOT / "guard"))
    try:
        from evolve import ALLOWED_KEYS, classify_key
    except Exception as exc:  # noqa: BLE001
        fail("进化白名单可解析", f"无法加载 evolve：{exc}")
        return

    config = load_json("rules/config.json")

    def resolvable(dotted: str) -> bool:
        node = config
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return False
            node = node[part]
        return True

    unresolvable = sorted(k for k in ALLOWED_KEYS if not resolvable(k))
    misclassified = sorted(k for k in ALLOWED_KEYS if classify_key(k) != "A")
    if unresolvable or misclassified:
        fail(
            "进化白名单可解析",
            "配置中不存在：" + ",".join(unresolvable)
            + "；分级异常：" + ",".join(misclassified),
        )
    else:
        ok("进化白名单可解析", f"{len(ALLOWED_KEYS)} 个 A 类键")


# ---------------------------------------------------------------- 14. 人工对照
def _manual_module():
    sys.path.insert(0, str(ROOT / "guard"))
    import manual  # noqa: PLC0415
    return manual


def check_manual_fields() -> None:
    """187 条规则的可核对字段：可能后果（RISK 108）+ 关联风险（PARAM 63）必须齐全。"""
    try:
        module = _manual_module()
        stats = module.summary(module.load_rules(ROOT))
    except Exception as exc:  # noqa: BLE001
        fail("人工对照字段完整", "无法读取规则：" + str(exc))
        return
    expected = {"合同风险": 108, "数量配比": 16, "参数核实": 63}
    if (
        stats["total"] == 187
        and stats["counts"] == expected
        and stats["consequence_filled"] == 171
    ):
        ok("人工对照字段完整", "187 条；可能后果/影响 171 条")
    else:
        fail(
            "人工对照字段完整",
            "总数 %d；分布 %s；后果/影响 %d"
            % (stats["total"], stats["counts"], stats["consequence_filled"]),
        )


def check_manual_levels() -> None:
    """等级口径：RISK 必须有 高/中（待核验）/低，QTY 与 PARAM 不得预设等级。"""
    try:
        module = _manual_module()
        records = module.load_rules(ROOT)
    except Exception as exc:  # noqa: BLE001
        fail("人工对照等级口径", "无法读取规则：" + str(exc))
        return
    errors = [e for e in module.validate(records) if "等级" in e]
    if errors:
        fail("人工对照等级口径", "；".join(errors[:5]))
    else:
        levels = sum(1 for r in records if r.get("level", "").strip())
        ok("人工对照等级口径", "108 条风险等级合法；数量/参数不预设")


def check_manual_sheet() -> None:
    """人工对照表模板必须包含 15 列，顺序与列名固定。"""
    module = _manual_module()
    errors = module.validate_sheet(ROOT / "templates" / "manual-check-sheet.md")
    if errors:
        fail("人工对照表列一致", errors[0])
    else:
        ok("人工对照表列一致", "15 列")


# ---------------------------------------------------------------- main
def main() -> int:
    parser = argparse.ArgumentParser(description="结构一致性校验")
    parser.add_argument("--checksum", action="store_true", help="只输出规则集校验和")
    parser.add_argument("--ledger", help="额外校验覆盖台账 Markdown 文件")
    parser.add_argument("--run", help="校验一次审查输出目录（run_manifest.json + issues.json）")
    args = parser.parse_args()

    if args.checksum:
        print(compute_checksum())
        return 0

    if args.run:
        check_run(args.run)
        width = max(len(name) for name, _, _ in results)
        failed = 0
        for name, passed, detail in results:
            print(f"[{'PASS' if passed else 'FAIL'}] {name.ljust(width)}  {detail}")
            failed += 0 if passed else 1
        print("-" * 60)
        print(f"合计 {len(results)} 项，失败 {failed} 项")
        return 1 if failed else 0

    check_files()
    check_json()
    ids = check_rules()
    check_cross_refs(ids)
    check_enums()
    check_limitations()
    check_placeholders()
    check_stale_chapters()
    check_manifest()
    check_golden()
    check_evolve_whitelist()
    check_manual_fields()
    check_manual_levels()
    check_manual_sheet()
    if args.ledger:
        check_ledger(args.ledger)

    width = max(len(name) for name, _, _ in results)
    failed = 0
    for name, passed, detail in results:
        mark = "PASS" if passed else "FAIL"
        if not passed:
            failed += 1
        print(f"[{mark}] {name.ljust(width)}  {detail}")

    print("-" * 60)
    print(f"合计 {len(results)} 项，失败 {failed} 项")
    print(f"RULESET_CHECKSUM = {compute_checksum()}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
