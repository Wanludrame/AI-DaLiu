"""Run with python -I -X utf8 test_story.py. Uses no network, real CLI or project writes."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import story as app
import archive

DAY = "2027-01-01"


def plan():
    return {
        "title": "窗下的航程",
        "seed": "把潮水抵达一扇窗户之前的最后十分钟，卖给住在远处的人。",
        "features": ["沙洲", "钟表匠", "书信", "潮水与位置", "交换", "幽默", "搬动椅子"],
        "contract": "修理店老板为了保住自己的临街门面，拒绝了一笔交易，发现对方原来另有打算。",
        "beats": ["一位来客问起一座钟的价钱，带走一把旧椅子。"] * 5,
    }


def segment(n):
    return "".join(f"第{n}次，海边的行人指着第{i}号船。" for i in range(106)) + "\n" + app.END


def model(prompt):
    if "只输出一个 JSON 对象" in prompt:
        return json.dumps(plan())
    match = re.search(r"第 (\d)/5 次交付", prompt)
    if match:
        return segment(int(match[1]))
    return json.dumps({"ok": True, "summary": "潮水从沙洲上退了下去，远处的那艘小船依然停在原地。" * 10})


class StoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="local fiction ")
        self.addCleanup(temp.cleanup)
        root = self.root = Path(temp.name) / "本地样本"
        for folder in [app.DIARY, app.WORK, "docs"]:
            (root / folder).mkdir(parents=True)
        self.save(".gitattributes", "* text=auto eol=lf\n")
        self.save(".gitignore", "scripts/.story-work/\n")
        self.save(f"{app.DIARY}/{DAY}.txt", "[今日素材] 这只是一个本地用例。" * 12)
        self.save(app.FEATURES, "表头\n| 2026-12-31 | 旧作 | 海湾 | 演员 | 日记 | 出游 | 距离 | 宁静 | 问答 |\n")
        rows = []
        for i in range(32):
            d = date(2026, 12, 31) - timedelta(i)
            rows.append(f"| [旧作{i}](电子大刘作品/{d}_120000_旧作{i}.txt) | 提示 | 介绍 | {d} |")
        self.save(archive.HOME, "保留上文\n" + "\n".join(rows[:10]) + "\n保留下文\n")
        self.save(archive.MAIN, "表头\n" + "\n".join(rows[:30]) + "\n")
        self.save(
            archive.ARCHIVE,
            "2026-11-30 及以前\n" + "\n".join(rows[30:]).replace("](电子", "](../电子") + "\n",
        )
        dates = [
            "头",
            "",
            "头",
            "",
            "最新日期为 2026-12-31",
            "自 2026-03-28 日记开始",
            "| 2026-03-10 | 未公开 | 未开始 | 早期 |",
        ]
        d = app.START
        while d <= date(2026, 12, 31):
            dates.append(f"| {d} | 旧稿 | 缺失 | 缺日记 |")
            d += timedelta(1)
        self.save(archive.DATES, "\n".join(dates) + "\n")

    def save(self, name, text):
        (self.root / name).write_bytes(text.encode())

    def make_git(self):
        git = lambda *args: app.git(self.root, *args)
        git("init", "-q", "-b", "master")
        git("config", "user.name", "Local Test")
        git("config", "user.email", "test@example.invalid")
        git("config", "commit.gpgsign", "false")
        git("config", "core.hooksPath", str(self.root / "empty-hooks"))
        git("add", "--", ".")
        git("commit", "-qm", "test fixture")
        remote = self.root.parent / "offline.git"
        git("init", "--bare", "-q", "-b", "master", str(remote))
        git("remote", "add", "origin", str(remote))
        git("push", "-q", "-u", "origin", "master")
        return git

    def draft(self):
        return app.generate(self.root, DAY, model, lambda _: None)

    def test_read_only_and_gaps(self):
        self.save("电子大刘日记/2026-12-30.txt", "有日记")
        today = date.fromisoformat(DAY)
        self.assertEqual(app.queue(self.root, today, 3), ([DAY, "2026-12-30"], ["2026-12-31"], []))
        self.save("电子大刘作品/" + DAY + "_123456_今天.txt", "日" * 9000)
        self.assertEqual(app.queue(self.root, today, 3)[0], ["2026-12-30"])
        self.save("电子大刘作品/2026-12-30_125959_旧稿.txt", "未完成")
        self.assertEqual(app.queue(self.root, today, 3), ([], ["2026-12-31"], ["2026-12-30"]))
        self.assertFalse(app.state(self.root).exists())

    def test_lock_released(self):
        with app.locked(self.root):
            with self.assertRaises(RuntimeError):
                with app.locked(self.root):
                    self.fail("overlap")
        with app.locked(self.root):
            pass

    def test_timeout_then_resume_and_invalidate_later_sections(self):
        calls = []
        waits = []

        def fail_third(p):
            calls.append(p)
            if "第 3/5 次交付" in p:
                raise TimeoutError("fixture timeout")
            return model(p)

        with self.assertRaises(TimeoutError):
            app.generate(self.root, DAY, fail_third, waits.append)
        self.assertEqual(waits, [15, 60])
        self.assertEqual(len(calls), 6)
        self.assertFalse(app.stories(self.root, DAY))
        self.assertEqual(len(list(app.state(self.root).rglob("part-*.json"))), 2)
        resumed = []

        def track(p):
            resumed.append(p)
            return model(p)

        item = app.generate(self.root, DAY, track, waits.append)
        self.assertEqual(len(resumed), 4)
        self.assertIn("第 3/5 次交付", resumed[0])
        self.assertNotIn(app.END, item[1])
        self.assertIn("[提示词]", item[1])
        self.assertIn("窗下的航程", item[0])
        second = next(app.state(self.root).rglob("part-2.json"))
        cached = json.loads(app.load(second))
        cached["reply"] = cached["reply"].replace("行人", "游人", 1)
        app.save_json(second, cached)
        resumed.clear()
        app.generate(self.root, DAY, track, waits.append)
        self.assertEqual(len(resumed), 4)
        self.assertIn("游人", resumed[0])
        self.save(f"{app.DIARY}/{DAY}.txt", "[今日素材] 内容有改动。" * 13)
        resumed.clear()
        app.generate(self.root, DAY, track, waits.append)
        self.assertEqual(len(resumed), 7)

    def test_format_constraints_and_review_rejection(self):
        for bad in ("无尾标记", "篇幅不足。" + app.END, segment(1), "### 第一段\n" + segment(2)):
            with self.assertRaises(app.Invalid):
                app.validate_part(bad, [segment(1)], 1400, 2300, "测试")
        for title in ["..\\错误", "重名", "<注入>", "题|名", "第一行\n第二行"]:
            with self.assertRaises(app.Invalid):
                app.validate_plan(json.dumps(dict(plan(), title=title)), {"重名"}, [], DAY)

        def review_no(p):
            if "核对完整小说" in p:
                return json.dumps({"ok": False, "section": 2, "issue": "第二段与第四段地点不符"})
            if "只修订第 2 段" in p:
                return segment(6)
            return model(p)

        with self.assertRaisesRegex(RuntimeError, "复核"):
            app.generate(self.root, DAY, review_no, lambda _: None)
        self.assertTrue(list(app.state(self.root).rglob("review-needed.json")))
        self.assertFalse(app.stories(self.root, DAY))

    def test_single_repair_without_rewriting_the_rest(self):
        requests = []

        def revision(prompt):
            requests.append(prompt)
            if "只修订第 2 段" in prompt:
                return segment(6)
            if "核对完整小说" in prompt and "第6次，" not in prompt:
                return json.dumps({"ok": False, "section": 2, "issue": "第二段地点不符"})
            return model(prompt)

        item = app.generate(self.root, DAY, revision, lambda _: None)
        self.assertEqual(len(requests), 9)
        self.assertIn("第6次，", item[1])
        self.assertNotIn("第2次，", item[1])
        self.assertEqual(item[1], app.generate(self.root, DAY, self.fail, lambda _: None)[1])
        self.assertFalse(list(app.state(self.root).rglob("review-needed.json")))

    def test_invalid_or_truncated_segment_retries_only_one_stage(self):
        attempts = []

        def flaky(prompt):
            if "第 4/5 次交付" in prompt:
                attempts.append(prompt)
                if len(attempts) == 1:
                    return segment(4).removesuffix(app.END)
            return model(prompt)

        draft = app.generate(self.root, DAY, flaky, self.fail)
        self.assertEqual(len(attempts), 2)
        self.assertIn("缺少段尾标记", attempts[1])
        self.assertEqual(draft[1].count("第4次，海边的行人指着第0号船。"), 1)

    def test_retroactive_gap_respects_neighbors_and_existing_top_ten(self):
        day = "2026-10-20"
        value = json.dumps(plan())
        left = ["2026-10-19", "甲", "北", "人", "甲", "潮", "交换", "甲", "甲"]
        right = ["2026-10-21", "乙", "南", "人", "乙", "盐", "交换", "乙", "乙"]
        with self.assertRaises(app.Invalid):
            app.validate_plan(value, set(), [left, right], day)
        before = {k: app.load(self.root / k) for k in app.INDEXES}
        before[archive.DATES] = before[archive.DATES].replace(
            f"| {day} | 旧稿 | 缺失 | 缺日记 |", f"| {day} | 缺失 | 缺失 | 两者都缺 |"
        )
        item = self.draft()
        name = item[0].replace(DAY, day)
        out = app.build(before, (name, *item[1:]), {day})
        self.assertEqual(out[archive.HOME], before[archive.HOME])
        self.assertEqual(out[archive.MAIN], before[archive.MAIN])
        self.assertIn("](../电子大刘作品/" + name, out[archive.ARCHIVE])
        self.assertIn(name, out[archive.DATES])
        self.assertIn("旧作0", out[archive.MAIN])
        self.assertLess(out[app.FEATURES].index(day), out[app.FEATURES].index("2026-12-31"))

    def test_user_draft_is_not_replaced(self):
        manual = app.state(self.root) / DAY / "manual"
        manual.mkdir(parents=True)
        (manual / "plan.txt").write_text("已有大纲", encoding="utf8")
        with self.assertRaisesRegex(RuntimeError, "交互稿件"):
            app.generate(self.root, DAY, self.fail, self.fail)
        self.assertFalse(app.stories(self.root, DAY))

    def test_ignored_filename_does_not_change_indexes(self):
        self.save(".gitignore", "scripts/.story-work/\n电子大刘作品/*_窗下的航程.txt\n")
        self.make_git()
        before = app.load(self.root / archive.HOME)
        with self.assertRaisesRegex(RuntimeError, "忽略规则"):
            app.prepare(self.root, DAY, self.draft(), True)
        self.assertEqual(app.load(self.root / archive.HOME), before)
        self.assertFalse(app.journal_path(self.root).exists())

    def test_branch_and_editor_guard(self):
        git = self.make_git()
        git("switch", "-c", "user-branch")
        with self.assertRaisesRegex(RuntimeError, "master"):
            app.preflight(self.root, True)
        self.save(archive.MAIN, "用户手改")
        with self.assertRaisesRegex(RuntimeError, "未提交"):
            app.preflight(self.root, False)

    def test_conflicting_changes_are_never_overwritten(self):
        self.make_git()
        item = self.draft()
        app.prepare(self.root, DAY, item, False)
        self.save(archive.HOME, "个人修改")
        with self.assertRaisesRegex(RuntimeError, "其他人"):
            app.complete(self.root, False)
        self.assertEqual(app.load(self.root / archive.HOME), "个人修改")
        self.assertFalse(app.stories(self.root, DAY))
        with self.assertRaisesRegex(RuntimeError, "发布模式"):
            app.complete(self.root, True)

    def test_replay_partial_local_archive(self):
        git = self.make_git()
        item = self.draft()
        head = git("rev-parse", "HEAD")
        app.prepare(self.root, DAY, item, False)
        job = json.loads(app.load(app.journal_path(self.root)))
        self.save(archive.HOME, job["files"][archive.HOME])
        app.complete(self.root, False)
        app.complete(self.root, False)
        self.assertEqual(len(app.stories(self.root, DAY)), 1)
        self.assertEqual(git("rev-parse", "HEAD"), head)
        self.assertIn("保留下文", app.load(self.root / archive.HOME))
        self.assertIn("## 2027-01", app.load(self.root / archive.DATES))
        self.assertIn("未公开", app.load(self.root / archive.DATES))
        self.assertIn("2027-01-01.txt) | 齐全", app.load(self.root / archive.DATES))
        for f, k in [(archive.HOME, 10), (archive.MAIN, 30), (archive.ARCHIVE, 3)]:
            self.assertEqual(len(archive.catalog_rows(app.load(self.root / f))), k)
        self.assertEqual(git("diff", "--cached", "--name-only"), "")

    def test_publish_retry_to_offline_repo_only(self):
        git = self.make_git()
        item = self.draft()
        self.save("unrelated.txt", "unrelated")
        git("add", "unrelated.txt")
        real = git("remote", "get-url", "origin")
        git("remote", "set-url", "--push", "origin", str(self.root.parent / "missing.git"))
        app.prepare(self.root, DAY, item, True)
        with self.assertRaisesRegex(RuntimeError, "push"):
            app.complete(self.root, True)
        self.assertTrue(app.journal_path(self.root).exists())
        head = git("rev-parse", "HEAD")
        self.assertEqual(git("diff", "--cached", "--name-only"), "unrelated.txt")
        git("remote", "set-url", "--push", "origin", real)
        app.complete(self.root, True)
        self.assertEqual(git("rev-parse", "origin/master"), head)
        self.assertEqual(git("rev-parse", "HEAD"), head)
        self.assertFalse(app.journal_path(self.root).exists())
        self.assertNotIn("unrelated.txt", git("ls-tree", "-r", "--name-only", head))

    def test_cli_no_tools_and_error_classification(self):
        with patch.object(shutil, "which", return_value="claude"), patch.object(
            subprocess, "run"
        ) as run:
            run.return_value = subprocess.CompletedProcess([], 0, b'{"result":"ok"}', b"")
            self.assertEqual(app.invoke("private prompt"), "ok")
            cmd = run.call_args.args[0]
            self.assertEqual(cmd[cmd.index("--tools") + 1], "")
            self.assertNotIn("private prompt", cmd)
            run.return_value = subprocess.CompletedProcess(
                [], 1, b"API Error: Stream idle timeout", b""
            )
            with self.assertRaises(ConnectionError):
                app.invoke("test")
            run.return_value = subprocess.CompletedProcess([], 1, b"", b"unauthorized")
            with self.assertRaises(RuntimeError):
                app.invoke("test")


if __name__ == "__main__":
    unittest.main(verbosity=2)
