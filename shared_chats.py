"""Read local Codex chat metadata without touching transcripts or ownership fields."""
from contextlib import closing
from languages import tr
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import re
import sqlite3
from uuid import UUID


class HistoryError(Exception):
    pass


def clean(text):
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


@dataclass(frozen=True)
class Chat:
    id: str
    title: str
    project: str
    date: str

    def folder(self):
        path = Path(self.project)
        if not path.is_absolute() or not path.is_dir():
            raise HistoryError(tr("Chat folder unavailable on this computer."))
        return path


def history(home):
    files = [p for p in home.glob("state_*.sqlite") if re.fullmatch(r"state_[0-9]+", p.stem)]
    if not files:
        return []
    path = max(files, key=lambda p: int(p.stem.split("_")[1]))
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            db.execute("PRAGMA trusted_schema = OFF")
            fields = {r[1] for r in db.execute("PRAGMA table_info(threads)")}
            if not {"id", "cwd", "title", "updated_at", "archived"} <= fields:
                raise HistoryError(tr("Unsupported local history format."))
            def col(key):
                return key if key in fields else "NULL"

            order = ", ".join([col("recency_at_ms"), col("recency_at") + " * 1000",
                               col("updated_at_ms"), "updated_at * 1000", "0"])
            title = f"COALESCE(NULLIF(trim({col('name')}), ''), NULLIF(trim(title), ''), '')"
            where = ["archived = 0"]
            if "thread_source" in fields:
                where.append("(thread_source IS NULL OR thread_source = 'user')")
            if "source" in fields:
                where.append("source IN ('cli','exec','vscode','appServer','app_server','desktop','chatgpt','unknown')")
            if "attached_thread_parent_id" in fields:
                where.append("attached_thread_parent_id IS NULL")
            query = (f"SELECT id, substr({title},1,180), cwd, COALESCE({order}) AS recent "
                     f"FROM threads WHERE {' AND '.join(where)} ORDER BY recent DESC, id DESC")
            chats = []
            for uid, name, cwd, stamp in db.execute(query):
                try:
                    if not uid or not cwd or str(UUID(uid)) != uid:
                        continue
                    title = clean(name)
                    if not title:
                        continue
                    date = datetime.fromtimestamp(stamp / 1000).strftime("%d.%m.%Y %H:%M")
                    chats.append(Chat(uid, title, cwd, date))
                except (TypeError, AttributeError, ValueError, OSError, OverflowError):
                    continue
            return chats
    except sqlite3.Error as exc:
        raise HistoryError(tr("Could not read chats. Close Codex and try again.")) from exc


def latest(home, project=None):
    target = os.path.normcase(os.path.abspath(project)) if project else None
    for chat in history(home):
        if not target or os.path.normcase(os.path.abspath(chat.project)) == target:
            return chat
    return None


def select(chats, value):
    if value.isdecimal() and len(value) < 10 and 1 <= int(value) <= len(chats):
        return chats[int(value)-1]
    for chat in chats:
        if chat.id == value:
            return chat
    raise HistoryError(tr("Chat not found. Refresh shared chats."))
