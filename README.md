# SkySieve 云筛

本地机票查询与价格监控工具。支持中文管理后台、CLI、MCP 和 Codex 技能。可比较多机场报价、按精确日期查询往返套票、查看价格走势，并通过 Telegram、飞书或邮件接收低价提醒。

## 快速开始

推荐 Windows 10/11、Python 3.12 和 [uv](https://docs.astral.sh/uv/)。管理后台、加密配置和 SerpApi 共享凭据功能依赖 Windows。

~~~powershell
git clone https://github.com/dakunqin/skysieve.git
cd skysieve
uv sync --locked --python 3.12
.venv/Scripts/skysieve-admin.exe
~~~

打开 http://127.0.0.1:8790/ ，在「接口与推送」中设置 SerpApi 密钥，再创建规则。首次查询前请核对请求额度。不要将真实凭据写入仓库。技能示例从项目根目录执行，安装到其他目录后请将相对路径改为本机绝对路径。下文的 C:/path/to/skysieve 需替换为实际项目目录。

## 命令行

在项目根目录运行。已测试 Windows、Python 3.12。新环境用 uv sync --locked --python 3.12 安装，Windows 已有 Edge 时可直接使用，否则运行 .venv/Scripts/playwright install chromium。Linux 和 macOS 请将 Scripts 换成 bin。

~~~powershell
.venv/Scripts/skysieve --help
.venv/Scripts/skysieve oneway -f LHR -t JFK -d 2027-03-12 --no-interline --audit
.venv/Scripts/skysieve oneway -f PVG -t NRT -d 2027-03-12 --hubs HKG --flex 1 -o json
.venv/Scripts/skysieve roundtrip -f LHR -t TYO --return-from KIX -d 2027-03-12 --min-stay 6 --max-stay 8 --no-interline
.venv/Scripts/skysieve watch --rules watch_rules.json -o json
.venv/Scripts/python -m unittest -v
~~~

--flex 向后扩展日期。默认搜索拆票，初次建议用 --no-interline 减少请求量，仍可能包含航司中转，JSON 的 stops 表示中停次数。--audit 在表格模式下使用。时间为机场当地时间，停留按抵达日计算。拆票需自行确认中转签证、重新托运和误机风险。开口程需另计地面交通。未指定 --return-date 时，往返价由两张单程票相加。行李及选座为固定数值估算，按当前币种计入，未做汇率换算，请按售票页面复核。

## 数据源

默认使用 Google Flights。遇到同意页面时，备用浏览器在临时会话拒绝可选 Cookie。Google 页面可能变化或限流，空结果也可能表示数据源失败，注意标准错误输出。SQLite 缓存位于用户目录 .cache/skysieve，有效期 30 分钟。以下配置通过进程环境变量提供，请勿提交密钥。

- DISABLE_BROWSER_FALLBACK=1 禁用浏览器，SKYSIEVE_PROXIES 为逗号分隔的代理地址。
- AMADEUS_CLIENT_ID 和 AMADEUS_CLIENT_SECRET 同时设置后启用 Amadeus，默认 production，测试凭据须设置 AMADEUS_HOSTNAME=test。DISABLE_GOOGLE_FLIGHTS=1 可单独使用 Amadeus。

## 监控

先修改 watch_rules.json 中的示例日期、币种、唯一规则名和目标价。watch 只巡检一次。可在 Windows 任务计划程序中将程序设为项目下 .venv\Scripts\skysieve.exe，参数为 watch --rules "C:\path\to\skysieve\watch_rules.json"，每小时运行一次。确保运行账户能读取通知环境变量。

- Telegram 使用 TELEGRAM_BOT_TOKEN 和 TELEGRAM_CHAT_ID。
- 飞书使用 FEISHU_WEBHOOK_URL。
- 邮件使用 SMTP_HOST、SMTP_PORT（默认 465）、SMTP_USER、SMTP_PASS、ALERT_EMAIL_TO，采用 SSL。

成功推送后，同名规则再次降价至少 5 个货币单位才重发。更改日期或币种时换用新规则名。

## Agent

技能说明见 SKILL.md。MCP 客户端可合并以下 stdio 配置。

~~~json
{"mcpServers":{"skysieve":{"command":"C:/path/to/skysieve/.venv/Scripts/skysieve-mcp.exe","args":[]}}}
~~~

## Windows 中文管理后台

双击 启动云筛后台.cmd，或从项目根目录运行 .venv/Scripts/skysieve-admin.exe 并访问 http://127.0.0.1:8790/ 。只在可信的个人电脑使用，本地服务无账户登录，勿做端口转发。控制台启动时 Ctrl+C 退出，隐藏启动时可通过任务管理器结束命令行为 -m skysieve.admin 的 Python 进程。关闭网页不会删除计划任务。

1. 在“接口与推送”保存 SerpApi Key，可选填 Telegram、飞书自定义机器人（不支持签名）或 SMTP SSL 邮箱。保存后可发送真实测试消息。初始值可从同名环境变量读取，配置加密保存在当前 Windows 用户的 ~/.skysieve/admin.db，规则及历史明文保存在同一数据库。请勿分享数据库。
2. “新建规则”预填英国至上海示例。日期为当地出发日，设成相同起止日可锁定单日。每边最多 5 个机场三字码。允许多机场时返程可能更换机场。仅比较一人经济舱，每组日期选择带令牌的最低去程，再取其返程列表的最低套票总价，非穷举。行李、转机和出票保障需在购买前确认。最多 31 组日期，每组最多两次请求。https://serpapi.com/google-flights-api
3. “价格概览”手动查询只记价，展开记录查看每组日期结果。走势图显示最近 200 条记录中的有效报价。数据不会自动导入旧版 watch_rules.json 或单程缓存。更改日期、航线、币种或直飞条件后，旧历史保留在数据库，界面开启新序列。
4. 勾选“参与定时巡检”，再在“定时任务”选择频率并应用。任务名 SkySieve-ReturnWatch，以当前用户交互登录身份运行 .venv/Scripts/python.exe -m skysieve.admin watch。电脑须开机、联网并已登录。关闭频率会删除该任务。首次达标发送，任一渠道成功后再降 5 单位重发。每次运行只处理未过期规则，过期以最早出发日为准。每条 3×3 规则每三小时最多 144 次请求/日，注意配额。不传 --return-date 的旧版 CLI 及旧 MCP 开口程工具保留原有单程拼接逻辑。
## 统一的 SerpApi 往返入口

CLI 的 roundtrip 指定 --return-date 时、MCP 的 search_roundtrip_fares 和后台均使用同一套票查询与当前 Windows 账户的加密配置。后台未保存该字段时读取 SERPAPI_KEY 环境变量。无需启动网页服务。示例和参数见 [SKILL.md](SKILL.md)。单次查询不写入后台监控历史。要执行已启用的后台规则并记录历史、达标推送，运行 .venv/Scripts/skysieve.exe watch --dashboard。旧版 watch --rules 仍是独立的单程组合监控。

机场数据来自 [OurAirports](https://ourairports.com/data/) 有定期航班的机场快照，国家名称来自 Babel。国家仅选最多五个代表机场，部分国家预设枢纽，其余按机场类型优先、同类按三字码顺序选取。英国覆盖 LHR、LGW、MAN、EDI、BHX，中国大陆覆盖 PEK、PVG、CAN、PKX、SZX。支持目录英文全名及部分中文机场名、常用别名。可用逗号混输。三字码优先作为机场处理，建议国家使用全名。后台预览后按三字码保存。往返机场不同需核实地面交通。

