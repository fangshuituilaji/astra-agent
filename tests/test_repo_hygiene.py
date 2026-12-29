from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REMOVED_NOISE_DIRS = ("prototypes", "设计图")
SCREENSHOT_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})


def find_worktree_root_screenshots(worktrees_dir: Path) -> list[Path]:
    """Return direct child screenshot files under worktrees_dir without recursing."""
    worktrees_dir = Path(worktrees_dir)
    if not worktrees_dir.is_dir():
        return []
    return sorted(
        child
        for child in worktrees_dir.iterdir()
        if child.is_file() and child.suffix.lower() in SCREENSHOT_EXTENSIONS
    )


class FindWorktreeRootScreenshotsTests(unittest.TestCase):
    def test_returns_empty_when_directory_missing_or_not_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            missing_dir = base / "missing-worktrees"
            self.assertEqual(find_worktree_root_screenshots(missing_dir), [])

            file_path = base / "not-a-dir.png"
            file_path.write_bytes(b"png")
            self.assertEqual(find_worktree_root_screenshots(file_path), [])

    def test_detects_only_direct_child_screenshots_and_ignores_subdirectories(self):
        with tempfile.TemporaryDirectory() as tmp:
            worktrees_dir = Path(tmp) / ".worktrees"
            worktrees_dir.mkdir()

            expected_names = (
                "banner.webp",
                "capture.png",
                "photo.jpg",
                "preview.jpeg",
                "uppercase.PNG",
            )
            for name in expected_names:
                (worktrees_dir / name).write_bytes(b"img")

            for non_screenshot in ("notes.txt", "README.md"):
                (worktrees_dir / non_screenshot).write_text("text", encoding="utf-8")

            # A directory whose name ends with an image suffix must not be treated as a file.
            (worktrees_dir / "folder.png").mkdir()

            feature_a = worktrees_dir / "feature-a"
            feature_a.mkdir()
            (feature_a / "demo.png").write_bytes(b"nested")

            feature_b_nested = worktrees_dir / "feature-b" / "nested"
            feature_b_nested.mkdir(parents=True)
            (feature_b_nested / "shot.jpg").write_bytes(b"nested")

            found = find_worktree_root_screenshots(worktrees_dir)
            expected = sorted(worktrees_dir / name for name in expected_names)
            self.assertEqual(found, expected)


class RepoHygieneTests(unittest.TestCase):
    def _require_git_worktree(self) -> str:
        git = shutil.which("git")
        if not git:
            self.skipTest("git 不可用")
        proc = subprocess.run(
            [git, "rev-parse", "--is-inside-work-tree"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        if proc.returncode != 0:
            self.skipTest("当前目录不是 Git 工作区")
        return git

    def test_git_tracks_no_removed_noise_directories(self):
        git = self._require_git_worktree()
        listed = subprocess.run(
            [git, "-c", "core.quotePath=false", "ls-files", "--", *REMOVED_NOISE_DIRS],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(listed.returncode, 0, listed.stderr)
        tracked = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
        self.assertEqual(tracked, [], f"Git 仍跟踪应清理的历史目录：{tracked}")

    def test_removed_noise_directories_absent_from_workspace(self):
        existing = [
            name
            for name in REMOVED_NOISE_DIRS
            if (ROOT / name).exists() or (ROOT / name).is_symlink()
        ]
        self.assertEqual(existing, [], f"工作区仍存在应清理的历史目录：{existing}")

    def test_worktrees_root_contains_no_loose_screenshots(self):
        worktrees_dir = ROOT / ".worktrees"
        if not worktrees_dir.is_dir():
            return
        self.assertEqual(
            find_worktree_root_screenshots(worktrees_dir),
            [],
            ".worktrees 根目录不应包含散落截图文件",
        )

    def test_gitignore_ignores_worktrees_directory(self):
        git = self._require_git_worktree()
        for relative in (".worktrees/dummy.png", ".worktrees/feature-a/demo.png"):
            result = subprocess.run(
                [git, "check-ignore", "-q", "--no-index", relative],
                cwd=ROOT,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 0, f"{relative} 必须被 .gitignore 忽略")


if __name__ == "__main__":
    unittest.main()
