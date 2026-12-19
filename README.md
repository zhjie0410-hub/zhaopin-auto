# 智联招聘自动投递（zhaopin-auto）

对标 `shixiseng-auto`：**采集 → 打分 → 自动投递 → 自动打招呼语**，纯 HTTP（无浏览器），可跑 GitHub Actions。

> 数据来源：智联招聘（zhaopin.com）官网登录态 Cookie。
> 接口为 2026-12-18 抓包确认的 `fe-api.zhaopin.com` 公开接口。

## 一、它做了什么

```
1. **公司维度采集**：按公司名单（与实习僧同款 13 家）逐家调
   POST cgate.zhaopin.com/positionbusiness/searchrecommend/searchPositionsCompany
   翻页抓该公司在招岗位（每页 50，最多 20 页/公司）
2. **二次筛选**：只留「工作性质=实习」且标题命中方向词
   （数据分析/数据科学/商业分析/策略运营/经营分析/策略分析/数据挖掘/数据运营）的岗位
3. **打分**：方向 + 技能关键词（SQL/Python/AB实验/指标体系/归因/…）+ 城市 + 新鲜度
4. **投递**：POST fe-api.zhaopin.com/c/pc/alan/jobs/application
   自动带「在线简历」+「附件简历」（没设默认附件时自动取最新上传的 PDF）
5. **招呼语**：投递时智联服务端按账号的「打招呼语」自动发给 HR
   （接口 imapi/imV2/getUserPrologueNew 可读取本次使用的招呼语文案）
6. **记录**：data/jobs.db（岗位库 + 投递记录），自动去重、每日上限
```

## 二、目录

```
zhaopin-auto/
├── zhaopin/
│   ├── client.py     # 接口客户端（搜索 / 投递准备 / 投递 / 招呼语）
│   ├── pipeline.py   # 采集 → 打分 → 投递 主流程
│   ├── state.py      # SQLite：岗位库 + 投递记录
│   └── __main__.py   # 命令行入口
├── config.json       # 你的配置（关键词、城市、上限）
├── config.example.json
├── data/jobs.db      # 运行后生成（岗位库 + 投递记录）
└── .github/workflows/zhaopin.yml
```

## 三、需要准备：智联 Cookie

本工具用**登录态 Cookie** 调接口。获取方式：

1. 用浏览器扫码登录 `https://www.zhaopin.com/`
2. 随便打开 DevTools → Network → 复制请求头里的 `Cookie`
3. 或者用 Cookie 导出方式得到 **JSON 数组**（每个元素含 `name/value/domain`）

两种格式都支持：

```
export ZHAOPIN_COOKIE="a=1; b=2; ..."       # 原始 cookie 串
export ZHAOPIN_COOKIES='[{"name":"a","value":"1","domain":".zhaopin.com"}]'  # JSON 数组
```

## 四、本地使用

```bash
# 只采集+打分
python -m zhaopin collect --cookie-file cookies.json

# 投递预检（不真投）
python -m zhaopin apply --cookie-file cookies.json

# 正式采集+投递（--yes 才真投）
python -m zhaopin run --yes --cookie-file cookies.json
```

常用参数：`--pages 3`（每关键词翻几页）、`--limit 5`（本次最多投几份）、`--db data/jobs.db`

> 不加 `--yes` 时只是预检：会打印候选、招呼语，不发送投递请求。

## 五、GitHub Actions

仓库 Secret 里配置 `ZHAOPIN_COOKIES`（上面 JSON 数组格式，只保留 zhaopin 域的 cookie 即可）。

- 定时：每天 `UTC 22:20`（北京时间 06:20）和 `UTC 04:00`（北京时间 12:00）各跑一次 `run --yes`（GitHub cron 常有几小时延迟）
- 手动：Actions → `智联招聘自动投递` → Run workflow（mode: run / collect / dryrun）

## 六、注意事项

1. **反爬**：智联有 EO-Bot 验证（`EO-Bot-Js-Token`/`EO-Bot-Captcha-Token` 等 Cookie），Cookie 失效后会返回验证码或日志出现"请先登录"，重新登录后更新 Secret 即可。
2. **招呼语**：使用的是智联账号里已设置的「打招呼语」，投递时服务端自动发给 HR（可在智联消息设置里修改）。本项目会读取并打印本次使用的招呼语。
3. **频率**：默认每次最多 5 份、每日最多 20 份，`apply.enabled/false` 可关闭投递。
4. 岗位的 `rootOrgId/staffId` 不是每个岗位都返回，投递准备接口传 `null` 也能正常拿到简历列表。

## 七、公司名单（与实习僧一致）

`config.json` 里 `search.only_big_companies=true` + `search.company_keywords`（13 家，与实习僧的 `search.company_keywords` 完全一致）：

字节跳动、滴滴、快手、小红书、得物App、百度、NIO蔚来、美团、哔哩哔哩、小米、网易、携程、京东

- 公司名匹配用 `match.company_aliases`（智联上的公司全称，如「上海蔚来汽车有限公司」→ 蔚来、「得物」→ 得物App）
- `match.exclude_companies` 是黑名单（默认沿用实习僧的「飞未云科」「万宝盛华」）
- 说明：实习僧配置里把「字节跳动」放在 exclude_companies；智联这边先**没有**排除字节（因为按 13 家名单筛完后唯一方向匹配的就是字节的「数据分析实习生-业务中台」）。若要排除，把它加回 `exclude_companies` 即可。

## 八、运行频率

- GitHub Actions：`.github/workflows/zhaopin.yml` 里 `cron: "20 22 * * *"`（北京 06:20）和 `cron: "0 4 * * *"`（北京 12:00）→ **每天 2 次**（GitHub cron 常有几小时延迟）
- 可手动触发：Actions → 智联招聘自动投递 → Run workflow，`mode=run/collect/dryrun`
- 目前为每天 2 次（北京 06:20、12:00）；因 GitHub 延迟，实际执行时间可能偏后几小时

## 九、公司维度采集（2026-12-18 改版）

之前是「关键词搜索 10 页 → 再用公司名过滤」，命中极少。现在改成**先按公司抓、再二次筛**：

```
POST https://cgate.zhaopin.com/positionbusiness/searchrecommend/searchPositionsCompany
body: {"S_SOU_COMPANY_ID":"CZ469217510","pageSize":50,"pageIndex":1,
       "S_SOU_SALARY_MIN":",","S_SOU_SALARY_MAX":",","S_SOU_WORK_CITY":"","S_SOU_JD_JOB_LEVEL":""}
```

公司 code 表（`config.json` → `search.companies`）：

| 公司 | code | 智联在招数 |
|---|---|---|
| 字节跳动 | CZ469217510 | 281 |
| 美团 | CZ383625320（北京三快在线科技） | 1000（封顶） |
| 网易 | CZ147576900 | 92 |
| 小米 | CZ483710520 | 177 |
| NIO蔚来 | CZ279171030 | 203 |
| 京东 | CZ192921310 | 1000（封顶） |
| 得物App | CZ699283530 | 10 |
| 百度 | CZ000147540 | 2 |
| 携程 | CZ270820210 | 20 |
| 滴滴 | CZ497850020 | 0 |
| 小红书 | CZ582046620 | 0 |
| 哔哩哔哩 | CZ467145980 | 0 |
| 快手 | CZ264657880（北京达佳互联信息技术有限公司，快手官方公司页） | 0 |

首次实测：共抓 **2785** 个在招岗位 → 实习 157 个 → 方向匹配 **3 个**（美团 数据分析实习生 94 分、字节 数据分析实习生-业务中台 90 分、字节 AI模型数据运营 86 分）。
