#!/usr/bin/env python3
"""Manage git worktrees under <repo>/.claude/worktrees.

  wt-clean           interactive picker: space selects, s measures disk use, enter reviews, enter again deletes
  wt-clean --size    same picker, measuring disk use from the start
  wt-clean --list    print every worktree with its session badge, delete nothing
  wt-clean --apply   delete orphans of the default repo that are clean, on a branch and older than 2h (SessionStart hook)

The picker and --list cover every repo a session points at, or only WT_REPO when it is set.
"""
import curses
import glob
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

REPO = os.environ.get("WT_REPO", os.path.expanduser("~/Documents/workspaces/lumin/lumin-platform"))
WORKTREES_DIR = os.path.join(".claude", "worktrees") + os.sep
APP_SUPPORT = os.path.expanduser("~/Library/Application Support")
DEFAULT_SESSIONS_DIR = os.path.join(APP_SUPPORT, "Claude", "claude-code-sessions")
PROFILES_DIR = os.path.join(APP_SUPPORT, "claude-dual", "profiles")
LOCK_DIR = os.path.join(os.environ.get("TMPDIR", "/tmp"), "wt-clean.lock")
MIN_AGE_SECONDS = 7200
SIZE_WORKERS = 4
SIZE_REFRESH_MS = 200

ACTIVE, ARCHIVED, ORPHAN = "active", "archived", "orphan"
STATES = (ACTIVE, ARCHIVED, ORPHAN)
SECTION = {
    ACTIVE: "Open in Claude Code",
    ARCHIVED: "Archived sessions",
    ORPHAN: "No session (orphans)",
}
ENTER_KEYS = (curses.KEY_ENTER, 10, 13)

GREEN, YELLOW, RED, CYAN, DIM, BOLD, RESET = (
    "\033[32m", "\033[33m", "\033[31m", "\033[36m", "\033[2m", "\033[1m", "\033[0m"
)


def git(*args, cwd=REPO):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def session_stores():
    profiles = sorted(glob.glob(os.path.join(PROFILES_DIR, "*", "")))
    return [("claude", DEFAULT_SESSIONS_DIR),
            *[(os.path.basename(os.path.dirname(p)), os.path.join(p, "data", "claude-code-sessions")) for p in profiles]]


def session_records():
    records = []
    for profile, store in session_stores():
        if not os.access(store, os.R_OK | os.X_OK):
            sys.exit(f"Cannot read session store {store}; refusing to continue.")
        records.extend((profile, p) for p in glob.glob(os.path.join(store, "**", "local_*.json"), recursive=True))
    return records


def load_sessions():
    sessions = {}
    for profile, path in session_records():
        try:
            with open(path) as f:
                record = json.load(f)
        except (OSError, ValueError) as error:
            sys.exit(f"Cannot read session record {path}: {error}; refusing to continue.")
        state = ARCHIVED if record.get("isArchived") else ACTIVE
        for key in ("cwd", "worktreePath"):
            wt = record.get(key)
            if not wt:
                continue
            previous = sessions.get(wt)
            if previous is None or (previous["state"] == ARCHIVED and state == ACTIVE):
                sessions[wt] = {"state": state, "title": record.get("title") or "", "profile": profile}
    return sessions


def session_repos(sessions):
    if "WT_REPO" in os.environ:
        return [REPO]
    marker = os.sep + WORKTREES_DIR
    found = {wt.split(marker)[0] for wt in sessions if marker in wt}
    return sorted(r for r in found | {REPO} if os.path.isdir(r))


def list_worktrees(repo):
    out = git("worktree", "list", "--porcelain", cwd=repo).stdout
    paths = [line[len("worktree "):] for line in out.splitlines() if line.startswith("worktree ")]
    root = os.path.join(repo, WORKTREES_DIR)
    return [p for p in paths if p.startswith(root) and os.path.isdir(p)]


