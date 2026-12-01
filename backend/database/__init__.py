import json
import secrets
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from backend.config import LOCAL_UPLOAD_LICENSE, UNKNOWN_LICENSE
from backend.services.deduplicator import is_similar
from backend.services.naming import generate_card_title, generate_cat_name
from backend.services.validator import InvalidImage

_rng = secrets.SystemRandom()


def random_auto_rating() -> int:
    return _rng.randint(1, 4)

VIEWS = {
    "all": "1",
    "pending": "status='pending'",
    "selected": "status='selected'",
    "favorites": "favorite=1",
    "rejected": "status='rejected'",
    "duplicates": "duplicate_group IS NOT NULL",
    "anomalies": "COALESCE(json_extract(measurements,'$.transparency_anomaly'), "
                 "json_extract(measurements,'$.checkerboard_suspect'), 0)=1",
    "hd": "json_extract(measurements,'$.grade') IN ('S','A')",
}
SORTS = {
    "newest": "id DESC",
    "quality": "recommended DESC, MAX(json_extract(measurements,'$.width'), "
               "json_extract(measurements,'$.height')) DESC, id DESC",
    "rating": "rating DESC, id DESC",
    "oldest": "id ASC",
}
ART_STYLE_SQL = ("COALESCE(json_extract(measurements,'$.artStyle'), CASE "
                 "WHEN json_extract(measurements,'$.original_format')='JPEG' THEN 'full_art' ELSE 'cutout' END)")
SOURCE_LICENSE_SQL = "CASE WHEN website='local' AND license='' THEN ? ELSE license END"
CARD_STAT_KEYS = ("cuteness", "clinginess", "appetite", "chaos")


def normalize_card_stats(raw):
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = {}
    if not isinstance(raw, dict):
        raw = {}
    result = {}
    for key in CARD_STAT_KEYS:
        value = raw.get(key)
        if isinstance(value, bool) or value is None:
            result[key] = None
        elif isinstance(value, (int, float)):
            iv = int(round(value))
            result[key] = iv if 0 <= iv <= 100 else None
        else:
            result[key] = None
    return result


def compact_card_stats(raw):
    return {key: value for key, value in normalize_card_stats(raw).items() if value is not None}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def encode(value):
    return json.dumps(value, ensure_ascii=False)


