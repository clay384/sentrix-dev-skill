"""Install Sentrix guidance locally. No network, index writes, hooks or commits."""

import argparse
import hashlib
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
LOCAL = ".sentrix-dev"
BASE = "AGENTS.md"
OVERRIDE = "AGENTS.override.md"
META = "manifest.json"
TEMPLATE = "pull_request_template.md"
MARKER = b"<!-- sentrix-dev:local -->"
GUIDE = (
    MARKER
    + "\n先确认已读根目录 AGENTS.md 的原有内容（如有）。请读取 .sentrix-dev/AGENTS.md。"
    "保留项目及子目录规则，遇到冲突先说明。\n<!-- /sentrix-dev:local -->\n".encode()
)


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")
    return subprocess.check_output(
        ["git", "-c", "core.fsmonitor=false", "-C", str(root), *args],
        env=env,
        timeout=20,
        stderr=subprocess.DEVNULL,
    )


def regular(path):
    if path.is_symlink():
        raise ValueError(f"不写入符号链接 {path}")
    if not path.exists():
        return None
    require(path.is_file() and path.stat().st_nlink == 1, f"需要普通独立文件 {path}")
    return path.read_bytes()


def safe_dir(path):
    require(not path.is_symlink() and (not path.exists() or path.is_dir()), f"目录不可用 {path}")


def repo_metadata(root):
    require(root.is_dir() and not root.is_symlink(), "请指定真实的项目根目录，不能是链接")
    root = root.resolve()
    dot = root / ".git"
    require(dot.exists() and not dot.is_symlink(), "--repo 必须指定 Git 仓库根目录，不能是子目录")
    require(root not in (SOURCE, SOURCE.parent), "--repo 应指向产品项目，不能是规范包")
    top = Path(os.fsdecode(git(root, "rev-parse", "--show-toplevel").rstrip(b"\n")))
    require(top.resolve() == root, "请选择 Git 工作区根目录")
    common = Path(os.fsdecode(git(root, "rev-parse", "--git-common-dir").rstrip(b"\n")))
    common = (root / common).resolve()
    if dot.is_file():
        admin = Path(os.fsdecode(git(root, "rev-parse", "--absolute-git-dir").rstrip(b"\n")))
        require(
            admin.parent == common / "worktrees"
            and admin.resolve() == admin
            and Path(os.fsdecode((regular(admin / "gitdir") or b"").rstrip(b"\n"))).resolve() == dot,
            "无法验证工作树元数据，使用独立 Git 工作区",
        )
    else:
        require(dot == common, "仓库元数据路径异常")
    safe_dir(common / "info")
    names = {os.fsdecode(p) for p in git(root, "ls-files", "-z").split(b"\0") if p}
    head = None
    try:
        head = git(root, "rev-parse", "--verify", "--quiet", "HEAD").strip()
    except subprocess.CalledProcessError as exc:
        if exc.returncode != 1:
            raise
    if head:
        paths = git(root, "ls-tree", "-r", "-z", "--name-only", "HEAD", "--", BASE, OVERRIDE, LOCAL)
        names.update(os.fsdecode(p) for p in paths.split(b"\0") if p)
    require(not any(n.split("/")[0].lower() == LOCAL for n in names), "本地规范路径已被 Git 跟踪，停止操作")
    markers = [BASE, "README.md", "pyproject.toml", "package.json", "Cargo.toml", "go.mod"]
    recognized = any("sentrix" in n.lower().split("/")[:-1] for n in names) or any(
        p in names and re.search(rb"(?i)\bsentrix\b", regular(root / p) or b"") for p in markers
    )
    require(recognized, "未识别 Sentrix 项目。请核对 --repo 指向产品仓库根目录及已跟踪的项目说明或源码目录")
    return root, common / "info/exclude", {n.lower() for n in names}


def files_at(directory):
    data = {}
    for item in directory.iterdir():
        if item.name == "references":
            safe_dir(item)
            for doc in item.iterdir():
                require(doc.suffix == ".md", f"存在额外文件，保留原样 {doc}")
                data["references/" + doc.name] = regular(doc)
        elif item.name in (BASE, TEMPLATE):
            data[item.name] = regular(item)
        else:
            require(item.name == META, f"存在额外文件，保留原样 {item}")
    return data


def bundle():
    for folder in ("assets", "references"):
        safe_dir(SOURCE / folder)
    data = {name: regular(SOURCE / "assets" / name) for name in (BASE, TEMPLATE)}
    for ref in (SOURCE / "references").glob("*.md"):
        data["references/" + ref.name] = regular(ref)
    required = {"references/acceptance.md", "references/development.md"}
    require(
        required <= data.keys() and all(data.values()), "规范包缺少入口、模板或参考文档，请重新下载完整版本"
    )
    return {
        k: v.decode("utf-8")
        .replace("](../references/", "](references/")
        .replace("](../assets/", "](../")
        .encode()
        for k, v in data.items()
    }


def hashes(data):
    return {name: hashlib.sha256(body).hexdigest() for name, body in data.items()}


def marker(block, original):
    before = original or b""
    nl = b"\r\n" if b"\r\n" in before else b"\n"
    return (nl if before else b"") + block.replace(b"\n", nl)


