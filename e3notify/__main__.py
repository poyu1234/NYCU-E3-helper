from __future__ import annotations

import argparse
import logging
import os
import re
import sys
from pathlib import Path

from . import notify
from .checkers import CHECKERS, Context, Notification, load_courses
from .moodle import MoodleClient
from .state import State
from .summarize import summarize, truncate

log = logging.getLogger("e3notify")

DEFAULT_STATE = Path.home() / "Library" / "Application Support" / "e3notify" / "state.json"
ALERT_AFTER = 3  # consecutive failed runs before Discord is told; a single blip (e.g. waking from sleep) stays quiet
LOG_HINT = "~/Library/Logs/e3notify.log"


def select_new(notes: list[Notification], state: State) -> list[Notification]:
    picked, claimed = [], set()
    for n in notes:
        state.touch(n.key)
        if state.has(n.key) or n.key in claimed:
            continue
        picked.append(n)
        claimed.add(n.key)
        claimed.update(n.covers)
    return picked


def run(args: argparse.Namespace, state: State) -> list[str]:
    """One check-and-notify pass. Returns names of failed checkers; raises on fatal errors (login, network)."""
    base_url = os.environ.get("E3_BASE_URL", "https://e3p.nycu.edu.tw")
    client = MoodleClient.login(base_url, os.environ["E3_USERNAME"], os.environ["E3_PASSWORD"])
    userid = client.call("core_webservice_get_site_info")["userid"]
    ctx = Context(client, state, userid, load_courses(client, userid))
    log.info("%d in-progress courses", len(ctx.courses))

    notes, failed = [], []
    for name, check in CHECKERS.items():
        try:
            found = check(ctx)
            log.info("%s: %d items", name, len(found))
            notes += found
        except Exception:
            log.exception("checker %s failed", name)
            failed.append(name)

    new = select_new(notes, state)
    baseline = args.init or state.is_new

    if baseline and not args.dry_run:
        for n in new:
            state.mark(n.key)
            for k in n.covers:
                state.mark(k)
        state.baselined = True
        state.save()
        log.info("baseline recorded: %d items marked as seen, nothing sent", len(new))
        return failed

    for n in new:
        if n.summarize:
            n.body = summarize(n.title, n.body) if not args.dry_run else truncate(n.body)
        else:
            n.body = truncate(n.body, 1500)

    if args.dry_run:
        for n in new:
            print(f"[{n.kind}] {n.course} | {n.title}\n  {n.body[:200]!r}\n  {n.url}")
        log.info("dry run: %d new items (state not saved)", len(new))
        return failed

    webhook = os.environ["DISCORD_WEBHOOK_URL"]
    try:
        for batch in notify.batches(new):
            notify.send(webhook, batch)
            for n in batch:  # only mark after Discord accepted it, so a crash never drops a notification
                state.mark(n.key)
                for k in n.covers:
                    state.mark(k)
    finally:
        state.save()
    log.info("sent %d notifications", len(new))
    return failed


def track_health(state: State, error: str | None) -> None:
    """Alert Discord once after ALERT_AFTER failed runs in a row, and once more when it recovers."""
    webhook = os.environ.get("DISCORD_WEBHOOK_URL")
    streak = int(state.meta.get("fail_streak", 0))
    message = None
    if error:
        streak += 1
        if streak == ALERT_AFTER:
            message = f"E3 小幫手已連續 {streak} 次執行失敗，暫時收不到通知。\n原因：{error}\n詳細記錄：{LOG_HINT}"
    else:
        if streak >= ALERT_AFTER:
            message = "E3 小幫手已恢復正常。"
        streak = 0
    state.meta["fail_streak"] = streak
    if message and webhook:
        try:
            notify.send_text(webhook, re.sub(r"wstoken=[^&\s']+", "wstoken=***", message))
        except Exception:
            log.exception("could not send health alert")


def main() -> int:
    ap = argparse.ArgumentParser(prog="e3notify")
    ap.add_argument("--dry-run", action="store_true", help="print new items instead of sending; don't save state")
    ap.add_argument("--init", action="store_true", help="record everything as already seen without sending")
    ap.add_argument("--state", default=Path(os.environ.get("E3_STATE") or DEFAULT_STATE), type=Path)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    state = State.load(args.state)
    try:
        failed = run(args, state)
        error = f"checker 失敗：{', '.join(failed)}" if failed else None
    except Exception as e:
        log.exception("run failed")
        error = f"{type(e).__name__}: {e}"[:500]
    if not args.dry_run:
        track_health(state, error)
        state.save()
    return 1 if error else 0


if __name__ == "__main__":
    sys.exit(main())