def inspect(repo, path, sessions):
    status = git("status", "--porcelain", cwd=path).stdout.splitlines()
    untracked = [l for l in status if l.startswith("??") and l[3:].rstrip("/") != "node_modules"]
    changes = [l for l in status if not l.startswith("??")]
    head = git("rev-parse", "HEAD", cwd=path).stdout.strip()
    branches = git("branch", "-a", "--contains", head, cwd=path).stdout.splitlines() if head else []
    session = sessions.get(path, {"state": ORPHAN, "title": "", "profile": ""})
    try:
        age = time.time() - os.stat(os.path.join(path, ".git")).st_mtime
    except OSError:
        age = 0
    return {
        "repo": repo,
        "path": path,
        "name": os.path.basename(path),
        "branch": git("branch", "--show-current", cwd=path).stdout.strip() or "(detached)",
        "changes": len(changes),
        "untracked": len(untracked),
        "on_branch": any("HEAD detached" not in b for b in branches),
        "state": session["state"],
        "title": session["title"],
        "profile": session["profile"],
        "age": age,
    }


def collect(progress=None, every_repo=True):
    sessions = load_sessions()
    if not sessions:
        sys.exit(f"No session records found in {[store for _, store in session_stores()]}; refusing to continue.")
    repos = session_repos(sessions) if every_repo else [REPO]
    paths = [(repo, p) for repo in repos for p in list_worktrees(repo)]
    rows = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(inspect, repo, p, sessions) for repo, p in paths]
        for future in as_completed(futures):
            rows.append(future.result())
            if progress:
                progress(len(rows), len(paths))
    tagged = len({r["repo"] for r in rows}) > 1
    for row in rows:
        row["tag"] = os.path.basename(row["repo"]) if tagged else ""
    return sorted(rows, key=lambda r: (STATES.index(r["state"]), r["repo"], r["name"]))


def is_clean(row):
    return row["changes"] == 0 and row["untracked"] == 0 and row["on_branch"]


def remove(row):
    link = os.path.join(row["path"], "node_modules")
    if os.path.islink(link):
        os.unlink(link)
    git("worktree", "unlock", row["path"], cwd=row["repo"])
    trash = trash_dir(row["repo"])
    os.makedirs(trash, exist_ok=True)
    try:
        os.rename(row["path"], os.path.join(trash, f"{row['name']}-{time.time_ns()}"))
    except OSError:
        git("worktree", "remove", "--force", "--force", row["path"], cwd=row["repo"])
    return not os.path.isdir(row["path"])


def trash_dir(repo):
    return os.path.join(repo, WORKTREES_DIR, ".wt-trash")


def empty_trash(repo):
    git("worktree", "prune", cwd=repo)
    trash = trash_dir(repo)
    if os.path.isdir(trash) and os.listdir(trash):
        subprocess.Popen(
            ["nice", "rm", "-rf", *[os.path.join(trash, n) for n in os.listdir(trash)]],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )


def free_gb():
    return shutil.disk_usage("/").free / 1024 ** 3


def measure_sizes(rows):
    sizes = {}
    pending = queue.SimpleQueue()
    for row in rows:
        pending.put(row["path"])

    def worker():
        while True:
            try:
                path = pending.get_nowait()
            except queue.Empty:
                return
            out = subprocess.run(["du", "-sk", path], capture_output=True, text=True).stdout.split()
            sizes[path] = int(out[0]) * 1024 if out else 0

    for _ in range(SIZE_WORKERS):
        threading.Thread(target=worker, daemon=True).start()
    return sizes


def format_size(size):
    if size is None:
        return "…"
    for unit, scale in (("GB", 1024 ** 3), ("MB", 1024 ** 2)):
        if size >= scale:
            return f"{size / scale:.1f} {unit}"
    return f"{size / 1024:.0f} KB"


def total_size(rows, sizes):
    total = sum(sizes.get(r["path"], 0) for r in rows)
    return format_size(total) if all(r["path"] in sizes for r in rows) else f"≥ {format_size(total)}"


def describe(row):
    flags = []
    if row["changes"]:
        flags.append(f"{row['changes']} changed")
    if row["untracked"]:
        flags.append(f"{row['untracked']} untracked")
    if not row["on_branch"]:
        flags.append("unpushed HEAD")
    return " · ".join(flags) or "clean"


def run_list():
    for row in collect():
        print(f"{row['name']:<45} {row['tag']:<16} {row['profile'].upper():<9} {row['state']:<9} {describe(row):<30} {row['title']}")