def edit(path, old, new):
    require(regular(path) == old, f"文件同时发生变化，请重试 {path}")
    if new is None:
        path.unlink()
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(new)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            if old is not None:
                temp.chmod(stat.S_IMODE(path.stat().st_mode))
                os.replace(temp, path)
            else:
                os.link(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def transact(changes, dirs, verify):
    made, done = [], []
    try:
        for folder in dirs:
            if not folder.exists():
                folder.mkdir(mode=0o700)
                made.append(folder)
        for path, old, new in changes:
            edit(path, old, new)
            done.append((path, new, old))
        verify()
    except (Exception, KeyboardInterrupt):
        for undo in reversed(done):
            edit(*undo)
        for folder in reversed(made):
            folder.rmdir()
        raise


def run(action, repo):
    root, exclude, tracked = repo_metadata(repo)
    dest = root / LOCAL
    refs = dest / "references"
    for folder in (dest, refs):
        safe_dir(folder)
    original = {n: regular(root / n) for n in (BASE, OVERRIDE)}
    exclusions = regular(exclude)
    installed = dest.exists()
    manifest = dest / META
    previous = regular(manifest)
    current = {}
    remove = action == "uninstall"
    if not installed and remove:
        print("未安装，无需卸载")
        return
    if installed:
        require(previous, "现有 .sentrix-dev 缺少安装记录，已保留。请核对并备份后再安装")
        state = json.loads(previous)
        current = files_at(dest)
        require(
            state["format"] == 1 and hashes(current) == state["files"],
            "已安装规范被修改或缺失，请保留本地改动并与原安装版本比对",
        )
        target = state["target"]
        require(
            target in (BASE, OVERRIDE, None) and (not target or target.lower() not in tracked),
            "引导文件已被仓库接管，先核对 Git 版本",
        )
        require(re.fullmatch("[0-9a-f]{16}", state["id"]), "安装记录损坏")
    else:
        require(action != "check", "尚未安装，请运行 install")
        target = OVERRIDE if BASE.lower() in tracked or original[OVERRIDE] is not None else BASE
        if OVERRIDE.lower() in tracked:
            target = None
        state = {
            "format": 1,
            "id": secrets.token_hex(8),
            "target": target,
            "created": bool(target and original[target] is None),
            "exclude_created": exclusions is None,
        }
    new = {} if remove else bundle()
    if action == "check":
        require(new == current, "版本不一致，请先运行 plan，再执行 install 更新")
    changes = []

    def change(path, old, body):
        if old != body:
            changes.append((path, old, body))

    flags = [f"# sentrix-dev:{state['id']}", f"/{LOCAL}/"]
    if target and state["created"]:
        flags.append("/" + target)
    flags.append(f"# /sentrix-dev:{state['id']}")
    ignored = ("\n".join(flags) + "\n").encode()

    def block(path, before, code, created, key):
        if not installed:
            if key == "guide":
                require(MARKER not in (before or b""), "已有引导标记，先核对原安装")
            entry = marker(code, before)
            state[key] = ["crlf" if b"\r\n" in entry else "lf", bool(before)]
            change(path, before, (before or b"") + entry)
            return
        style, gap = state[key]
        nl = b"\r\n" if style == "crlf" else b"\n"
        entry = (nl if gap else b"") + code.replace(b"\n", nl)
        require(before and before.count(entry) == 1, f"安装引导已变化，请先核对 {path}")
        if remove:
            after = before.replace(entry, b"", 1)
            change(path, before, None if created and not after else after)

    block(exclude, exclusions, ignored, state["exclude_created"], "exclude")
    for name in sorted(current.keys() | new.keys()):
        change(dest / name, current.get(name), new.get(name))
    state["files"] = hashes(new)
    if target:
        block(root / target, original[target], GUIDE, state["created"], "guide")
    change(manifest, previous, None if remove else (json.dumps(state, sort_keys=True) + "\n").encode())
    if remove:
        changes.reverse()

    def verify():
        if remove:
            return
        require(files_at(dest) == new and json.loads(regular(manifest)) == state, "回读不一致")
        paths = [f"{LOCAL}/{n}" for n in [*new, META]]
        if target and state["created"]:
            paths.append(target)
        require(
            not git(root, "ls-files", "-z", "--others", "--exclude-standard", "--", *paths),
            "仓库忽略规则与本地规范冲突，未通过检查",
        )

    print("项目", root)
    print("引导", target or "仓库已跟踪 override 文件，保持原样，需手动指定入口")
    if action == "plan":
        print("预览，不写文件。待变更", len(changes))
        for p, _, _ in changes:
            print(" ", p)
        return
    if action == "check":
        require(not changes, "安装记录与当前规范不一致")
        verify()
    else:
        transact(changes, [] if remove else [exclude.parent, dest, refs], verify)
    if remove:
        for folder in (refs, dest):
            if folder.exists():
                folder.rmdir()
        print("已卸载，保留其他工作区文件")
    else:
        print("检查通过，已校验文件", len(new))
        print("请先读取项目原有规则，再显式读取", dest / BASE)
        print("每次新会话都应确认已读取，不依赖工具自动加载。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "install", "check", "uninstall"))
    parser.add_argument("--repo", type=Path, required=True)
    args = parser.parse_args()
    try:
        run(args.action, args.repo)
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as error:
        print("未完成，请检查工作区和 Git 状态。", error, file=sys.stderr)
        sys.exit(1)
