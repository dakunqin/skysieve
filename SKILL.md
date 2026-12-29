---
name: skysieve
description: 云筛机票比价。使用后台 SerpApi 查询指定去返日期的往返套票，支持国家、机场名称及三字码。也可查单程、开口程、拆票与低价监控。
---

# SkySieve 云筛

## 精确日期往返套票

用户给出去程和返程日期时，优先调用 MCP 的 search_roundtrip_fares，或使用下方 CLI，二选一避免重复消耗额度。自动读取当前 Windows 用户在 http://127.0.0.1:8790/ 保存的 SerpApi 密钥。不需要网页持续运行，不要求用户在对话中提交密钥。

~~~powershell
./.venv/Scripts/skysieve.exe roundtrip --from "英国" --to "中国" --date 2027-01-08 --date-end 2027-01-10 --return-date 2027-02-08 --return-end 2027-02-10 --currency GBP --top 31 --output json
~~~

MCP 参数为 origin、destination、date、return_date，可选 date_end、return_end、currency、direct、top_k。日期按出发机场当地日计算。固定单日省略两个截止日。仅直飞用 --direct。每组日期最多两次请求，最多 31 组。国家只展开最多 5 个代表机场，回答列出 origin 与 destination 实际范围。机场可用 London Heathrow Airport、上海浦东国际机场、LHR,LGW 等。

按返回的 price 报一名成人经济舱往返总价，不叠加单程价格。每个日期组合核对最低可选去程对应的返程，披露 missed 组未匹配及范围限制。is_open_jaw 为真时提示机场接驳、时间和费用。行李及出票保障需复核。密钥缺失时提示到后台“接口与推送”配置。查询失败时不要编造报价。

## 单程、拆票与指定开口程

~~~powershell
./.venv/Scripts/skysieve.exe oneway --from LON --to TYO --date 2027-06-01 --flex 2 --output json
./.venv/Scripts/skysieve.exe roundtrip --from LON --to TYO --return-from KIX --date 2027-06-01 --min-stay 6 --max-stay 8 --output json
~~~

不传 --return-date 的旧版往返为单程组合，使用三字码。非联程自转需提醒提取行李重办值机、过境签证及误机风险。可对旧版分段结果调用 estimate_true_flight_cost 或使用 --audit 估算附加费。

## 巡检

仅在用户要求执行巡检并授权推送时运行，命中规则可能发消息。后台规则使用第一条命令，旧版 JSON 文件规则使用第二条。

~~~powershell
./.venv/Scripts/skysieve.exe watch --dashboard --output json
./.venv/Scripts/skysieve.exe watch --rules ./watch_rules.json --output json
~~~
