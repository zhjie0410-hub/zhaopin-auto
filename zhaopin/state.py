# -*- coding: utf-8 -*-
"""SQLite 存储：岗位库 + 投递记录。"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  job_id      TEXT PRIMARY KEY,
  number      TEXT,
  title       TEXT,
  company     TEXT,
  city        TEXT,
  city_id     TEXT,
  salary      TEXT,
  work_type   TEXT,
  direction   TEXT,
  publish_time TEXT,
  url         TEXT,
  score       REAL,
  verdict     TEXT,
  reasons     TEXT,
  has_applied INTEGER DEFAULT 0,
  first_seen  TEXT,
  updated_at  TEXT
);
CREATE TABLE IF NOT EXISTS applications (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id     TEXT,
  number     TEXT,
  company    TEXT,
  title      TEXT,
  status     TEXT,
  note       TEXT,
  created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_app_job ON applications(job_id);
"""


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---------- 岗位 ----------
    def upsert_job(self, job: dict) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute("""
          INSERT INTO jobs (job_id, number, title, company, city, city_id, salary, work_type,
                            direction, publish_time, url, score, verdict, reasons, has_applied,
                            first_seen, updated_at)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
          ON CONFLICT(job_id) DO UPDATE SET
            number=excluded.number, title=excluded.title, company=excluded.company,
            city=excluded.city, city_id=excluded.city_id, salary=excluded.salary,
            work_type=excluded.work_type, direction=excluded.direction,
            publish_time=excluded.publish_time, url=excluded.url, score=excluded.score,
            verdict=excluded.verdict, reasons=excluded.reasons,
            has_applied=MAX(jobs.has_applied, excluded.has_applied), updated_at=excluded.updated_at
        """, (
            str(job["job_id"]), job.get("number", ""), job.get("title", ""), job.get("company", ""),
            job.get("city", ""), str(job.get("city_id", "")), job.get("salary", ""),
            job.get("work_type", ""), job.get("direction", ""), job.get("publish_time", ""),
            job.get("url", ""), job.get("score", 0), job.get("verdict", ""), job.get("reasons", ""),
            1 if job.get("has_applied") else 0, now, now))
        self.conn.commit()

    def candidates(self, min_score: float = 0) -> list[sqlite3.Row]:
        return self.conn.execute("""
          SELECT * FROM jobs j
          WHERE j.verdict = '推荐' AND j.score >= ?
            AND j.has_applied = 0
            AND NOT EXISTS (SELECT 1 FROM applications a
                            WHERE a.job_id = j.job_id AND a.status = 'success')
          ORDER BY j.score DESC
        """, (min_score,)).fetchall()

    def set_applied_flag(self, job_id: str) -> None:
        self.conn.execute("UPDATE jobs SET has_applied = 1 WHERE job_id = ?", (str(job_id),))
        self.conn.commit()

    def stats(self) -> dict:
        total = self.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        rec = self.conn.execute("SELECT COUNT(*) FROM jobs WHERE verdict='推荐'").fetchone()[0]
        ok = self.conn.execute("SELECT COUNT(*) FROM applications WHERE status='success'").fetchone()[0]
        today = date.today().isoformat()
        today_n = self.conn.execute(
            "SELECT COUNT(*) FROM applications WHERE status='success' AND substr(created_at,1,10)=?",
            (today,)).fetchone()[0]
        return {"jobs": total, "recommended": rec, "applied_total": ok, "applied_today": today_n}

    # ---------- 投递 ----------
    def count_today(self) -> int:
        today = date.today().isoformat()
        return self.conn.execute(
            "SELECT COUNT(*) FROM applications WHERE status='success' AND substr(created_at,1,10)=?",
            (today,)).fetchone()[0]

    def record_application(self, job: dict, status: str, note: str = "") -> None:
        self.conn.execute(
            "INSERT INTO applications (job_id, number, company, title, status, note, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (str(job.get("job_id", "")), job.get("number", ""), job.get("company", ""),
             job.get("title", ""), status, note[:400], datetime.now().isoformat(timespec="seconds")))
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
