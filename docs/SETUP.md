# Setup in detail

```mermaid
flowchart LR
    subgraph docker ["Docker on your machine"]
        n8n["n8n :5678"]
        runner["n8n runners, runs the Python code"]
        n8n <--> runner
    end
    env[".env + service-account.json"] --> setup["setup.sh"]
    setup -- "credentials + workflow" --> n8n
    n8n -- "service account" --> sheets[("Google Sheets")]
    n8n -- "API key" --> openai["OpenAI"]
```

## 1. Google Sheet

A spreadsheet holds several sheets, listed at the bottom (Sheet1, ...).

1. Go to sheets.google.com > **Blank spreadsheet** and name it `ShopNow Support Data`.
2. Right-click `Sheet1` > **Rename** > `Team Directory`.
3. File > Import > Upload > `sheets/team_directory.csv` > Import location **Replace current sheet** > Import data.
4. Click **+** at the bottom left, rename the new sheet to `Incident History`, and import
   `sheets/incident_history.csv` the same way.
5. Row 1 now holds the column names. No table is needed.
6. Copy the URL from the address bar for `SHEET_URL`.

## 2. Google service account

A service account is a "robot" Google user that n8n signs in as. Use a personal Gmail if your work account
blocks key creation.

1. Go to console.cloud.google.com > project picker > **New Project** (`shopnow-n8n`) and select it.
2. Go to APIs & Services > Library and enable the **Google Sheets API** and the **Google Drive API**.
3. Go to APIs & Services > Credentials > Create credentials > **Service account**. Name it `n8n-reader`,
   skip the roles, then click Done.
4. Open the service account > **Keys** > Add key > Create new key > **JSON**. Save the file here as
   `service-account.json`.
5. Copy its email (`...@...iam.gserviceaccount.com`). In the spreadsheet: **Share** > paste the email >
   **Viewer** > untick "Notify people".

## 3. Settings

```bash
cp .env.example .env
```

| Variable | Value |
|---|---|
| `OPENAI_API_KEY` | your key (starts with `sk-`) |
| `OPENAI_MODEL` | `gpt-5-mini` or any model with tool calling |
| `SHEET_URL` | the spreadsheet URL |
| `GOOGLE_SERVICE_ACCOUNT_FILE` | `./service-account.json` |

`.env` and the key file are git-ignored. Keep real keys out of `.env.example`.

## 4. Start

```bash
conda activate nagp
./setup.sh
```

`setup.sh` does five things:
1. builds `workflow/incident_router.json` from `code/` and `prompts/`
2. starts n8n and the runner (`docker-compose.yml`)
3. creates the credentials "ShopNow OpenAI" and "ShopNow Google service account"
4. imports the workflow
5. publishes it, so the front-desk chat page is live, and restarts n8n

Open http://localhost:5678 and create the owner account on first start.

The front-desk chat is at http://localhost:5678/webhook/8d3f6c2a-5b1e-4f7a-9c0d-2e6b4a1f7c35/chat. The chat page has no login, so keep n8n on your own machine. To share
it with others, set **Authentication** to **Basic Auth** in the **Incident Chat** node first.

## Start / stop later

```bash
colima start            # Mac with Colima, only if Docker isn't running
docker-compose up -d    # start
docker-compose stop     # stop
```

| You changed | Do this |
|---|---|
| nothing | `docker-compose up -d` |
| `code/`, `prompts/`, `.env` or `service-account.json` | `./setup.sh` |
| want a fresh n8n | `docker-compose down -v` then `./setup.sh` (deletes account and run history) |

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| `unknown shorthand flag: 'd'` | No `docker compose` plugin. `setup.sh` falls back to `docker-compose` automatically; use that for start/stop |
| Load Team Directory: **Forbidden** + "Google Sheets API has not been used in project" | Enable the Sheets API and Drive API in the service account's project, wait 2-3 minutes |
| Load Team Directory: **Forbidden** (API enabled) | The sheet isn't shared with the service account's email |
| Agent: **401 Incorrect API key** | Check `OPENAI_API_KEY` in `.env` starts with `sk-`, then run `./setup.sh` again |
| Python Code node: "Python runner unavailable" | The `runners` container isn't running: `docker-compose up -d` |
| Workflow not listed in n8n | `docker-compose restart n8n` |
| Chat page shows 404 / "not registered" | The workflow isn't published: run `./setup.sh` again, or click **Publish** in the editor |

## Why a runner container

n8n 2.x runs Python Code nodes in a separate task runner (`n8nio/runners`). The n8n image has no Python.
The runner blocks all imports by default. `runners/n8n-task-runners.json` is the default config with only
Python's `re` module allowed, which the redaction and checks use. Both images are pinned to 2.49.8 because
the versions must match.

## Editing the workflow

Edit the Python in `code/` and the prompts in `prompts/`, then run `./setup.sh` again. Don't edit
`workflow/incident_router.json` directly, because `build_workflow.py` regenerates it. To test the Python
without n8n, run `pytest tests`.
