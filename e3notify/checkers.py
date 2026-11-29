from __future__ import annotations

import html
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable
from zoneinfo import ZoneInfo

from .moodle import MoodleClient, MoodleError
from .state import State

log = logging.getLogger(__name__)
TZ = ZoneInfo("Asia/Taipei")

MATERIAL_MODS = {"resource", "folder", "url", "page", "book"}
REMINDERS = [(3 * 3600, "3h", "3 小時"), (24 * 3600, "24h", "24 小時")]  # most urgent first


@dataclass
class Notification:
    key: str
    kind: str  # assignment | reminder | announcement | material | grade
    course: str
    title: str
    body: str = ""
    url: str = ""
    covers: list[str] = field(default_factory=list)  # extra keys marked as sent along with this one
    summarize: bool = False


@dataclass
class Context:
    client: MoodleClient
    state: State
    userid: int
    courses: list[dict]
    now: int = field(default_factory=lambda: int(time.time()))


def html_to_text(s: str) -> str:
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n", s or "")
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n\n", s).strip()


def fmt_time(ts: int) -> str:
    return datetime.fromtimestamp(ts, TZ).strftime("%m/%d (%a) %H:%M")


def load_courses(client: MoodleClient, userid: int) -> list[dict]:
    """In-progress courses only; falls back to all enrolled courses on older Moodle."""
    try:
        data = client.call("core_course_get_enrolled_courses_by_timeline_classification", classification="inprogress")
        return data["courses"]
    except MoodleError as e:
        log.warning("timeline classification unavailable (%s); using enrolled course list", e)
    now = time.time()
    courses = client.call("core_enrol_get_users_courses", userid=userid)
    return [c for c in courses if not c.get("enddate") or c["enddate"] > now]


def course_name(c: dict) -> str:
    # E3 shortnames are course codes; the full name is what people recognize.
    return html.unescape(c.get("fullname") or c.get("shortname") or str(c.get("id", "")))


def check_assignments(ctx: Context) -> list[Notification]:
    data = ctx.client.call(
        "core_calendar_get_action_events_by_timesort",
        timesortfrom=ctx.now - 3600,
        timesortto=ctx.now + 30 * 86400,
        limitnum=50,
    )
    new_notes, reminder_notes = [], []
    for ev in data.get("events", []):
        due = int(ev["timesort"])
        left = due - ctx.now
        if left <= 0:
            continue
        course = course_name(ev.get("course") or {})
        name = html.unescape(ev.get("activityname") or ev.get("name", ""))
        url = ev.get("url", "")
        crossed = [(tag, label) for secs, tag, label in REMINDERS if left <= secs]
        crossed_keys = [f"assign:{ev['id']}:{tag}" for tag, _ in crossed]

        new_notes.append(Notification(
            key=f"assign:{ev['id']}:new", kind="assignment", course=course,
            title=f"新作業：{name}", body=f"截止：{fmt_time(due)}", url=url,
            covers=crossed_keys,  # a brand-new item already inside a reminder window needs no separate reminder
        ))
        if crossed:
            tag, label = crossed[0]
            reminder_notes.append(Notification(
                key=f"assign:{ev['id']}:{tag}", kind="reminder", course=course,
                title=f"剩不到 {label}：{name}", body=f"截止：{fmt_time(due)}", url=url,
                covers=crossed_keys[1:],
            ))
    return new_notes + reminder_notes


def check_announcements(ctx: Context) -> list[Notification]:
    if not ctx.courses:
        return []
    names = {c["id"]: course_name(c) for c in ctx.courses}
    forums = ctx.client.call("mod_forum_get_forums_by_courses", courseids=list(names))
    notes = []
    for forum in forums:
        if forum.get("type") != "news":
            continue
        try:
            data = ctx.client.call("mod_forum_get_forum_discussions", forumid=forum["id"], page=0, perpage=10)
        except MoodleError:
            data = ctx.client.call("mod_forum_get_forum_discussions_paginated", forumid=forum["id"], page=0, perpage=10)
        for d in data.get("discussions", []):
            did = d.get("discussion", d["id"])
            text = html_to_text(d.get("message", ""))
            author = d.get("userfullname", "")
            notes.append(Notification(
                key=f"news:{did}", kind="announcement", course=names.get(forum["course"], ""),
                title=html.unescape(d.get("subject") or d.get("name", "")),
                body=(f"{author}：\n" if author else "") + text,
                url=f"{ctx.client.base_url}/mod/forum/discuss.php?d={did}",
                summarize=len(text) > 300,
            ))
    return notes


def check_materials(ctx: Context) -> list[Notification]:
    notes = []
    for c in ctx.courses:
        sections = ctx.client.call("core_course_get_contents", courseid=c["id"])
        for sec in sections:
            for m in sec.get("modules", []):
                if m.get("modname") not in MATERIAL_MODS or not m.get("uservisible", True):
                    continue
                contents = m.get("contents") or []
                stamp = max([int(f.get("timemodified") or 0) for f in contents], default=0)
                prefix = f"material:{m['id']}:"
                updated = ctx.state.has_prefix(prefix)
                files = [f["filename"] for f in contents if f.get("type") == "file"][:5]
                notes.append(Notification(
                    key=f"{prefix}{stamp}", kind="material", course=course_name(c),
                    title=("教材更新：" if updated else "新教材：") + html.unescape(m.get("name", "")),
                    body="\n".join(f"• {f}" for f in files),
                    url=m.get("url", ""),
                ))
    return notes


def check_grades(ctx: Context) -> list[Notification]:
    notes = []
    for c in ctx.courses:
        try:
            data = ctx.client.call("gradereport_user_get_grade_items", courseid=c["id"], userid=ctx.userid)
        except MoodleError as e:
            log.info("grades unavailable for %s: %s", course_name(c), e)
            continue
        for ug in data.get("usergrades", []):
            for item in ug.get("gradeitems", []):
                if item.get("itemtype") in ("course", "category") or item.get("graderaw") is None:
                    continue
                shown = html_to_text(item.get("gradeformatted", "")) or str(item["graderaw"])
                rng = html_to_text(item.get("rangeformatted", ""))
                notes.append(Notification(
                    key=f"grade:{c['id']}:{item['id']}:{shown}", kind="grade", course=course_name(c),
                    title=f"成績公布：{html.unescape(item.get('itemname') or '')}",
                    body=f"分數：{shown}" + (f"（範圍 {rng}）" if rng else ""),
                    url=f"{ctx.client.base_url}/grade/report/user/index.php?id={c['id']}",
                ))
    return notes


CHECKERS: dict[str, Callable[[Context], list[Notification]]] = {
    "assignments": check_assignments,
    "announcements": check_announcements,
    "materials": check_materials,
    "grades": check_grades,
}