def run_apply():
    try:
        os.mkdir(LOCK_DIR)
    except FileExistsError:
        print("wt-clean --apply already running")
        return
    try:
        print(time.strftime("%Y-%m-%d %H:%M:%S"))
        for row in collect(every_repo=False):
            if row["state"] == ORPHAN and is_clean(row) and row["age"] >= MIN_AGE_SECONDS:
                print(("removed " if remove(row) else "FAILED  ") + row["name"])
        empty_trash(REPO)
    finally:
        os.rmdir(LOCK_DIR)


class Theme:
    def __init__(self):
        curses.start_color()
        curses.use_default_colors()
        rich = curses.COLORS >= 256
        grey_bg, cursor_bg, dim_fg = (238, 236, 244) if rich else (curses.COLOR_BLACK, curses.COLOR_BLACK, curses.COLOR_WHITE)
        pairs = {
            "bar": (curses.COLOR_BLACK, curses.COLOR_CYAN),
            "claude": (curses.COLOR_BLACK, curses.COLOR_CYAN),
            "clean": (curses.COLOR_GREEN, -1),
            "dirty": (curses.COLOR_YELLOW, -1),
            "danger": (curses.COLOR_RED, -1),
            "section": (curses.COLOR_MAGENTA, -1),
            "dim": (dim_fg, -1),
            "cursor": (-1, cursor_bg),
            "key": (curses.COLOR_BLACK, curses.COLOR_WHITE),
            "delete": (curses.COLOR_WHITE, curses.COLOR_RED),
        }
        pairs.update({f"{name}_focused": (pairs[name][0], cursor_bg) for name in ("clean", "dirty", "danger", "section")})
        badges = {
            "claude": 173 if rich else curses.COLOR_YELLOW,
            "lumin": 15 if rich else curses.COLOR_WHITE,
            "personal": 37 if rich else curses.COLOR_CYAN,
            "other": curses.COLOR_MAGENTA,
        }
        for name, color in badges.items():
            pairs[f"badge_{name}"] = (curses.COLOR_BLACK, color)
            pairs[f"badge_{name}_archived"] = (color, grey_bg)
        self.attr = {}
        for i, (name, (fg, bg)) in enumerate(pairs.items(), start=1):
            curses.init_pair(i, fg, bg)
            self.attr[name] = curses.color_pair(i)

    def __getitem__(self, name):
        return self.attr[name]

    def badge(self, row):
        name = f"badge_{row['profile']}" if f"badge_{row['profile']}" in self.attr else "badge_other"
        return self.attr[name + ("_archived" if row["state"] == ARCHIVED else "")]


def put(scr, y, x, text, attr=0):
    h, w = scr.getmaxyx()
    if 0 <= y < h and x < w - 1:
        scr.addnstr(y, x, text, max(0, w - 1 - x), attr)
    return x + len(text)


def fill(scr, y, attr):
    w = scr.getmaxyx()[1]
    put(scr, y, 0, " " * (w - 1), attr)


def build_lines(rows):
    lines = []
    for state in STATES:
        members = [i for i, r in enumerate(rows) if r["state"] == state]
        if not members:
            continue
        if lines:
            lines.append(("gap", None))
        lines.append(("section", state))
        lines.extend(("row", i) for i in members)
    return lines


def draw_header(scr, t, rows, selected, sizes):
    fill(scr, 0, t["bar"])
    x = put(scr, 0, 1, " wt-clean ", t["bar"] | curses.A_BOLD)
    summary = f"{len(rows)} worktrees · {free_gb():.0f} GB free"
    if sizes is not None:
        summary += f" · du {total_size(rows, sizes)}"
        if len(sizes) < len(rows):
            summary += f" (measuring {len(sizes)}/{len(rows)})"
    put(scr, 0, x + 1, summary, t["bar"])
    if selected:
        label = f" {len(selected)} marked for deletion "
        if sizes is not None:
            label += f"· du {total_size([rows[i] for i in selected], sizes)} "
        put(scr, 0, scr.getmaxyx()[1] - len(label) - 2, label, t["delete"] | curses.A_BOLD)


