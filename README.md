# RunPilot

Demo of an AI marathon training agent that builds plans from your running history, cites research with RAG, and uses MCP tools to compare routes and suggest workout changes based on live forecasts.

![RunPilot compares two routes around Madrid’s Retiro Park and maps the 8.2 km option.](screenshots/04-madrid-retiro-routes-and-lap-counts.png)

<details>
<summary>More screenshots · Valencia terrain, research citations, and live web search</summary>

**Comparing terrain in Valencia**

![RunPilot compares estimated climbing per kilometre on the Turia Gardens and Cabanyal seafront routes.](screenshots/01-valencia-terrain-comparison.png)

**Citing the running research library**

![A research answer cites passages about weekly mileage, long runs, and marathon finish times.](screenshots/02-built-in-running-research-library.png)

**Checking Barcelona Marathon race information**

![A live web search checks the race date and the edition printed on the organizer’s course map.](screenshots/03-live-web-search-barcelona-marathon.png)

</details>

## Try the demo

- Start with the sample log and ask how your pace or weekly mileage has changed.
- Pick Madrid, Valencia, or Barcelona to find a route. Ask for a better training window when the forecast changes, then review the suggestion before applying it.
- Choose **MCP tools → Try all three** to compare route elevation, check sunset, and find studies on marathon tapering. Expand **Tools used** to see the calls behind the answer.

## Run locally

Use Python 3.12 and Node.js 22.12 or newer on Windows. For a fresh setup, copy `backend/.env.example` to `backend/.env`. The default demo needs just your OpenAI API key, set as `API_KEY_OPENAI` or `OPENAI_API_KEY`. [Example environment file](backend/.env.example)

Run the launcher from the project root in PowerShell.

```powershell
.\start.ps1
```

Open [RunPilot in your browser](http://127.0.0.1:8000) and try this prompt.

> I want to run a sub-four-hour marathon. Can you plan my training week and find a route for my long run?

<details>
<summary>What can I change in <code>backend/.env</code>?</summary>

| Setting | What you can change |
| --- | --- |
| Chat models | `OPENAI_MODEL_FAST` and `OPENAI_MODEL` choose the two models in the prompt bar. `OPENAI_WEB_MODEL` chooses the model for live web search. |
| AI providers | `LLM_PROVIDER` and `EMBEDDING_PROVIDER` each accept `openai`, `azure_openai`, or `bedrock`. |
| Research library | `VECTOR_DB_PROVIDER` selects `chroma` (default), `azure_ai_search`, or `s3_vectors`. `OPENAI_EMBEDDING_MODEL` sets the OpenAI model used to index the research. |
| Storage | `STORAGE_PROVIDER` selects `local`, `azure_blob`, or `s3` for uploads. Chats and training history use SQLite by default. Set `DATABASE_URL` to use PostgreSQL. |
| Custom routes | Set `TOMTOM_API_KEY` to plan routes between named landmarks. The built-in routes work with the default settings. |

Restart RunPilot after changing settings. The provider guide lists the credentials and setup steps for each cloud option. [Azure and AWS setup](docs/providers.md)

</details>

## Import your Strava runs

A free Strava account is enough to download your own activities. RunPilot reads the file you import. [Strava’s data access FAQ](https://support.strava.com/en-us/articles/15401526-strava-api-and-mcp-faq)

1. On the Strava website, open **Settings → My Account**. Under **Download your account**, select **Get Started**, then **Request download**.
2. Follow the link Strava emails you, unzip the archive, and find `activities.csv`. RunPilot reads the English CSV with distances in kilometres.
3. In RunPilot, choose **Activities → Import runs** and select the CSV. Your runs appear in **My running log**. You can import a newer export later and RunPilot will skip duplicate runs.

For a single GPS run, open that activity on the Strava website and choose **… → Export GPX**. Import the downloaded GPX file the same way. [Strava’s export guide](https://support.strava.com/en-us/articles/15401919-how-do-i-export-my-strava-data)

[Sample data credits](backend/assets/runs.source.json) · [React Bits prompt bar license](frontend/public/licenses/ReactBits-PromptBar.txt)
