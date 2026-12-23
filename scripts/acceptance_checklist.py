"""Check the acceptance IDs and print a cumulative, untested report for one Tag."""

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ACCEPTANCE = ROOT / "docs/acceptance"
CRITERIA = ACCEPTANCE / "acceptance-criteria.md"
ID = r"(?:M[1-6]|NFR|DOD|EDU|REL)-\d{2}|ARCH-[1-5]"
REFERENCES = re.compile(rf"(?<![A-Za-z0-9])(?:{ID})(?!\d)")
TAG = re.compile(r"v0\.1\.0-m([1-6])(?:-r(?:[2-9]|[1-9]\d+))?")


def read_cases(source):
    """Yield (first milestone, ID, priority or gate, description) from the contract."""
    for line in source.splitlines():
        if line.startswith("| "):
            cells = [s.strip() for s in line.strip("|").split("|")]
            key = cells[0]
            if not re.fullmatch(ID, key):
                continue
            if key.startswith("M"):
                _, level, action, _, _ = cells
                yield int(key[1]), key, level, action
            elif key.startswith("NFR"):
                _, stage, level, action, _ = cells
                yield int(stage.removeprefix("M")), key, level, action
            elif key.startswith(("ARCH", "REL")):
                yield (1 if key.startswith("ARCH") else 6), key, key.split("-")[0], cells[1]
        elif match := re.fullmatch(r"- \*\*(DOD-\d\d)\*\* (.+)", line):
            yield 1, match[1], "DOD", match[2].split("。")[0]
        elif match := re.fullmatch(r"### (EDU-\d\d) · M([1-6]) (.+)", line):
            yield int(match[2]), match[1], "EDU", match[3]


def validate(cases):
    ids = set()
    for stage, key, level, _ in cases:
        if key in ids:
            raise ValueError(f"重复编号 {key}")
        if stage not in range(1, 7) or level not in {"P0", "P1", "P2", "ARCH", "DOD", "EDU", "REL"}:
            raise ValueError(f"非法阶段或级别 {key}")
        ids.add(key)

    plan = ROOT / "docs/product/mvp-plan.md"
    ranges = re.findall(r"M([1-6])-(\d\d)～M\1-(\d\d)", plan.read_text(encoding="utf-8"))
    if sorted(r[0] for r in ranges) != list("123456"):
        raise ValueError("MVP 计划应逐阶段列出用例区间")
    expected = {f"M{stage}-{i:02}" for stage, a, b in ranges for i in range(int(a), int(b) + 1)}
    for prefix, count in (("ARCH", 5), ("DOD", 5), ("EDU", 3), ("REL", 6), ("NFR", 14)):
        width = 1 if prefix == "ARCH" else 2
        expected.update(f"{prefix}-{i:0{width}}" for i in range(1, count + 1))
    if ids != expected:
        raise ValueError(f"标准与里程碑清单不符 {sorted(ids ^ expected)}")

    paths = [plan, CRITERIA, plan.with_name("vision.md"), ROOT / "ROADMAP.md",
             ACCEPTANCE / "fixtures.md", *ROOT.glob("docs/adr/*.md"), *ROOT.glob("*/*/README.md")]
    for path in paths:
        missing = set(REFERENCES.findall(path.read_text(encoding="utf-8"))) - ids
        if missing:
            raise ValueError(f"{path.name} 引用未定义编号 {sorted(missing)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", nargs="?", help="v0.1.0-m1 … v0.1.0-m6, optionally with -r2 etc.")
    args = parser.parse_args()
    cases = list(read_cases(CRITERIA.read_text(encoding="utf-8")))
    validate(cases)
    if not args.tag:
        for n in range(1, 7):
            due = [c for c in cases if c[0] <= n]
            counts = [sum(c[2] == level for c in due) for level in ("P0", "P1", "P2")]
            print(f"M{n} 累计 {len(due)} 项，含功能与 NFR 的 P0/P1/P2 {counts}")
        return
    match = TAG.fullmatch(args.tag)
    if not match:
        parser.error("请使用有效的验收 Tag 格式")
    template = (ACCEPTANCE / "reports/TEMPLATE.md").read_text(encoding="utf-8")
    if template.count("<!-- CASES -->") != 1 or "{{TAG}}" not in template:
        raise ValueError("模板缺少 Tag 或唯一的用例占位符")
    rows = [f"| {key} | {level} | {title} | 未测 | |"
            for stage, key, level, title in cases if stage <= int(match[1])]
    print(template.replace("{{TAG}}", args.tag).replace("<!-- CASES -->", "\n".join(rows)), end="")


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        sys.exit(str(error))