def draw_footer(scr, t):
    y = scr.getmaxyx()[0] - 1
    fill(scr, y, t["dim"])
    x = 1
    for key, label in (("␣", "select"), ("a", "all orphans"), ("s", "size"), ("↑↓", "move"), ("↵", "review"), ("q", "quit")):
        x = put(scr, y, x, f" {key} ", t["key"] | curses.A_BOLD)
        x = put(scr, y, x, f" {label}   ", t["dim"])


def draw_row(scr, t, y, row, marked, focused, name_w, sizes):
    base = t["cursor"] if focused else 0
    suffix = "_focused" if focused else ""
    dim = t["cursor"] if focused else t["dim"]
    if focused:
        fill(scr, y, base)
    x = put(scr, y, 1, "▌" if focused else " ", t["section" + suffix])
    box = "[x]" if marked else "[ ]"
    x = put(scr, y, x + 1, box, t["danger" + suffix] | curses.A_BOLD if marked else dim)
    x = put(scr, y, x + 2, row["name"][:name_w].ljust(name_w), base | (curses.A_BOLD if focused else 0))
    if row["state"] != ORPHAN:
        badge = f" {row['profile'].upper()[:9]} "
        put(scr, y, x + 2, badge, t.badge(row) | curses.A_BOLD)
    x += 2 + 11
    if sizes is not None:
        put(scr, y, x, format_size(sizes.get(row["path"])).rjust(8), base | curses.A_BOLD)
        x += 10
    status = describe(row)
    status_attr = t[("clean" if status == "clean" else "dirty") + suffix]
    put(scr, y, x, ("● " + status)[:24].ljust(24), status_attr)
    title = row["title"] or row["branch"]
    put(scr, y, x + 26, f"{row['tag']} · {title}" if row["tag"] else title, dim)


def draw_list(scr, t, rows, lines, selected, cursor, top, sizes):
    scr.erase()
    h, w = scr.getmaxyx()
    draw_header(scr, t, rows, selected, sizes)
    name_w = min(40, max(len(r["name"]) for r in rows))
    for offset, (kind, value) in enumerate(lines[top:top + h - 3]):
        y = 2 + offset
        if kind == "section":
            count = sum(1 for r in rows if r["state"] == value)
            x = put(scr, y, 2, SECTION[value].upper(), t["section"] | curses.A_BOLD)
            x = put(scr, y, x + 1, f"({count}) ", t["dim"])
            if sizes is not None:
                x = put(scr, y, x, f"{total_size([r for r in rows if r['state'] == value], sizes)} ", t["dim"])
            put(scr, y, x, "─" * max(0, w - x - 3), t["dim"])
        elif kind == "row":
            draw_row(scr, t, y, rows[value], value in selected, top + offset == cursor, name_w, sizes)
    draw_footer(scr, t)
    scr.refresh()


