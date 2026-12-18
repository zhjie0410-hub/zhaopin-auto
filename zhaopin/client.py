# -*- coding: utf-8 -*-
"""智联招聘 HTTP 客户端（纯 urllib，不需要浏览器）。

接口来源（2026-12-18 用夸克登录态抓包确认）：
  · 搜索岗位  POST https://fe-api.zhaopin.com/c/i/search/positions
  · 投递前准备 POST https://fe-api.zhaopin.com/c/pc/alan/jobs/application/preparation
  · 投递      POST https://fe-api.zhaopin.com/c/pc/alan/jobs/application
  · 招呼语    POST https://cgate.zhaopin.com/imapi/imV2/getUserPrologueNew
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
import uuid
from pathlib import Path

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
BASE = "https://fe-api.zhaopin.com"
CGATE = "https://cgate.zhaopin.com"


class ZhaopinError(RuntimeError):
    """接口调用失败。"""


def load_cookie_header(cookie_file: str | None = None) -> str:
    """Cookie 来源优先级：参数文件 > 环境变量 ZHAOPIN_COOKIES(JSON) > 环境变量 ZHAOPIN_COOKIE(原始串)。"""
    if cookie_file:
        p = Path(cookie_file)
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return _cookie_header_from_list(data)
            return str(data).strip()
    raw = os.environ.get("ZHAOPIN_COOKIES", "").strip()
    if raw:
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                return _cookie_header_from_list(data)
            if isinstance(data, dict):
                return "; ".join(f"{k}={v}" for k, v in data.items())
        except Exception:
            pass
        return raw
    raw2 = os.environ.get("ZHAOPIN_COOKIE", "").strip()
    if raw2:
        return raw2
    raise ZhaopinError("没有 cookie：请传 --cookie-file，或设置 ZHAOPIN_COOKIES / ZHAOPIN_COOKIE")


def _cookie_header_from_list(cookies: list) -> str:
    parts = []
    for c in cookies:
        name = c.get("name") or ""
        value = c.get("value") or ""
        domain = c.get("domain") or ""
        if not name or value == "":
            continue
        if domain and "zhaopin" not in domain:
            continue
        parts.append(f"{name}={value}")
    if not parts:
        raise ZhaopinError("cookie 列表里没有 zhaopin 域的 cookie")
    return "; ".join(parts)


class Client:
    def __init__(self, cookie: str):
        self.cookie = cookie
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    # ---------- 底层 ----------
    def _headers(self, extra: dict | None = None) -> dict:
        h = {
            "User-Agent": UA,
            "Referer": "https://www.zhaopin.com/",
            "Origin": "https://www.zhaopin.com",
            "Accept": "application/json, text/plain, */*",
            "Cookie": self.cookie,
        }
        if extra:
            h.update(extra)
        return h

    def _post(self, url: str, payload: dict, timeout: int = 30, retries: int = 3) -> dict:
        import time
        last = None
        for attempt in range(1, retries + 1):
            req = urllib.request.Request(
                url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                method="POST", headers=self._headers({"Content-Type": "application/json"}))
            try:
                with self.opener.open(req, timeout=timeout) as resp:
                    body = resp.read().decode("utf-8", "ignore")
            except urllib.error.HTTPError as e:
                last = ZhaopinError(f"HTTP {e.code}: {e.read()[:200]!r}")
            except Exception as e:
                last = ZhaopinError(f"请求失败: {e}")
            else:
                try:
                    return json.loads(body)
                except Exception as e:
                    last = ZhaopinError(f"返回不是 JSON: {body[:200]!r}")
            if attempt < retries:
                time.sleep(1.5 * attempt)
        raise last if last else ZhaopinError("请求失败")

    # ---------- 业务接口 ----------
    def search(self, keyword: str, city: str = "", page: int = 1, size: int = 20) -> dict:
        payload = {
            "S_SOU_FULL_INDEX": keyword,
            "S_SOU_WORK_CITY": city,
            "S_SOU_POSITION_TYPE": "4",      # 4=实习
            "order": 0,
            "pageSize": size,
            "pageIndex": page,
            "eventScenario": "pcSearchedSouSearch",
            "anonymous": 0,
            "clickFilterBlackCompany": False,
            "platform": 13,
            "version": "0.0.0",
            "sortType": "DEFAULT",
        }
        return self._post(f"{BASE}/c/i/search/positions?platform=13&version=0.0.0", payload)

    def preparation(self, action_id: str | None = None) -> dict:
        payload = {
            "jobCount": 1,
            "rootOrgId": None,
            "staffId": None,
            "isShowAttachmentSelect": True,
            "actionId": action_id or str(uuid.uuid4()),
        }
        return self._post(f"{BASE}/c/pc/alan/jobs/application/preparation?platform=13&version=0.0.0", payload)

    def application(self, job_number: str, city_id: str, resume_number: str,
                    attachment_type: str = "", attachment_file_id: str = "") -> dict:
        payload = {
            "jobNumbers": [job_number],
            "cityIds": [str(city_id)],
            "resumeNumber": resume_number,
            "language": 1,
            "batched": False,
            "inviteCode": "",
            "ignoreIntention": 1,
            "ignoreBlackType": "",
            "deliveryChannelType": 1,
            "extraApplyParams": {},
            "actionId": str(uuid.uuid4()),
            "businessSystem": "1",
            "stSourceCode": 0,
            "businessPlatformSub": 0,
            "businessTagId": "",
            "businessPlatformLabel": 0,
            "pageCode": 4019,
            "jobSource": "SEARCH",
            "attachmentDefaultType": attachment_type or "",
            "attachmentDefaultFileId": attachment_file_id or "",
        }
        return self._post(f"{BASE}/c/pc/alan/jobs/application?platform=13&version=0.0.0", payload)


    def company_positions(self, company_id: str, page: int = 1, size: int = 50) -> dict:
        """公司维度岗位列表（先按公司抓，再二次筛选）。

        对应页面：https://www.zhaopin.com/companydetail/jobs-<companyCode>/
        接口：cgate.zhaopin.com/positionbusiness/searchrecommend/searchPositionsCompany
        """
        payload = {
            "S_SOU_COMPANY_ID": company_id,
            "pageSize": size,
            "pageIndex": page,
            "S_SOU_SALARY_MIN": ",",
            "S_SOU_SALARY_MAX": ",",
            "S_SOU_WORK_CITY": "",
            "S_SOU_JD_JOB_LEVEL": "",
        }
        return self._post(f"{CGATE}/positionbusiness/searchrecommend/searchPositionsCompany?platform=13&version=0.0.0",
                          payload)

    def prologue(self, position_name: str) -> dict:
        """取该岗位对应的招呼语文本（投递后面板展示的打招呼内容）。"""
        return self._post(f"{CGATE}/imapi/imV2/getUserPrologueNew?platform=13&version=0.0.0",
                          {"positionName": position_name, "prologueScene": 0})
