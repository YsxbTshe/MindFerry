"""A session-scoped read-only project or repository snapshot."""

import os
import re
import shutil
import subprocess as sp
import tempfile
import uuid
from pathlib import Path
from urllib.parse import urlsplit

SKIP = {
    "node_modules",
    "__pycache__",
    "build",
    "dist",
    "venv",
    "target",
    "vendor",
    "windows",
    "programdata",
    "appdata",
    "program files",
}
EXT = set(
    "md txt py cpp c cc cxx cs h hpp java html css js jsx mjs ts tsx vue sh ps1 rs go sql json toml yaml yml ini xml csv rb php swift kotlin kt dart r tex ipynb log".split()
)
SECRET = re.compile(
    r"(^|[/_.-])(secrets?|credentials?|tokens?|passwords?|private[-_]?key|id_rsa|auth|api[-_]?key|settings\.bin)([/_.-]|$)",
    re.I,
)


def repository(url, branch=""):
    link = url.strip().removesuffix("/").removesuffix(".git")
    if not re.fullmatch(
        r"https://(?:github\.com|gitlab\.com|gitee\.com)/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,149}",
        link,
    ):
        raise ValueError(
            "请使用 GitHub、GitLab 或 Gitee 的 HTTPS 仓库主页地址，不含密钥或子路径。"
        )
    b = branch.strip()
    if b and (
        not re.fullmatch(r"[\w][\w./-]{0,149}", b)
        or ".." in b
        or "//" in b
        or b.endswith(("/", "."))
    ):
        raise ValueError("分支名无效，请输入 main 或留空使用默认分支。")
    return link, b


def skipped(p):
    return (
        p.name.startswith(".")
        or p.name.lower() in SKIP
        or p.is_symlink()
        or p.is_junction()
        or SECRET.search(p.name)
    )


class Place:
    def __init__(self, root, url="", branch="", holder=None):
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir() or self.root.parent == self.root:
            raise ValueError("请选择一个具体的项目文件夹。")
        self.key = uuid.uuid4().hex
        self.url = url
        self.branch = branch
        self.holder = holder
        self.label = url.split("://")[-1] if url else self.root.name
        self.files = []
        self.truncated = False
        self.chosen = []
        visits = 0
        for folder, dirs, files in os.walk(self.root, followlinks=False):
            base = Path(folder)
            visits += 1
            dirs[:] = sorted(n for n in dirs if not skipped(base / n))
            if visits > 1000 or len(self.files) >= 1500:
                self.truncated = True
                break
            for name in sorted(files):
                p = base / name
                try:
                    if (
                        not skipped(p)
                        and p.suffix.lower()[1:] in EXT
                        and p.is_file()
                        and p.stat().st_size <= 240000
                    ):
                        self.files.append(p.relative_to(self.root).as_posix())
                except OSError:
                    continue
                if len(self.files) >= 1500:
                    self.truncated = True
                    break

    @classmethod
    def remote(cls, url, branch=""):
        import router

        link, b = repository(url, branch)
        exe = shutil.which("git.exe")
        if not exe:
            raise ValueError("请先安装 Git for Windows。")
        holder = tempfile.TemporaryDirectory(
            prefix="MindFerryRepo-", ignore_cleanup_errors=True
        )
        root = Path(holder.name)
        env = dict(
            os.environ,
            GIT_TERMINAL_PROMPT="0",
            GCM_INTERACTIVE="Never",
            GIT_LFS_SKIP_SMUDGE="1",
            GIT_ALLOW_PROTOCOL="https",
        )
        router.codex_proxy(env, (urlsplit(link).hostname,))
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        cmd = [
            exe,
            "-c",
            "core.hooksPath=NUL",
            "-c",
            "core.symlinks=false",
            "-c",
            "http.followRedirects=false",
            "clone",
            "--no-tags",
            "--depth",
            "1",
            "--single-branch",
        ]
        if b:
            cmd += ["--branch", b]
        try:
            sp.run(
                [*cmd, "--", link + ".git", "snapshot"],
                cwd=root,
                env=env,
                stdin=sp.DEVNULL,
                stdout=sp.DEVNULL,
                stderr=sp.DEVNULL,
                creationflags=sp.CREATE_NO_WINDOW,
                timeout=110,
                check=True,
            )
            return cls(root / "snapshot", link, b, holder)
        except (sp.SubprocessError, OSError):
            holder.cleanup()
            raise ValueError(
                "仓库读取失败，请确认分支、网络及本机 Git 登录权限。不要把令牌写在链接里。"
            ) from None

    def state(self):
        return dict(
            key=self.key,
            label=self.label,
            root="" if self.url else str(self.root),
            url=self.url,
            branch=self.branch,
            files=self.files,
            chosen=self.chosen,
            truncated=self.truncated,
        )

    def material(self, ids=None):
        ids = self.chosen if ids is None else ids
        if len(ids) > 10:
            raise ValueError("一次最多选 10 个文本文件。")
        parts = []
        for i in dict.fromkeys(ids):
            if type(i) is not int or not 0 <= i < len(self.files):
                raise ValueError("文件已变化，请重新选择。")
            name = self.files[i]
            p = self.root / name
            if p.resolve() != p or not p.is_file() or p.stat().st_size > 240000:
                raise ValueError("文件已变化，请重新选择。")
            with p.open("rb") as stream:
                data = stream.read(240001)
            if b"\x00" in data or len(data) > 240000:
                raise ValueError("请选择不超过 240 KB 的文本文件。")
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = data.decode("gb18030")
            parts.append("--- " + name + " ---\n" + text)
        content = "\n\n".join(parts)
        if len(content) > 60000:
            raise ValueError("文件文字合计超过 60,000 字符，请减少选择。")
        return content