def draw_confirm(scr, t, picked, sizes):
    h, w = scr.getmaxyx()
    box_w = min(w - 4, 96)
    visible = picked[: max(1, h - 12)]
    box_h = len(visible) + 8 + (1 if len(picked) > len(visible) else 0)
    top, left = max(1, (h - box_h) // 2), max(2, (w - box_w) // 2)
    border = t["danger"] | curses.A_BOLD
    for y in range(box_h):
        put(scr, top + y, left, " " * box_w, 0)
    put(scr, top, left, "╭" + "─" * (box_w - 2) + "╮", border)
    for y in range(1, box_h - 1):
        put(scr, top + y, left, "│", border)
        put(scr, top + y, left + box_w - 1, "│", border)
    put(scr, top + box_h - 1, left, "╰" + "─" * (box_w - 2) + "╯", border)
    title = f" Delete {len(picked)} worktree{'s' if len(picked) > 1 else ''}? "
    put(scr, top, left + 3, title, t["delete"] | curses.A_BOLD)
    put(scr, top + 2, left + 3, "Uncommitted changes are deleted too. Branches and commits stay.", t["dirty"])
    for i, row in enumerate(visible):
        y = top + 4 + i
        x = put(scr, y, left + 3, "✗ ", t["danger"] | curses.A_BOLD)
        x = put(scr, y, x, row["name"][:38].ljust(39))
        status = describe(row)
        x = put(scr, y, x, status[:22].ljust(23), t["clean"] if status == "clean" else t["dirty"])
        if row["state"] == ACTIVE:
            put(scr, y, x, "⚠ open in Claude", t["claude"] | curses.A_BOLD)
    if len(picked) > len(visible):
        put(scr, top + 4 + len(visible), left + 5, f"… and {len(picked) - len(visible)} more", t["dim"])
    if sizes is not None:
        note = "APFS clones share blocks, real space freed can be far lower"
        put(scr, top + box_h - 3, left + 3, f"du size: {total_size(picked, sizes)} · {note}", curses.A_BOLD)
    y = top + box_h - 2
    x = put(scr, y, left + 3, " ↵ ", t["delete"] | curses.A_BOLD)
    x = put(scr, y, x, " delete    ", t["danger"] | curses.A_BOLD)
    x = put(scr, y, x, " any key ", t["key"] | curses.A_BOLD)
    put(scr, y, x, " back", t["dim"])
    scr.refresh()


def picker(scr, rows, measure):
    curses.curs_set(0)
    t = Theme()
    lines = build_lines(rows)
    selectable = [i for i, (kind, _) in enumerate(lines) if kind == "row"]
    selected, pos, top = set(), 0, 0
    sizes = measure_sizes(rows) if measure else None
    while True:
        cursor = selectable[pos]
        body = scr.getmaxyx()[0] - 3
        if cursor < top:
            top = max(0, cursor - 1)
        elif cursor >= top + body:
            top = cursor - body + 1
        draw_list(scr, t, rows, lines, selected, cursor, top, sizes)
        scr.timeout(SIZE_REFRESH_MS if sizes is not None and len(sizes) < len(rows) else -1)
        key = scr.getch()
        current = lines[cursor][1]
        if key == ord("q"):
            return []
        if key in (curses.KEY_DOWN, ord("j")):
            pos = min(pos + 1, len(selectable) - 1)
        elif key in (curses.KEY_UP, ord("k")):
            pos = max(pos - 1, 0)
        elif key == ord(" "):
            selected ^= {current}
            pos = min(pos + 1, len(selectable) - 1)
        elif key == ord("a"):
            orphans = {i for i, r in enumerate(rows) if r["state"] == ORPHAN}
            selected = selected - orphans if orphans <= selected else selected | orphans
        elif key == ord("s") and sizes is None:
            sizes = measure_sizes(rows)
        elif key in ENTER_KEYS and selected:
            picked = [rows[i] for i in sorted(selected)]
            scr.timeout(-1)
            draw_confirm(scr, t, picked, sizes)
            if scr.getch() in ENTER_KEYS:
                return picked


def show_progress(done, total):
    width = 30
    filled = width * done // max(total, 1)
    bar = "█" * filled + "░" * (width - filled)
    sys.stderr.write(f"\r  {CYAN}Reading worktrees{RESET} {bar} {done}/{total}")
    sys.stderr.flush()


def run_interactive(measure=False):
    rows = collect(progress=show_progress)
    sys.stderr.write("\r\033[K")
    if not rows:
        print("No worktrees found")
        return
    picked = curses.wrapper(picker, rows, measure)
    if not picked:
        print(f"  {DIM}Nothing deleted.{RESET}")
        return
    print(f"\n  {BOLD}Deleting {len(picked)} worktree(s){RESET}\n")
    failed = 0
    for row in picked:
        ok = remove(row)
        failed += not ok
        print(f"  {GREEN}✓{RESET} {row['name']}" if ok else f"  {RED}✗ failed{RESET} {row['name']}")
    for repo in {row["repo"] for row in picked}:
        empty_trash(repo)
    color = RED if failed else GREEN
    print(f"\n  {color}{BOLD}{len(picked) - failed} deleted{RESET}"
          f"{f', {RED}{failed} failed{RESET}' if failed else ''}"
          f" · {DIM}disk space frees up in the background over the next few minutes{RESET}\n")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--apply"]:
        run_apply()
    elif args == ["--list"]:
        run_list()
    elif args == ["--size"]:
        run_interactive(measure=True)
    elif not args:
        run_interactive()
    else:
        sys.exit(__doc__)
