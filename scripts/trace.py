#!/usr/bin/env python3
"""Generate docs/requirements/traceability.md from requirements, tests, git log and deferred.yml.

Standard library only (E-10, M2B-3). Never fails when tests are missing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
REQ_DIR = ROOT / "docs" / "requirements"
DEFERRED_FILE = REQ_DIR / "deferred.yml"
OUTPUT_FILE = REQ_DIR / "traceability.md"

SKIP_REQ_FILES = {"00-需求说明与模板.md", "CR-模板.md", "traceability.md"}

HEADING_RE = re.compile(
    r"^#{2,3}\s+((?:D-\d{2}-\d{2}|D-\d{2}|M[123]-\d{2}|X-\d{2}|E-\d{2}))\s+(.+)$"
)
AG_ROW_RE = re.compile(r"^\|\s*(AG-\d{2})\s+([^|]+?)\s*\|")
PRIORITY_RE = re.compile(r"`(P[012])`")
FULL_AC_RE = re.compile(r"\b((?:D-\d{2}-\d{2}|D-\d{2}|M[123]-\d{2}|X-\d{2}|E-\d{2}|AG-\d{2})-AC\d+)\b")
SHORT_AC_RE = re.compile(r"(?<![A-Za-z0-9_-])(AC\d+)\b")
REQ_TOKEN_RE = re.compile(r"\b(D-\d{2}-\d{2}|D-\d{2}|M[123]-\d{2}|X-\d{2}|E-\d{2}|AG-\d{2})\b")
TEST_AC_RE = re.compile(
    r"(?<![A-Za-z0-9])((?:D[-_]\d{2}[-_]\d{2}|D[-_]\d{2}|M[123][-_]\d{2}|X[-_]\d{2}|E[-_]\d{2}|AG[-_]\d{2})[-_]AC\d+)(?![A-Za-z0-9])"
)
TEST_REQ_RE = re.compile(
    r"(?<![A-Za-z0-9])(D[-_]\d{2}[-_]\d{2}|D[-_]\d{2}(?![-_]\d{2})|M[123][-_]\d{2}|X[-_]\d{2}|E[-_]\d{2}|AG[-_]\d{2})(?![0-9])"
)
PY_DEF_RE = re.compile(r"^\s*(?:async\s+)?def\s+(test_[A-Za-z0-9_]+)\s*\(")
JS_TEST_RE = re.compile(r"""^\s*(?:it|test)\s*\(\s*['"`]([^'"`]+)['"`]""")
BRACKET_RE = re.compile(r"\[([^\]]+)\]")


@dataclass
class Requirement:
    req_id: str
    title: str
    priority: str
    source_file: str
    acs: list[str] = field(default_factory=list)


def normalize_id(raw: str) -> str:
    return raw.replace("_", "-").upper()


def parse_priority(heading_rest: str) -> str:
    match = PRIORITY_RE.search(heading_rest)
    if match:
        return match.group(1)
    if "附加" in heading_rest:
        return "附加项"
    return "P0"


def clean_title(heading_rest: str) -> str:
    title = re.sub(r"[　\s]*`P[012]`.*$", "", heading_rest).strip()
    title = re.sub(r"[　\s]*附加项.*$", "", title).strip()
    return title or heading_rest.strip()


def parse_requirements() -> list[Requirement]:
    items: list[Requirement] = []
    seen: set[str] = set()
    for path in sorted(REQ_DIR.glob("*.md")):
        if path.name in SKIP_REQ_FILES:
            continue
        current: Requirement | None = None
        for line in path.read_text(encoding="utf-8").splitlines():
            h = HEADING_RE.match(line)
            if h:
                req_id, rest = h.group(1), h.group(2)
                # Skip top-level D subdomain group headers (## D-01 ..., ## D-02 ..., ## D-03 ..., ## D-04 ...)
                # except ## D-05 which has no sub-items.
                if line.startswith("## ") and re.fullmatch(r"D-0[1-4]", req_id):
                    current = None
                    continue
                if req_id not in seen:
                    current = Requirement(
                        req_id=req_id,
                        title=clean_title(rest),
                        priority=parse_priority(rest),
                        source_file=path.name,
                    )
                    items.append(current)
                    seen.add(req_id)
                else:
                    current = next(i for i in items if i.req_id == req_id)
                continue

            ag = AG_ROW_RE.match(line)
            if ag:
                req_id, title = ag.group(1), ag.group(2).strip()
                if req_id not in seen:
                    req = Requirement(
                        req_id=req_id,
                        title=title,
                        priority="附加项",
                        source_file=path.name,
                    )
                    items.append(req)
                    seen.add(req_id)
                current = None
                continue

            if current is None:
                continue

            found_full = FULL_AC_RE.findall(line)
            for ac in found_full:
                if ac.startswith(current.req_id + "-") and ac not in current.acs:
                    current.acs.append(ac)
            # Capture shorthand AC2/AC3 only on acceptance lines mentioning AC.
            if found_full or "验收" in line:
                for short_ac in SHORT_AC_RE.findall(line):
                    full = f"{current.req_id}-{short_ac}"
                    if full not in current.acs:
                        current.acs.append(full)
    return items


def parse_deferred() -> dict[str, str]:
    result: dict[str, str] = {}
    if not DEFERRED_FILE.exists():
        return result
    for raw in DEFERRED_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        req_id = key.strip()
        reason = value.strip().strip('"').strip("'")
        if req_id:
            result[req_id] = reason
    return result


def iter_test_files() -> list[Path]:
    files: list[Path] = []
    search_roots: list[Path] = []
    services_dir = ROOT / "services"
    if services_dir.exists():
        search_roots.extend(services_dir.glob("**/tests"))
    integ_dir = ROOT / "tests" / "integration"
    if integ_dir.exists():
        search_roots.append(integ_dir)
    web_dir = ROOT / "apps" / "web"
    if web_dir.exists():
        search_roots.extend(web_dir.glob("**/tests"))

    seen: set[Path] = set()
    for base in sorted(search_roots):
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path in seen:
                continue
            if path.suffix not in {".py", ".ts", ".js", ".cjs", ".mjs"}:
                continue
            if "node_modules" in path.parts or "__pycache__" in path.parts:
                continue
            seen.add(path)
            files.append(path)
    return files


def scan_tests() -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    ac_tests: dict[str, list[str]] = {}
    req_tests: dict[str, list[str]] = {}

    for path in iter_test_files():
        rel = path.relative_to(ROOT).as_posix()
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        current_case: str | None = None
        for line in lines:
            py_m = PY_DEF_RE.match(line)
            if py_m:
                current_case = py_m.group(1)
            else:
                js_m = JS_TEST_RE.match(line)
                if js_m:
                    current_case = js_m.group(1)

            ref = f"{rel}:{current_case}" if current_case else rel

            for raw_ac in TEST_AC_RE.findall(line):
                ac_id = normalize_id(raw_ac)
                ac_tests.setdefault(ac_id, [])
                if ref not in ac_tests[ac_id]:
                    ac_tests[ac_id].append(ref)
                req_id = ac_id.rsplit("-AC", 1)[0]
                req_tests.setdefault(req_id, [])
                if ref not in req_tests[req_id]:
                    req_tests[req_id].append(ref)

            for raw_req in TEST_REQ_RE.findall(line):
                req_id = normalize_id(raw_req)
                if current_case:
                    req_tests.setdefault(req_id, [])
                    if ref not in req_tests[req_id]:
                        req_tests[req_id].append(ref)

    return ac_tests, req_tests


def scan_first_commits() -> dict[str, str]:
    first_sha: dict[str, str] = {}
    try:
        out = subprocess.check_output(
            ["git", "log", "--reverse", "--format=%h\t%s"],
            cwd=ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.SubprocessError, OSError):
        return first_sha

    for line in out.splitlines():
        if "\t" not in line:
            continue
        sha, subject = line.split("\t", 1)
        for bracket in BRACKET_RE.findall(subject):
            for req_id in REQ_TOKEN_RE.findall(bracket.upper()):
                first_sha.setdefault(req_id, sha)
    return first_sha


def render_markdown(
    reqs: list[Requirement],
    ac_tests: dict[str, list[str]],
    req_tests: dict[str, list[str]],
    first_commits: dict[str, str],
    deferred: dict[str, str],
) -> tuple[str, dict[str, int], list[str]]:
    counts = {"已验证": 0, "已实现": 0, "已延期": 0, "未开始": 0}
    missing_p0_acs: list[str] = []

    lines = [
        "# 需求追踪矩阵",
        "",
        "> 由 `scripts/trace.py` 从需求、测试和提交记录生成。“已验证”表示找到了测试引用，是否通过请查实际运行记录。仅匹配到提交的标为“已实现”，其余按 `deferred.yml` 区分“已延期”和“未开始”。",
        "",
        "| 需求 | 优先级 | 状态 | 测试 | 首次提交 | 备注 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]

    for req in reqs:
        tests: list[str] = []
        for ac in req.acs:
            for t in ac_tests.get(ac, []):
                if t not in tests:
                    tests.append(t)
        for t in req_tests.get(req.req_id, []):
            if t not in tests:
                tests.append(t)

        sha = first_commits.get(req.req_id, "")
        defer_reason = deferred.get(req.req_id, "")

        if tests:
            status = "已验证"
            remark = defer_reason
        elif sha:
            status = "已实现"
            remark = defer_reason
        elif defer_reason:
            status = "已延期"
            remark = defer_reason
        else:
            status = "未开始"
            remark = ""

        counts[status] += 1

        if req.priority == "P0":
            for ac in req.acs:
                if not ac_tests.get(ac):
                    missing_p0_acs.append(ac)

        if len(tests) > 3:
            test_cell = "<br>".join(f"`{t}`" for t in tests[:3]) + f"<br>等共 {len(tests)} 项"
        elif tests:
            test_cell = "<br>".join(f"`{t}`" for t in tests)
        else:
            test_cell = "—"

        sha_cell = f"`{sha}`" if sha else "—"
        remark_cell = remark if remark else "—"
        lines.append(
            f"| {req.req_id} {req.title} | {req.priority} | {status} | {test_cell} | {sha_cell} | {remark_cell} |"
        )

    lines.extend(
        [
            "",
            "## 统计摘要",
            "",
            f"- 需求总数：{len(reqs)}",
            f"- 已验证：{counts['已验证']} · 已实现：{counts['已实现']} · 已延期：{counts['已延期']} · 未开始：{counts['未开始']}",
            f"- 未匹配到测试编号的 P0 验收标准：{len(missing_p0_acs)} 项",
            "",
            "## 待核对测试引用的 P0 验收标准",
            "",
        ]
    )
    if missing_p0_acs:
        for ac in missing_p0_acs:
            lines.append(f"- `{ac}`")
    else:
        lines.append("- 无（全部 P0 验收标准均已关联测试）")
    lines.append("")

    return "\n".join(lines), counts, missing_p0_acs


def main() -> int:
    reqs = parse_requirements()
    deferred = parse_deferred()
    ac_tests, req_tests = scan_tests()
    first_commits = scan_first_commits()
    content, counts, missing_p0_acs = render_markdown(reqs, ac_tests, req_tests, first_commits, deferred)
    OUTPUT_FILE.write_text(content, encoding="utf-8")
    print(
        f"Generated {OUTPUT_FILE.relative_to(ROOT)}: "
        f"total={len(reqs)} verified={counts['已验证']} implemented={counts['已实现']} "
        f"deferred={counts['已延期']} not_started={counts['未开始']} missing_p0_ac={len(missing_p0_acs)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
