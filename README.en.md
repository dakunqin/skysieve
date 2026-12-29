# SkySieve

[简体中文](README.md) · **English** · [Docker](#docker) · [CLI](#cli) · [MCP and Codex](#mcp-and-codex)

Compare round-trip fares across airports and dates. Set a target price, track changes in a local dashboard, and receive alerts through Telegram, Feishu or email.

![Dashboard with the lowest fare per check in green and the target in orange](docs/images/dashboard.png)

*The dashboard is in Chinese. Screenshots show sample data, not live prices.*

| Goal | Entry point | How it works |
|---|---|---|
| Check round-trip tickets and monitor prices | Dashboard, CLI with --return-date, MCP | [SerpApi](https://serpapi.com/google-flights-api) key required. One adult in economy |
| Search one-way, open-jaw or self-transfer routes | CLI and MCP | Google Flights by default. Legacy round trips combine two one-way prices. Rate limits and page changes can affect results |
| Estimate baggage, seat and ground costs | CLI with --audit or MCP | Estimates for individual segments without currency conversion |

Enter airport names, comma-separated IATA codes, or a country. Country searches cover up to five representative airports, such as LHR, LGW, MAN, EDI and BHX for the UK or PEK, PVG, CAN, PKX and SZX for mainland China. Check the preview before saving. Airport data comes from [OurAirports](https://ourairports.com/data/) and country labels from Babel.

## Docker

Install Git and Docker with Compose and Linux container support.

~~~sh
git clone https://github.com/dakunqin/skysieve.git
cd skysieve
docker compose up -d --build
docker compose ps
~~~

Once healthy, open **[http://127.0.0.1:8790](http://127.0.0.1:8790)**. The dashboard has no login. Keep the loopback binding and never expose it directly to the internet. For a remote host, run this on your computer and leave the tunnel open.

~~~sh
ssh -N -L 8790:127.0.0.1:8790 user@server
~~~

- **Port conflict**. Add `SKYSIEVE_PORT=18891` to .env in the project directory, run docker compose up -d again, then open http://127.0.0.1:18891 . Use the literal IP address for Host and Origin validation.
- **Persistence**. The named volume data mounts at /home/sieve. The .skysieve folder contains admin.db (rules, history and encrypted settings) and settings.key. Anyone with access to both can decrypt settings. Stop the service before backing up the entire volume. Protect the backup and avoid down -v unless you intend to delete the volume.
- **Scheduling**. Run one instance. The scheduler runs inside the container and defaults to UTC. Chromium and the legacy browser fallback are omitted from the image. SerpApi works without a browser.

Inspect logs, run the CLI, or stop and update the service with these commands.

~~~sh
docker compose logs --tail 80
docker compose exec skysieve skysieve --help
docker compose down
git pull --ff-only
docker compose up -d --build
~~~

## Windows

Install Git and [uv](https://docs.astral.sh/uv/). In PowerShell, run the following commands. Skip the first two if already in the project directory.

~~~powershell
git clone https://github.com/dakunqin/skysieve.git
cd skysieve
uv sync --locked --python 3.12
.venv/Scripts/skysieve-admin.exe
~~~

Alternatively, launch [启动云筛后台.cmd](启动云筛后台.cmd) after installation. Open the same loopback URL as above. Windows uses the current account's DPAPI and stores data under ~/.skysieve. Windows and Docker have separate settings. Re-enter credentials when switching. For legacy browser searches, use Edge or install Chromium with `.venv/Scripts/playwright install chromium`.

## Your first alert

1. Under **接口与推送** (Integrations), save your [SerpApi key](https://serpapi.com/manage-api-key). Configure a notification channel if needed. The test button sends an actual message.
2. Choose **监控规则 → 新建规则** (Rules → New). Set airports, target and currency. For a single date pair, set each earliest date equal to its latest date. Review the resolved airports and save.
3. In **价格概览** (Overview), click **查询并记录** (Check and record). Manual checks do not send alerts. Expand a record for date pairs and missing results. The chart uses valid prices from the last 200 checks. Changing dates, route, currency or nonstop selection starts a new series.
4. Edit the rule, check **参与定时巡检** (Include in scheduled checks), then choose an interval in **定时任务** (Schedule) and apply it. On Windows stay logged in. On Docker keep the container running. Checks stop after the earliest departure date.
5. A fare at or below your target triggers an alert. After successful delivery to any channel, another alert requires a further drop of at least five currency units.

![Rules list with monitoring status and request estimates](docs/images/rules.png)

![Rule editor with airport preview and outbound and inbound date ranges](docs/images/editor.png)

**Request budget.** For each date pair SkySieve selects the cheapest eligible outbound and checks its return offers. This takes up to two requests and does not exhaust all itineraries. Three outbound dates and three return dates cost up to 18 requests per run, or 72 per day at six-hour intervals. Each rule supports up to 31 pairs. Verify fares, checked bags, airport changes, visa requirements and connection protection before booking.

| Channel | Settings |
|---|---|
| Telegram | Bot token and chat ID. Start a chat with the bot first |
| Feishu | Custom bot webhook. Signing is unsupported |
| Email | SMTP SSL host, account, app password and recipient. Default port 465 |

## CLI

Use future dates. In Docker replace `.venv/Scripts/skysieve` with `docker compose exec skysieve skysieve`.

~~~powershell
.venv/Scripts/skysieve roundtrip -f "United Kingdom" -t PVG -d 2027-01-08 --date-end 2027-01-10 --return-date 2027-02-08 --return-end 2027-02-10 -c GBP -o json
.venv/Scripts/skysieve oneway -f LHR -t PVG -d 2027-01-08 --no-interline --audit
.venv/Scripts/skysieve roundtrip -f LON -t TYO --return-from KIX -d 2027-06-01 --min-stay 6 --max-stay 8 --no-interline
.venv/Scripts/skysieve watch --dashboard
~~~

For round-trip fares, use --direct for nonstop options and omit the end dates for a single pair. Standalone searches do not write to dashboard history. The dashboard watch command runs enabled rules and can send alerts. Legacy watch --rules watch_rules.json uses a separate [example file](watch_rules.json) and process environment variables. Edit it before use. The --no-interline flag excludes self-built transfers but allows airline connections.

## MCP and Codex

Merge one stdio entry into your client configuration. Replace the example path with your own.

~~~json
{"mcpServers":{"skysieve":{"command":"C:/path/to/skysieve/.venv/Scripts/skysieve-mcp.exe","args":[]}}}
~~~

For a running Docker deployment use the absolute path to compose.yaml on the Docker host.

~~~json
{"mcpServers":{"skysieve":{"command":"docker","args":["compose","-f","/path/to/skysieve/compose.yaml","exec","-T","skysieve","skysieve-mcp"]}}}
~~~

Use search_roundtrip_fares for exact returns. Other tools include search_oneway_flights, search_roundtrip_or_openjaw_flights and estimate_true_flight_cost. Copy [SKILL.md](SKILL.md) to ~/.codex/skills/skysieve/ and replace relative executable paths with your installation paths. Round-trip CLI and MCP read the same settings as the dashboard in that environment, falling back to SERPAPI_KEY if unset. Keep credentials and databases out of Git.

## Tests

~~~powershell
.venv/Scripts/python -m unittest -v
~~~

Tests use temporary storage and mock fares. No paid key is needed. If queries fail, check the host address, key, quota, dates and container logs.