class Database:
    def __init__(self, path: Path):
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        self._migrate_schema()

    def _migrate_schema(self):
        existing = {row["name"] for row in self.read("PRAGMA table_info(assets)")}
        additions = (
            ("card_title", "TEXT NOT NULL DEFAULT ''"),
            ("card_desc", "TEXT NOT NULL DEFAULT ''"),
            ("card_stats", "TEXT NOT NULL DEFAULT '{}'"),
        )
        removals = ("color", "pose", "notes", "rarity", "tags")
        with self.conn:
            for column, definition in additions:
                if column not in existing:
                    self.read(f"ALTER TABLE assets ADD COLUMN {column} {definition}")
            for column in removals:
                if column in existing:
                    self.read(f"ALTER TABLE assets DROP COLUMN {column}")
        self._backfill_missing_names()

    def used_names(self) -> set[str]:
        return {row["name"].strip() for row in self.read("SELECT name FROM assets WHERE TRIM(name)<>''")}

    def _backfill_missing_names(self):
        rows = list(self.read(
            "SELECT id, name, card_title, rating FROM assets WHERE TRIM(name)='' OR TRIM(card_title)='' ORDER BY id"
        ))
        if not rows:
            return
        used = self.used_names()
        updates = []
        for row in rows:
            asset_id = row["id"]
            next_name = (row["name"] or "").strip()
            if not next_name:
                next_name = generate_cat_name(used, seed=f"cat-name:{asset_id}")
                used.add(next_name)
            next_title = (row["card_title"] or "").strip()
            if not next_title:
                next_title = generate_card_title(int(row["rating"] or 0), seed=f"cat-title:{asset_id}")
            updates.append((next_name, next_title, asset_id))
        with self.conn:
            self.conn.executemany("UPDATE assets SET name=?, card_title=? WHERE id=?", updates)

    def write(self, sql, args=()):
        with self.conn:
            return self.conn.execute(sql, args)

    def read(self, sql, args=()):
        return self.conn.execute(sql, args)

    def recover(self):
        with self.conn:
            ids = [r["id"] for r in self.read("SELECT id FROM tasks WHERE status IN ('running','pausing')")]
            self.read("UPDATE task_candidates SET status='queued' WHERE status='working'")
            self.read("UPDATE tasks SET status='paused',updated_at=? WHERE status IN ('running','pausing')", (now(),))
            for task in ids:
                self.read("INSERT INTO task_logs(task_id,time,level,message) VALUES(?,?,?,?)",
                          (task, now(), "warning", "上次运行已中断，继续任务可从记录的进度恢复。"))

    def next_asset_id(self):
        with self.conn:
            n = self.read("INSERT INTO counters VALUES ('asset',1) "
                          "ON CONFLICT(key) DO UPDATE SET value=value+1 RETURNING value").fetchone()[0]
        return f"cat_{n:06d}"

    def _assets(self, rows):
        items = []
        for row in rows:
            asset = dict(row)
            asset.update(json.loads(asset.pop("measurements")))
            asset.setdefault("artStyle", "full_art" if asset.get("original_format") == "JPEG" else "cutout")
            asset.setdefault("hasAlpha", asset["artStyle"] == "cutout")
            asset["stars"] = asset["rating"]
            for field in ("favorite", "recommended"):
                asset[field] = bool(asset[field])
            asset["card_title"] = asset.get("card_title") or ""
            asset["card_desc"] = asset.get("card_desc") or ""
            asset["card_stats"] = normalize_card_stats(asset.get("card_stats"))
            asset["sources"] = []
            items.append(asset)
        # SQLite installations vary in the number of bind parameters supported.
        for start in range(0, len(items), 500):
            indexed = {item["id"]: item["sources"] for item in items[start:start + 500]}
            params = ",".join("?" for _ in indexed)
            for src in self.read(
                f"SELECT asset_id,website,page_url,image_url,author,{SOURCE_LICENSE_SQL} AS license,license_url "
                f"FROM asset_sources WHERE asset_id IN ({params}) ORDER BY id", [LOCAL_UPLOAD_LICENSE, *indexed]
            ):
                source = dict(src)
                indexed[source.pop("asset_id")].append(source)
        return items

    def asset(self, asset_id):
        return next(iter(self._assets(self.read("SELECT * FROM assets WHERE id=?", (asset_id,)))), None)

    def assets(self, *, view, sort, source, breed, q, grade, group, limit, offset,
               stars=None, art_style=None):
        clauses, args = [VIEWS[view]], []
        for col, value in (("breed", breed), ("duplicate_group", group),
                           ("json_extract(measurements,'$.grade')", grade)):
            if value:
                clauses.append(f"{col}=?")
                args.append(value)
        if stars is not None:
            clauses.append("rating=?")
            args.append(stars)
        if art_style:
            clauses.append(f"{ART_STYLE_SQL}=?")
            args.append(art_style)
        if source:
            clauses.append("EXISTS(SELECT 1 FROM asset_sources WHERE asset_id=assets.id AND website=?)")
            args.append(source)
        if q:
            for term in q.split():
                clauses.append("instr(lower(id||' '||title||' '||name||' '||breed||' '||"
                               "card_title||' '||card_desc), lower(?))>0")
                args.append(term)
        where = " AND ".join(clauses)
        total = self.read(f"SELECT COUNT(*) FROM assets WHERE {where}", args).fetchone()[0]
        items = self._assets(self.read(f"SELECT * FROM assets WHERE {where} ORDER BY {SORTS[sort]} "
                                       "LIMIT ? OFFSET ?", [*args, limit, offset]))
        return {"total": total, "items": items}

    def overview(self):
        counts = ",".join(f"COUNT(CASE WHEN {clause} THEN 1 END) AS {view}"
                          for view, clause in VIEWS.items() if view != "all")
        result = dict(self.read(f"SELECT COUNT(*) AS total,{counts},"
                                "COALESCE(SUM(json_extract(measurements,'$.storage_bytes')),0) AS disk_bytes "
                                "FROM assets").fetchone())
        result["downloaded"] = self.read("SELECT COUNT(*) FROM assets WHERE EXISTS ("
                                         "SELECT 1 FROM asset_sources WHERE asset_id=assets.id AND website<>'local')"
                                         ).fetchone()[0]
        filters = {
            "breeds": [dict(r) for r in self.read(
                "SELECT breed AS value, COUNT(*) AS count FROM assets "
                "WHERE breed<>'' GROUP BY breed ORDER BY count DESC,value")],
            "sources": [dict(r) for r in self.read(
                "SELECT website AS value,COUNT(DISTINCT asset_id) AS count FROM asset_sources "
                "GROUP BY website ORDER BY count DESC,value")],
            "licenses": [dict(r) for r in self.read(
                f"SELECT COALESCE(NULLIF({SOURCE_LICENSE_SQL},''),?) AS value,COUNT(DISTINCT asset_id) AS count "
                "FROM asset_sources JOIN assets ON assets.id=asset_id WHERE status='selected' "
                "GROUP BY value ORDER BY count DESC,value", (LOCAL_UPLOAD_LICENSE, UNKNOWN_LICENSE))],
        }
        result["filters"] = filters
        return result

    def patch_assets(self, ids, patch, *, auto_rate=False):
        updated = 0
        with self.conn:
            for asset_id in dict.fromkeys(ids):
                row = self.read("SELECT rating, card_stats FROM assets WHERE id=?", (asset_id,)).fetchone()
                if row is None:
                    continue
                changes = patch.copy()
                if (auto_rate and changes.get("status") == "selected"
                        and not changes.get("rating") and row["rating"] == 0):
                    changes["rating"] = random_auto_rating()
                if "name" in changes and not str(changes["name"] or "").strip():
                    changes["name"] = generate_cat_name(self.used_names())
                if "card_stats" in changes:
                    merged_stats = normalize_card_stats(row["card_stats"])
                    incoming = changes["card_stats"]
                    if incoming is None:
                        merged_stats = {key: None for key in CARD_STAT_KEYS}
                    elif isinstance(incoming, dict):
                        for key in CARD_STAT_KEYS:
                            if key in incoming:
                                merged_stats[key] = incoming[key]
                    changes["card_stats"] = encode(compact_card_stats(merged_stats))
                if changes:
                    assignments = ",".join(f"{key}=?" for key in changes)
                    self.read(f"UPDATE assets SET {assignments} WHERE id=?", (*changes.values(), asset_id))
                updated += 1
        return updated

    def _add_source(self, asset_id, candidate):
        fields = ("website", "page_url", "image_url", "author", "license", "license_url")
        self.read("INSERT OR IGNORE INTO asset_sources(asset_id,website,page_url,image_url,author,license,license_url) "
                  "VALUES(?,?,?,?,?,?,?)", (asset_id, *(candidate[field] for field in fields)))

    def merge_exact(self, sha256, candidate, *, art_style=None, local_import=False):
        with self.conn:
            row = self.read(
                f"SELECT id, {ART_STYLE_SQL} AS art_style FROM assets WHERE sha256=?",
                (sha256,)).fetchone()
            if row:
                requested = art_style or (row["art_style"] if local_import else "cutout")
                if requested != row["art_style"]:
                    raise InvalidImage(f"相同原图已按 {row['art_style']} 入库，请使用同一画面类型。")
                self._add_source(row["id"], candidate)
                return row["id"]

    def add_asset(self, asset_id, metrics, candidate, metadata=None):
        fields = {
            "id": asset_id, "sha256": metrics["sha256"], "title": candidate["title"] or asset_id,
            "breed": candidate["breed"], "measurements": encode(metrics), "created_at": now(),
        }
        fields.update(metadata or {})
        if not str(fields.get("name") or "").strip():
            fields["name"] = generate_cat_name(self.used_names(), seed=f"cat-name:{asset_id}")
        if not str(fields.get("card_title") or "").strip():
            fields["card_title"] = generate_card_title(int(fields.get("rating") or 0), seed=f"cat-title:{asset_id}")
        if "card_stats" in fields:
            fields["card_stats"] = encode(compact_card_stats(fields["card_stats"]))
        placeholders = ",".join("?" for _ in fields)
        with self.conn:
            self.read(
                f"INSERT INTO assets({','.join(fields)}) VALUES({placeholders})", tuple(fields.values()),
            )
            self._add_source(asset_id, candidate)
            self._group_duplicates(asset_id, metrics)

    def _group_duplicates(self, asset_id, metrics):
        matches = {}
        groups = set()
        for row in self.read("SELECT id,duplicate_group,measurements FROM assets WHERE id<>?", (asset_id,)):
            details = json.loads(row["measurements"])
            if is_similar(metrics, details):
                matches[row["id"]] = details
                if row["duplicate_group"]:
                    groups.add(row["duplicate_group"])
        if not matches:
            return
        for group in groups:
            matches.update((row["id"], json.loads(row["measurements"])) for row in self.read(
                "SELECT id,measurements FROM assets WHERE duplicate_group=?", (group,)))
        matches[asset_id] = metrics
        group = min(groups or matches.keys())
        best = max(matches, key=lambda key: (matches[key]["subject_width"] * matches[key]["subject_height"],
                                            matches[key]["width"] * matches[key]["height"], key))
        self.conn.executemany("UPDATE assets SET duplicate_group=?,recommended=? WHERE id=?",
                              ((group, key == best, key) for key in matches))

    def selected_assets(self, licenses, *, rated_only=False, asset_ids=None):
        sql = "SELECT * FROM assets WHERE status='selected' AND (NOT ? OR rating>0)"
        args = [rated_only]
        if asset_ids is not None:
            if not asset_ids:
                return []
            sql += " AND id IN (" + ",".join("?" for _ in asset_ids) + ")"
            args.extend(asset_ids)
        items = self._assets(self.read(sql + " ORDER BY id", args))
        if not licenses:
            return items
        selected = []
        for asset in items:
            matches = [source for source in asset["sources"] if (source["license"] or UNKNOWN_LICENSE) in licenses]
            if matches:
                asset["sources"] = matches + [source for source in asset["sources"] if source not in matches]
                selected.append(asset)
        return selected

    def create_task(self, sources, keywords, limit):
        task_id = uuid4().hex
        timestamp = now()
        with self.conn:
            self.read("INSERT INTO tasks VALUES(?,?,?,?,?,?,?)",
                      (task_id, "queued", encode(sources), encode(keywords), limit, timestamp, timestamp))
            self.conn.executemany("INSERT INTO task_sources VALUES(?,?,'queued')",
                                  ((task_id, source) for source in sources))
        return task_id

    def tasks(self, task_id=None):
        if task_id:
            rows = list(self.read("SELECT * FROM tasks WHERE id=?", (task_id,)))
        else:
            rows = list(self.read("SELECT * FROM tasks ORDER BY rowid DESC LIMIT 30"))
        result = []
        for row in rows:
            task = dict(row)
            task["limit"] = task.pop("requested")
            task["sources"], task["keywords"] = json.loads(task["sources"]), json.loads(task["keywords"])
            counters = self.read(
                "SELECT status,COUNT(*) AS n FROM task_candidates WHERE task_id=? GROUP BY status", (task["id"],))
            counts = defaultdict(int, {c["status"]: c["n"] for c in counters})
            for status in ("accepted", "merged", "failed", "skipped"):
                task[status] = counts[status]
            task["processed"] = sum(task[status] for status in ("accepted", "merged", "failed", "skipped"))
            task["discovered"] = sum(counts.values())
            task["downloaded"], task["retryable"] = self.read(
                "SELECT COALESCE(SUM(downloaded),0),COALESCE(SUM(retryable),0) FROM task_candidates WHERE task_id=?",
                (task["id"],)).fetchone()
            task["retryable"] += self.read("SELECT COUNT(*) FROM task_sources WHERE task_id=? AND status='failed'",
                                           (task["id"],)).fetchone()[0]
            log_limit = 200 if task_id else 20
            task["logs"] = [dict(log) for log in reversed(list(self.read(
                "SELECT time,level,message FROM task_logs WHERE task_id=? ORDER BY id DESC LIMIT ?",
                (task["id"], log_limit))))]
            result.append(task)
        return (result[0] if result else None) if task_id else result

    def task_status(self, task_id):
        return self.read("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()[0]

    def set_task_status(self, task_id, status):
        self.write("UPDATE tasks SET status=?,updated_at=? WHERE id=?", (status, now(), task_id))

    def log(self, task_id, message, level="info"):
        with self.conn:
            self.read("INSERT INTO task_logs(task_id,time,level,message) VALUES(?,?,?,?)",
                      (task_id, now(), level, message))
            self.read("UPDATE tasks SET updated_at=? WHERE id=?", (now(), task_id))

    def queue_candidate(self, task_id, candidate, limit):
        url_key = (candidate["website"], candidate["image_url"])
        with self.conn:
            if self.read("SELECT 1 FROM asset_sources WHERE website=? AND image_url=?", url_key).fetchone():
                return False
            if self.read("SELECT 1 FROM task_candidates WHERE website=? AND image_url=? AND status='skipped'",
                         url_key).fetchone():
                return False
            if self.read("SELECT COUNT(*) FROM task_candidates WHERE task_id=?", (task_id,)).fetchone()[0] >= limit:
                return False
            return self.read(
                "INSERT OR IGNORE INTO task_candidates(task_id,website,image_url,metadata,width,height) VALUES(?,?,?,?,?,?)",
                (task_id, *url_key, encode(candidate), candidate["width"], candidate["height"])).rowcount == 1

    def claim_candidate(self, task_id, sources):
        with self.conn:
            in_progress = {row["website"]: row["n"] for row in self.read(
                "SELECT website,COUNT(*) AS n FROM task_candidates WHERE task_id=? AND status='working' "
                "GROUP BY website", (task_id,))}
            ready = [key for key, adapter in sources.items() if in_progress.get(key, 0) < adapter.concurrency]
            if not ready:
                return None
            placeholders = ",".join("?" for _ in ready)
            return self.read(
                "UPDATE task_candidates SET status='working' WHERE id=(SELECT id FROM task_candidates "
                f"WHERE task_id=? AND status='queued' AND website IN ({placeholders}) "
                "ORDER BY MAX(width,height) DESC,id LIMIT 1) "
                "RETURNING id,metadata,downloaded", (task_id, *ready)).fetchone()

    def finish_candidate(self, candidate_id, status, downloaded, retryable=False):
        self.write("UPDATE task_candidates SET status=?,downloaded=?,retryable=? WHERE id=?",
                   (status, downloaded, retryable, candidate_id))

    def retry_task(self, task_id):
        with self.conn:
            self.read("UPDATE task_candidates SET status='queued',retryable=0 "
                      "WHERE task_id=? AND status='failed' AND retryable=1", (task_id,))
            self.read("UPDATE task_sources SET status='queued' WHERE task_id=? AND status='failed'", (task_id,))
            self.read("UPDATE tasks SET status='queued',updated_at=? WHERE id=?", (now(), task_id))
