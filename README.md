# SkySieve 云筛

**简体中文** · [English](README.en.md) · [Docker 部署](#docker-部署) · [命令行](#命令行) · [MCP 与技能](#mcp-与技能)

输入出发地、目的地和去返日期，比较不同机场与日期的往返总价。设定目标价后，云筛会定期查价，记录价格变化，并通过 Telegram、飞书或邮件发送低价提醒。

![云筛价格概览，绿色折线为每次查到的最低票价，橙色虚线为目标价](docs/images/dashboard.png)

*截图来自本地中文后台，使用模拟价格演示，不能作为当前报价。*

## 选择查询方式

| 需求 | 使用入口 | 数据与限制 |
|---|---|---|
| 查往返套票、追踪历史最低价 | 后台、CLI 的 --return-date、MCP | 需要 [SerpApi](https://serpapi.com/google-flights-api) 密钥，按一名成人经济舱查询 |
| 查单程、开口程、拆票中转 | CLI、MCP | 默认 Google Flights，可能遇到限流或页面变更。旧版往返价为两张单程之和 |
| 估算托运、选座和接驳费 | CLI 的 --audit、MCP | 适用于拆分航段，费用为估值，不自动换汇 |

国家名会展开为最多 5 个代表机场。英国对应 LHR、LGW、MAN、EDI、BHX，中国大陆对应 PEK、PVG、CAN、PKX、SZX。可改填机场英文全名、常用中文名或逗号分隔的三字码。机场名录来自 [OurAirports](https://ourairports.com/data/)，国家名称来自 Babel。

## Docker 部署

安装 Git 和支持 Compose 的 Docker，使用 Linux 容器。在终端运行以下命令。

~~~sh
git clone https://github.com/dakunqin/skysieve.git
cd skysieve
docker compose up -d --build
docker compose ps
~~~

服务显示 healthy 后，用浏览器打开 **[http://127.0.0.1:8790](http://127.0.0.1:8790)**。后台没有登录页，保持默认的本机端口绑定，不要直接暴露到公网。远程服务器可从本机通过 SSH 转发。

~~~sh
ssh -N -L 8790:127.0.0.1:8790 user@server
~~~

- **端口被占用**。在项目根目录的 .env 中写入 `SKYSIEVE_PORT=18891`，再次执行 docker compose up -d，然后访问 http://127.0.0.1:18891 。请使用 127.0.0.1，后台会校验 Host 与 Origin。
- **数据持久化**。Compose 数据卷 data 挂载到 /home/sieve。规则和历史在 .skysieve/admin.db，配置加密密钥在 .skysieve/settings.key。两者同卷，拥有卷读取权限的人也能解密配置。备份前停止服务，保留整卷并限制备份访问。不要使用 down -v，除非确实要删除数据。
- **运行条件**。容器内置巡检，保持单实例运行即可。默认使用 UTC。为减小镜像体积，容器未安装 Chromium，已关闭旧版浏览器备用查询。SerpApi 查询不依赖浏览器。

~~~sh
docker compose logs --tail 80
docker compose exec skysieve skysieve --help
docker compose down
git pull --ff-only
docker compose up -d --build
~~~

## Windows 本机安装

安装 Git 和 [uv](https://docs.astral.sh/uv/)，在 PowerShell 中运行。已克隆仓库时从项目根目录执行第三行即可。

~~~powershell
git clone https://github.com/dakunqin/skysieve.git
cd skysieve
uv sync --locked --python 3.12
.venv/Scripts/skysieve-admin.exe
~~~

也可双击 [启动云筛后台.cmd](启动云筛后台.cmd)。后台地址与 Docker 默认地址相同。Windows 使用当前账户的 DPAPI 保护凭据，数据位于用户目录下的 .skysieve。Windows 和 Docker 各有独立配置，切换时请重新填写密钥。旧版浏览器查询可用本机 Edge，或运行 `.venv/Scripts/playwright install chromium`。

## 第一次监控

1. 打开 **接口与推送**，保存 [SerpApi Key](https://serpapi.com/manage-api-key)。可选填下表中的通知渠道，再点击“发送测试消息”。这会实际发消息。
2. 在 **监控规则 → 新建规则** 输入机场、货币和目标价。先用一个去程日和一个返程日试查，分别将最早与最晚日期设为同一天。核对自动解析的机场后保存。
3. 在 **价格概览** 点击“查询并记录”。手动查询不会推送。展开记录查看各组日期及未匹配数量。走势图使用最近 200 条记录中的有效价格。更换航线、日期、币种或直飞条件会开始新序列。
4. 编辑规则，勾选 **参与定时巡检**，再到 **定时任务** 选择频率并应用。Windows 需要当前用户保持登录，Docker 需要容器运行。最早去程日过后规则停止巡检。
5. 首次达到目标价时触发提醒。任一渠道发送成功后，价格至少再降 5 个报价货币单位才会重发。

![监控规则列表，显示参与巡检的航线与请求量](docs/images/rules.png)

![新建往返规则，预览机场并选择精确日期范围](docs/images/editor.png)

**额度示例**。每组日期先选最低可用去程，再核对对应返程的套票总价，最多请求两次，不能保证穷举所有组合。3 个去程日 × 3 个返程日每轮最多 18 次，每 6 小时运行一次最多 72 次/天。每条规则最多 31 组。购买前请复核实际价格、托运额度、机场变更、签证及转机保障。

| 渠道 | 必填内容 |
|---|---|
| Telegram | Bot Token 和 Chat ID，先与机器人开始对话 |
| 飞书 | 自定义机器人 Webhook，暂不支持签名 |
| 邮件 | SMTP SSL 主机、账号、授权码和收件地址，端口默认 465 |

## 命令行

在 Windows 项目目录执行。Docker 用户将开头的 `.venv/Scripts/skysieve` 替换为 `docker compose exec skysieve skysieve`。请改成未来日期。

~~~powershell
.venv/Scripts/skysieve roundtrip -f "英国" -t "上海浦东" -d 2027-01-08 --date-end 2027-01-10 --return-date 2027-02-08 --return-end 2027-02-10 -c GBP -o json
.venv/Scripts/skysieve oneway -f LHR -t PVG -d 2027-01-08 --no-interline --audit
.venv/Scripts/skysieve roundtrip -f LON -t TYO --return-from KIX -d 2027-06-01 --min-stay 6 --max-stay 8 --no-interline
.venv/Scripts/skysieve watch --dashboard
~~~

套票查询可用 --direct 限定直飞，省略两个截止日即固定日期。单次 CLI 查询不写监控历史。watch --dashboard 执行已启用的后台规则，可能发消息。旧版 watch --rules watch_rules.json 独立读取 [示例规则](watch_rules.json) 和进程环境变量，运行前请修改示例。--no-interline 禁止自行拆票，仍可能包含航司中转。

## MCP 与技能

将以下 stdio 配置合并到客户端，替换 Windows 路径。Docker 可改用下方英文文档中的容器配置。

~~~json
{"mcpServers":{"skysieve":{"command":"C:/path/to/skysieve/.venv/Scripts/skysieve-mcp.exe","args":[]}}}
~~~

使用 search_roundtrip_fares 查精确日期套票。其余工具为 search_oneway_flights、search_roundtrip_or_openjaw_flights 和 estimate_true_flight_cost。将 [SKILL.md](SKILL.md) 复制到 ~/.codex/skills/skysieve/，将其中相对路径替换为实际安装路径。后台、套票 CLI 和 MCP 在同一运行环境共享配置，未保存密钥时回退到 SERPAPI_KEY 环境变量。不要提交真实密钥或数据库。

## 开发验证

~~~powershell
.venv/Scripts/python -m unittest -v
~~~

测试使用临时目录与模拟报价，无需付费 API。若页面能打开但无法查询，先检查地址、密钥、额度和日期，再查看日志。
