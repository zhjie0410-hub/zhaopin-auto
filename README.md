# 智联招聘自动投递（zhaopin-auto）

对标 `shixiseng-auto`：**采集 → 打分 → 自动投递 → 自动打招呼语**，纯 HTTP（无浏览器），可跑 GitHub Actions。

> 数据来源：智联招聘（zhaopin.com）官网登录态 Cookie。
> 接口为 2026-12-18 抓包确认的 `fe-api.zhaopin.com` 公开接口。

## 一、它做了什么

```
1. 搜索：按关键词 + 城市 + 工作性质=实习，调 POST /c/i/search/positions 翻页
2. 打分：标题方向（数据分析/数据科学/商业分析/策略运营/经营分析/用户增长）
        + 技能关键词（SQL/Python/AB实验/指标体系/归因/用户增长…）+ 城市 + 新鲜度
3. 投递：POST /c/pc/alan/jobs/application
        自动挑「在线简历」+「附件简历」默认项提交
4. 招呼语：投递时智联服务端按账号的「打招呼语」自动发给 HR
          （接口 imapi/imV2/getUserPrologueNew 可读取本次使用的招呼语文案）
5. 记录：data/jobs.db（岗位库 + 投递记录），自动去重、每日上限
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

- 定时：每天 `UTC 02:00`（北京时间 10:00）跑一次 `collect + run --yes`
- 手动：Actions → `智联招聘自动投递` → Run workflow（mode: run / collect / dryrun）

## 六、注意事项

1. **反爬**：智联有 EO-Bot 验证（`EO-Bot-Js-Token`/`EO-Bot-Captcha-Token` 等 Cookie），Cookie 失效后会返回验证码或日志出现"请先登录"，重新登录后更新 Secret 即可。
2. **招呼语**：使用的是智联账号里已设置的「打招呼语」，投递时服务端自动发给 HR（可在智联消息设置里修改）。本项目会读取并打印本次使用的招呼语。
3. **频率**：默认每次最多 5 份、每日最多 20 份，`apply.enabled/false` 可关闭投递。
4. 岗位的 `rootOrgId/staffId` 不是每个岗位都返回，投递准备接口传 `null` 也能正常拿到简历列表。
