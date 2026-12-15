"""Maintain the existing tables without regenerating the surrounding prose."""
from __future__ import annotations

import re
from datetime import date, timedelta

HOME, MAIN, ARCHIVE = "README.md", "CATALOG.md", "docs/CATALOG-归档.md"
FEATURES, DATES = "docs/作品特征索引.md", "docs/日期索引.md"
INDEXES = (HOME, MAIN, ARCHIVE, FEATURES, DATES)
WORK, DIARY = "电子大刘作品", "电子大刘日记"
START = date(2026, 3, 28)
FILENAME = re.compile(r"^(\d{4}-\d\d-\d\d)_\d{6}_(.+)\.txt$")
LINK = re.compile(r"^\| \[.*?\]\((?:\.\./)?电子大刘作品/(.+?\.txt)\) \| ")


def replace_once(text, old, new):
    if not old or text.count(old) != 1:
        raise ValueError("目录格式发生变化，保留断点；请检查表头和连续表格")
    return text.replace(old, new, 1)


def catalog_rows(text):
    lines = [line for line in text.splitlines() if line.startswith("| [") and "电子大刘作品/" in line]
    if not lines or any(not LINK.match(line) for line in lines):
        raise ValueError("未识别作品列表")
    return lines


def date_index(text, day, filename, title, diaries):
    # Preserve all pre-existing rows (including private entries and same-day editions).
    lines = text.splitlines()
    dates = {
        line[2:12]: i for i, line in enumerate(lines) if re.match(r"^\| \d{4}-\d\d-\d\d \| ", line)
    }
    if not dates or START.isoformat() not in dates:
        raise ValueError("日期索引起点缺失")
    cursor = date.fromisoformat(max(dates))
    end = max(cursor, date.fromisoformat(day))
    while cursor < end:
        cursor += timedelta(days=1)
        if cursor.day == 1:
            lines.extend(
                [
                    "",
                    f"## {cursor:%Y-%m}",
                    "",
                    "| 日期 | 作品 | 日记 | 状态 |",
                    "|------|------|------|------|",
                ]
            )
        dates[str(cursor)] = len(lines)
        lines.append(f"| {cursor} | 缺失 | 缺失 | 两者都缺 |")
    gaps = []
    for offset in range((end - START).days + 1):
        key = str(START + timedelta(days=offset))
        if key not in dates:
            raise ValueError("日期索引不连续：" + key)
        i = dates[key]
        _, _, story, _, _, _ = [part.strip() for part in lines[i].split("|")]
        if key == day:
            if story not in ("缺失", "—"):
                raise ValueError("日期索引已有作品，需人工核对：" + key)
            story = f"[{title}](../{WORK}/{filename})"
        diary = f"[日记](../{DIARY}/{key}.txt)" if key in diaries else "缺失"
        absent = story in ("缺失", "—")
        status = ("两者都缺" if absent else "缺日记") if diary == "缺失" else ("缺作品" if absent else "齐全")
        if status != "齐全":
            gaps.append(key)
        lines[i] = f"| {key} | {story} | {diary} | {status} |"
    total = (end - START).days + 1
    stats = f"自 {START} 日记开始至 {end}，共 {total} 天，"
    stats += (
        f"其中 {total-len(gaps)} 天日记与作品齐全，{len(gaps)} 天尚有缺失：" + "、".join(gaps) + "。"
        if gaps
        else "日记与作品全部齐全。"
    )
    if len(lines) < 6 or "最新日期为" not in lines[4] or not lines[5].startswith("自 2026-03-28 "):
        raise ValueError("日期索引表头不兼容")
    lines[4] = re.sub(r"最新日期为 \d{4}-\d\d-\d\d", f"最新日期为 {end}", lines[4])
    lines[5] = stats
    return "\n".join(lines) + "\n"


def build(before, item, diaries):
    filename, body, prompt, summary, features = item
    day, title = FILENAME.fullmatch(filename).groups()
    out = dict(before)
    old, top, archived = [catalog_rows(before[k]) for k in (MAIN, HOME, ARCHIVE)]
    if len(old) != 30 or top != old[:10]:
        raise ValueError("首页与目录不一致或主目录不是 30 篇，停止发布")
    rows = old + [s.replace("](../电子大刘作品/", "](电子大刘作品/", 1) for s in archived]
    new = f"| [{title}]({WORK}/{filename}) | {prompt} | {summary} | {day} |"
    rows.append(new)
    names = [LINK.match(row)[1] for row in rows]
    if len(set(names)) != len(names) or any(not FILENAME.fullmatch(n) for n in names):
        raise ValueError("重复或格式异常的目录路径")
    rows.sort(key=lambda row: LINK.match(row)[1][:17], reverse=True)
    out[HOME] = replace_once(before[HOME], "\n".join(top), "\n".join(rows[:10]))
    out[MAIN] = replace_once(before[MAIN], "\n".join(old), "\n".join(rows[:30]))
    moved = [s.replace("](电子大刘作品/", "](../电子大刘作品/", 1) for s in rows[30:]]
    out[ARCHIVE] = replace_once(before[ARCHIVE], "\n".join(archived), "\n".join(moved))
    out[ARCHIVE] = re.sub(
        r"\d{4}-\d\d-\d\d 及以前", LINK.match(moved[0])[1][:10] + " 及以前", out[ARCHIVE], count=1
    )
    prior = [s for s in before[FEATURES].splitlines() if s.startswith("| 20")]
    row = "| " + " | ".join([day, title, *features]) + " |"
    if any(s.startswith("| " + day + " |") for s in prior) or row.count("|") != 10:
        raise ValueError("作品特征索引冲突")
    out[FEATURES] = replace_once(
        before[FEATURES], "\n".join(prior), "\n".join(sorted(prior + [row]))
    )
    out[DATES] = date_index(before[DATES], day, filename, title, diaries)
    out[f"{WORK}/{filename}"] = body
    return out
