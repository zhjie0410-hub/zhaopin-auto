# -*- coding: utf-8 -*-
"""采集 → 打分 → 投递 的主流程。"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from .client import Client, ZhaopinError
from .state import Store

KEY_POINTS = {
    "sql": 8, "python": 6, "excel": 4, "hive": 4, "tableau": 5, "power bi": 4, "powerbi": 4,
    "ab实验": 8, "ab测试": 8, "a/b": 8, "实验": 4, "假设检验": 4,
    "指标体系": 6, "归因": 6, "异动": 4, "漏斗": 4, "留存": 4, "用户分层": 4, "rfm": 4,
    "用户增长": 6, "策略": 4, "补贴": 4, "激励": 4, "商业化": 4,
    "lightgbm": 5, "xgboost": 4, "机器学习": 4, "数据挖掘": 4, "spss": 3, "r语言": 3,
}


def load_config(path: str | Path) -> dict:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"配置文件不存在：{p}")
    return json.loads(p.read_text(encoding="utf-8"))


def pick_direction(title: str, direction_words: dict) -> str:
    for name, words in (direction_words or {}).items():
        if any(w in title for w in words):
            return name
    return ""


def score_job(job: dict, cfg: dict) -> tuple[float, list[str]]:
    reasons: list[str] = []
    total = 60.0
    if job.get("direction"):
        total += 20
        reasons.append(f"方向「{job['direction']}」+20")
    blob = " ".join([job.get("title", ""), job.get("company", ""), job.get("skills", "")]).lower()
    for kw, pts in KEY_POINTS.items():
        if kw in blob:
            total += pts
            reasons.append(f"{kw}+{pts}")
    city = job.get("city", "") or ""
    if any(c in city for c in ("北京", "上海", "杭州", "深圳", "广州")):
        total += 6
        reasons.append("一线城市+6")
    days = job.get("age_days")
    if isinstance(days, int) and days >= 0:
        if days <= 7:
            total += 8
            reasons.append("近7天+8")
        elif days <= 30:
            total += 4
            reasons.append("近30天+4")
    return round(total, 1), reasons


def _days_since(publish_time: str) -> int:
    if not publish_time:
        return -1
    try:
        dt = datetime.strptime(publish_time[:10], "%Y-%m-%d")
        return (datetime.now() - dt).days
    except Exception:
        return -1


def collect_companies(client: Client, cfg: dict, store: Store, *, max_pages: int | None = None) -> dict:
    """按公司抓：先拉每家公司全部在招岗位，再二次筛：实习 + 方向关键词。"""
    search = cfg.get("search", {})
    companies = search.get("companies") or []
    pages = int(max_pages if max_pages is not None else search.get("pages", 20))
    size = int(search.get("page_size", 50))
    match = cfg.get("match", {})
    direction_words = match.get("direction_words") or {}
    exclude_companies = match.get("exclude_companies") or []
    exclude_titles = match.get("exclude_title_keywords") or []
    min_score = float(match.get("min_score", 60))

    seen: set[str] = set()
    kept = 0
    api_failed: list[str] = []
    for c in companies:
        name = c.get("name", "") or ""
        code = (c.get("code") or "").strip()
        if not code:
            print(f"  [{name}] 无公司 code，跳过")
            continue
        total = 0
        got = interns = kept_c = 0
        for page in range(1, pages + 1):
            resp = None
            for attempt in range(3):
                try:
                    resp = client.company_positions(code, page=page, size=size)
                except ZhaopinError as e:
                    print(f"  [{name}/p{page}] 请求失败：{e}")
                    resp = None
                if resp and resp.get("data") is not None and resp.get("statusCode") in (200, None):
                    break
                if attempt < 2:
                    import time as _time
                    _time.sleep(3 * (attempt + 1))
            if resp is None:
                api_failed.append(name)
                break
            data = resp.get("data") or {}
            if page == 1:
                total = int(data.get("count") or 0)
                if not data or resp.get("statusCode") not in (200, None):
                    print(f"  [{name}] 接口返回异常：{json.dumps(resp, ensure_ascii=False)[:260]}")
                    api_failed.append(name)
            lst = data.get("list") or []
            if not lst:
                break
            for it in lst:
                jid = str(it.get("jobId") or "")
                if not jid or jid in seen:
                    continue
                seen.add(jid)
                got += 1
                title = it.get("name") or ""
                company = it.get("companyName") or name
                if it.get("workType") != "实习" and "实习" not in title:
                    continue
                interns += 1
                if any(x and x in company for x in exclude_companies):
                    continue
                if any(w in title for w in exclude_titles):
                    continue
                direction = pick_direction(title, direction_words)
                if not direction:
                    continue
                skills = " ".join(str(s.get("value", "")) for s in (it.get("skillLabel") or []) if isinstance(s, dict))
                job = {
                    "job_id": jid,
                    "number": it.get("number") or "",
                    "title": title,
                    "company": company,
                    "city": it.get("workCity") or "",
                    "city_id": str(it.get("cityId") or ""),
                    "salary": it.get("salaryReal") or "",
                    "work_type": it.get("workType") or "",
                    "direction": direction,
                    "publish_time": it.get("publishTime") or "",
                    "url": it.get("positionURL") or f"https://www.zhaopin.com/jobdetail/{it.get('number','')}.htm",
                    "skills": skills,
                    "has_applied": bool(it.get("hasAppliedPosition")),
                    "age_days": _days_since(it.get("publishTime") or ""),
                }
                score, reasons = score_job(job, cfg)
                job["score"] = score
                job["verdict"] = "推荐" if score >= min_score else "观望"
                job["reasons"] = "；".join(reasons)
                store.upsert_job(job)
                kept_c += 1
                kept += 1
            if data.get("isEndPage"):
                break
            if len(lst) < size:
                # 接口偶尔会在未结束时返回不足一页（实测京东出现过 49/50），不能据此提前结束
                print(f"  [{name}/p{page}] 本页仅 {len(lst)} 条且未标记结束，继续翻页")
        print(f"  [{name}] 在招 {total}，抓取 {got}，其中实习 {interns}，方向匹配 {kept_c}")

    # 旧库里不在当前公司名单的岗位标为跳过，避免 apply 投到名单外
    all_aliases = []
    for c in companies:
        all_aliases.append(c.get("name", "") or "")
        all_aliases.extend(c.get("aliases") or [])
    all_aliases = [a for a in all_aliases if a]
    stale = 0
    for row in store.conn.execute("SELECT job_id, company, verdict FROM jobs").fetchall():
        if not any(a in (row["company"] or "") for a in all_aliases):
            cur = store.conn.execute(
                "UPDATE jobs SET verdict='跳过' WHERE job_id=? AND verdict != '跳过'", (row["job_id"],))
            stale += cur.rowcount
    store.conn.commit()
    if stale:
        print(f"  旧岗位移出推荐（不在当前公司名单）：{stale} 个")
    print(f"  共抓取 {len(seen)} 个岗位，推荐 {kept} 个")
    codes_n = sum(1 for c in companies if (c.get("code") or "").strip())
    if codes_n and len(set(api_failed)) >= codes_n:
        raise ZhaopinError("全部公司接口返回异常/为空，可能是 cookie 失效或被风控，请检查 ZHAOPIN_COOKIES")
    return {"seen": len(seen), "kept": kept, "skipped": len(seen) - kept}


def collect(client: Client, cfg: dict, store: Store, *, max_pages: int | None = None) -> dict:
    search = cfg.get("search", {})
    if search.get("companies"):
        return collect_companies(client, cfg, store, max_pages=max_pages)
    keywords = search.get("keywords") or ["数据分析"]
    cities = search.get("cities") or [""]
    pages = int(max_pages if max_pages is not None else search.get("pages", 3))
    size = int(search.get("page_size", 20))
    match = cfg.get("match", {})
    direction_words = match.get("direction_words") or {}
    exclude_companies = match.get("exclude_companies") or []
    exclude_titles = match.get("exclude_title_keywords") or []
    min_score = float(match.get("min_score", 60))
    only_big = bool(search.get("only_big_companies", False))
    company_kws = search.get("company_keywords") or []
    aliases = match.get("company_aliases") or {}

    def company_ok(company: str) -> bool:
        if not only_big:
            return True
        for kw in company_kws:
            names = [kw] + list(aliases.get(kw) or [])
            if any(n and n in company for n in names):
                return True
        return False

    seen, kept, skipped = set(), 0, 0
    for kw in keywords:
        for city in cities:
            for page in range(1, pages + 1):
                try:
                    resp = client.search(kw, city=city, page=page, size=size)
                except ZhaopinError as e:
                    print(f"  [{kw}/{city}/p{page}] 请求失败：{e}")
                    break
                data = resp.get("data") or {}
                lst = data.get("list") or []
                if not lst:
                    break
                for it in lst:
                    jid = str(it.get("jobId") or "")
                    if not jid or jid in seen:
                        continue
                    seen.add(jid)
                    title = it.get("name") or ""
                    company = it.get("companyName") or ""
                    if not it.get("workType") == "实习" and "实习" not in title:
                        skipped += 1
                        continue
                    if any(c and c in company for c in exclude_companies):
                        skipped += 1
                        continue
                    if any(w in title for w in exclude_titles):
                        skipped += 1
                        continue
                    if not company_ok(company):
                        skipped += 1
                        continue
                    direction = pick_direction(title, direction_words)
                    if not direction:
                        skipped += 1
                        continue
                    skills = " ".join(str(s.get("value", "")) for s in (it.get("skillLabel") or []) if isinstance(s, dict))
                    job = {
                        "job_id": jid,
                        "number": it.get("number") or "",
                        "title": title,
                        "company": company,
                        "city": it.get("workCity") or "",
                        "city_id": str(it.get("cityId") or ""),
                        "salary": it.get("salaryReal") or "",
                        "work_type": it.get("workType") or "",
                        "direction": direction,
                        "publish_time": it.get("publishTime") or "",
                        "url": it.get("positionURL") or f"https://www.zhaopin.com/jobdetail/{it.get('number','')}.htm",
                        "skills": skills,
                        "has_applied": bool(it.get("hasAppliedPosition")),
                        "age_days": _days_since(it.get("publishTime") or ""),
                    }
                    score, reasons = score_job(job, cfg)
                    job["score"] = score
                    job["verdict"] = "推荐" if score >= min_score else "观望"
                    job["reasons"] = "；".join(reasons)
                    store.upsert_job(job)
                    if job["verdict"] == "推荐":
                        kept += 1
                if data.get("isEndPage"):
                    break
    if only_big:
        # 把库里不在当前公司名单的旧岗位标为跳过，避免 apply 时投到名单外的公司
        stale = 0
        for row in store.conn.execute("SELECT job_id, company, verdict FROM jobs").fetchall():
            if not company_ok(row["company"] or ""):
                cur = store.conn.execute(
                    "UPDATE jobs SET verdict='跳过' WHERE job_id=? AND verdict != '跳过'", (row["job_id"],))
                stale += cur.rowcount
        store.conn.commit()
        if stale:
            print(f"  旧岗位移出推荐（不在当前公司名单）：{stale} 个")
    print(f"  搜索去重 {len(seen)} 个，过滤剔除 {skipped} 个，推荐 {kept} 个")
    return {"seen": len(seen), "kept": kept, "skipped": skipped}


def _resume_info(prep: dict) -> tuple[str, str, str]:
    d = prep.get("data") or {}
    resumes = d.get("resumes") or []
    online = resumes[0].get("number") if resumes else ""
    att = d.get("attachmentResumeInfo") or {}
    att_type = str(att.get("defaultAttachmentType") or "")
    att_id = str(att.get("defaultAttachmentPath") or "")
    if not att_id:
        # 没有设置默认附件简历时，用最新上传的附件
        files = att.get("fileList") or []
        pick = next((f for f in files if f.get("attachmentNewest")), files[0] if files else None)
        if pick:
            att_type = att_type or "attachment"
            att_id = str(pick.get("fileId") or "")
    return (online or "", att_type, att_id)


def apply_jobs(client: Client, cfg: dict, store: Store, *, dry_run: bool = True,
               limit: int | None = None) -> dict:
    apply_cfg = cfg.get("apply", {})
    if not dry_run and not apply_cfg.get("enabled", False):
        print("  apply.enabled = false，跳过投递（只做了预检）")
        dry_run = True
    max_per_run = int(limit if limit is not None else apply_cfg.get("max_per_run", 5))
    max_per_day = int(apply_cfg.get("max_per_day", 20))
    today = store.count_today()
    if today >= max_per_day:
        print(f"  今日已投 {today} 份，达上限 {max_per_day}，停止")
        return {"attempted": 0, "success": 0, "failed": 0}
    left = max(0, min(max_per_run, max_per_day - today))

    rows = store.candidates()
    search_cfg = cfg.get("search", {})
    companies_cfg = search_cfg.get("companies") or []
    if companies_cfg:
        all_names = []
        for c in companies_cfg:
            all_names.append(c.get("name", "") or "")
            all_names.extend(c.get("aliases") or [])
        all_names = [n for n in all_names if n]
        rows = [r for r in rows if any(n in (r["company"] or "") for n in all_names)]
    elif search_cfg.get("only_big_companies"):
        kws = search_cfg.get("company_keywords") or []
        aliases = (cfg.get("match") or {}).get("company_aliases") or {}
        def _ok(company: str) -> bool:
            for kw in kws:
                for n in [kw] + list(aliases.get(kw) or []):
                    if n and n in company:
                        return True
            return False
        rows = [r for r in rows if _ok(r["company"] or "")]
    print(f"  候选 {len(rows)} 个，本次最多投 {left} 个{'（预检）' if dry_run else ''}")
    if not rows or left == 0:
        return {"attempted": 0, "success": 0, "failed": 0}

    try:
        prep = client.preparation()
    except ZhaopinError as e:
        print(f"  取简历信息失败：{e}")
        return {"attempted": 0, "success": 0, "failed": 0}
    online_no, att_type, att_id = _resume_info(prep)
    print(f"  在线简历号：{online_no[:24]}… | 附件简历类型：{att_type or '-'} id：{att_id or '-'}")

    n_ok = n_fail = 0
    for row in rows[:left]:
        job = dict(row)
        try:
            pro = client.prologue(job.get("title", ""))
            greeting = ((pro.get("data") or {}).get("text") or "").strip()
        except Exception:
            greeting = ""
        print(f"  ▶ {job['score']:.1f} 分 | {job['company']} | {job['title']}")
        if greeting:
            print(f"    招呼语：{greeting[:60]}…")
        if dry_run:
            print("    （预检）可以投递，本次不发送")
            store.record_application(job, "dry_run", "预检未投")
            continue
        try:
            resp = client.application(job.get("number", ""), job.get("city_id", ""),
                                      online_no, att_type, att_id)
        except ZhaopinError as e:
            print(f"    ❌ 投递失败：{e}")
            store.record_application(job, "failed", str(e))
            n_fail += 1
            continue
        ok = resp.get("error") is False and (resp.get("message") == "SUCCESS" or resp.get("status") == 200)
        if ok:
            note = f"投递成功；招呼语：{greeting[:200]}"
            store.record_application(job, "success", note)
            store.set_applied_flag(str(job.get("job_id")))
            n_ok += 1
            print("    ✅ 已投递（简历+招呼语已发送）")
        else:
            print("    ❌ 投递返回异常：", json.dumps(resp, ensure_ascii=False)[:200])
            store.record_application(job, "failed", json.dumps(resp, ensure_ascii=False)[:300])
            n_fail += 1
    return {"attempted": n_ok + n_fail, "success": n_ok, "failed": n_fail}
