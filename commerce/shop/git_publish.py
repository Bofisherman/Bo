"""Local-only, explicit publication of one public catalog file."""
import os
import subprocess
from pathlib import Path
from threading import Lock

from django.conf import settings

from .publication import prepare_catalog

BRANCH = "v2-ecommerce"
CATALOG = "commerce/published_catalog.json"
REMOTES = {"https://github.com/bofisherman/bo", "git@github.com:bofisherman/bo",
           "ssh://git@github.com/bofisherman/bo"}
LOCK = Lock()


class PublishError(Exception):
    pass


def git(root, *args):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never",
           "SSH_ASKPASS_REQUIRE": "never"}
    try:
        result = subprocess.run(["git", *args], cwd=root, env=env, capture_output=True,
                                text=True, timeout=90, check=True)
    except subprocess.TimeoutExpired as exc:
        raise PublishError("Git timed out. Check your internet connection and retry.") from exc
    except (OSError, subprocess.CalledProcessError) as exc:
        # Never show subprocess output: remote URLs or credential helpers can expose secrets.
        raise PublishError(f"Git {args[0]} failed. Check your GitHub login, internet connection and branch.") from exc
    return result.stdout.strip()


def _check_history(root, remote):
    if git(root, "merge-base", remote, "HEAD") != remote:
        raise PublishError("GitHub has newer code. Update your local branch before publishing.")
    for sha in git(root, "rev-list", f"{remote}..HEAD").splitlines():
        parents = git(root, "rev-list", "--parents", "-n", "1", sha).split()
        files = git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", sha).splitlines()
        if len(parents) != 2 or files != [CATALOG]:
            raise PublishError("Local branch has other unpublished code commits. Resolve them separately.")


def publish_catalog(queryset):
    if not settings.DEBUG:
        raise PublishError("Publishing is only available in the local Studio.")
    if not LOCK.acquire(blocking=False):
        raise PublishError("A release is already running. Please wait.")
    try:
        root = Path(settings.BASE_DIR).parent
        if Path(git(root, "rev-parse", "--show-toplevel")).resolve() != root.resolve():
            raise PublishError("Open the BOZ repository before publishing.")
        if git(root, "branch", "--show-current") != BRANCH:
            raise PublishError("Switch to the v2-ecommerce branch before publishing.")
        for flags in [(), ("--push",)]:
            urls = git(root, "remote", "get-url", *flags, "--all", "origin").splitlines()
            if len(urls) != 1 or urls[0].rstrip("/").lower().removesuffix(".git") not in REMOTES:
                raise PublishError("Origin must point to Bofisherman/Bo on GitHub.")
        for marker in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"):
            path = Path(git(root, "rev-parse", "--git-path", marker))
            if (root / path).exists():
                raise PublishError("Finish the current Git operation before publishing.")
        staged = git(root, "diff", "--cached", "--name-only").splitlines()
        if any(path != CATALOG for path in staged):
            raise PublishError("Other files are staged. Finish that code change separately.")
        git(root, "fetch", "--no-tags", "--no-recurse-submodules", "origin", f"refs/heads/{BRANCH}")
        remote = git(root, "rev-parse", "FETCH_HEAD")
        _check_history(root, remote)
        count = prepare_catalog(queryset, root / CATALOG)
        git(root, "add", "--", CATALOG)
        changed = git(root, "diff", "HEAD", "--name-only", "--", CATALOG)
        if changed:
            git(root, "commit", "--only", "-m", "Publish BOZ collection preview", "--", CATALOG)
        _check_history(root, remote)
        head = git(root, "rev-parse", "HEAD")
        if head != remote:
            git(root, "push", "--no-follow-tags", "--no-recurse-submodules", "origin", f"{head}:refs/heads/{BRANCH}")
        return count, head
    finally:
        LOCK.release()
