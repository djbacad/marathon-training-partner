# RunPilot

RunPilot is a local running coach/marathong training partner for one runner. Ask for a sub-four-hour marathon plan to see your recent pace, a 16-week race overview, the next seven days of workouts, mapped routes and the local forecast for each session. Open an inline citation to inspect the supporting passage or expand **Tools used** to inspect the actual calls.

## Run locally

Run the launcher from the project root on Windows with Python 3.12 and Node 22.12 or newer.

~~~powershell
.\start.ps1
~~~

Open [RunPilot on localhost](http://127.0.0.1:8000). The launcher uses the existing backend virtual environment, installs the local dependencies, builds the frontend and serves it from FastAPI. It reads `API_KEY_OPENAI` or `OPENAI_API_KEY` from `backend/.env`. Stop the server with Ctrl+C.

For frontend development, start the two processes in separate terminals. Vite proxies requests starting with `/api` to FastAPI.

~~~powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

~~~powershell
cd frontend
npm ci
npm run dev
~~~

## Try the demo

Use the **Running city** picker at the top right to select **Madrid**, **Valencia** or **Barcelona**. Each runner profile remembers its choice. The coach uses that city for routes, hourly weather, air quality and workout comparisons. You can also name a city in a route or forecast question for a one-time lookup. Changing the picker expires pending workout suggestions based on the previous location.

1. Select **Build a training plan** or type your own marathon question. RunPilot calculates pace from total time and distance, then retrieves relevant research and checks the forecast. Source chips open the precise evidence used for that answer.
2. Select **Try the recorded heat scenario**. The July 2024 archive includes a hot Tuesday evening and a cooler morning. The comparison shows your calendar dates, and Sources shows the original July timestamps. Choose **Apply change** or **Keep original**.
3. Open **Training plan** to inspect the schedule, mark a workout complete, edit available windows or export an iCalendar file. Reopening a chat restores its citations, tool history and proposal status.
4. Open **Activities → Import runs** to use your own history. Imports use the separate **My running log** profile. Switch back through the runner picker at the bottom of the sidebar.

The sample contains 40 original Stat2Data sessions across eight consecutive weeks. RunPilot anchors the dates to recent weekdays **once**, the first time the demo profile is created. The Activities view shows both dates. [Training data](https://vincentarelbundock.github.io/Rdatasets/doc/Stat2Data/Marathon.html)

The route catalog includes Madrid’s Retiro circuits, Valencia’s Turia Gardens and Cabanyal seafront, and Barcelona’s Ciutadella and Bogatell waterfront. Every route includes its mapped path, distance and source. Map tiles load from OpenStreetMap. [Madrid routes](backend/assets/routes.json) · [Valencia routes](backend/assets/routes-valencia.json) · [Barcelona routes](backend/assets/routes-barcelona.json)

To add another mainland Spanish city, register its name, coordinates, route file and recorded weather file in the city catalog. Put the two source-attributed JSON files alongside the existing assets. The picker and coaching tools read the same catalog. [City catalog](backend/app/cities.py)

For a CSV import, supply `date` in ISO format, `distance_km` and `duration_min`. Metric Strava CSV exports and timestamped GPX tracks are also supported. Exact repeated measurements are deduplicated. Uploading a file through the composer attaches it to the conversation. Importing through Activities adds it to the running log.

## Show the public MCP integrations

Open **MCP tools** in the sidebar. Choose a running city and click **Try all three** to compare paths near 5 km, check a 45-minute run against tomorrow’s sunset and find marathon tapering studies in one chat. You can also try each server individually or ask a question in the composer.

| Public server | How RunPilot uses it |
| --- | --- |
| [Sunrise-Sunset.org](https://sunrise-sunset.org/mcp) | Gets local sunrise and sunset for the selected city and date. For a request to reschedule within daylight, it retrieves the week in one call and checks that the entire proposed session fits. |
| [Elevation MCP](https://github.com/cyanheads/elevation-mcp-server) | Samples terrain along a mapped path and estimates ascent for the proposed number of laps. A request for flatter routes orders comparable estimates by ascent per kilometre. The hosted instance shares an Open Topo Data quota across callers. |
| [PubMed](https://academy.claude.com/tutorials/using-the-pubmed-connector-in-claude) | Searches for paper IDs, then retrieves publication details and abstracts. A PubMed source chip opens the passage used and links to the original record. |

These are read-only Streamable HTTP connections from the Python backend. The three public endpoints accept calls without an API key. Model and embedding usage still follows your existing provider settings. Opening the sidebar makes no calls to the external servers.

Expand **Tools used** in a reply for the server, method, status, elapsed time and result. **Call details** shows the endpoint and inputs, including the vertex count for a path. Solar requests send city-centre coordinates, dates and time zone. Elevation requests send the selected route geometry. PubMed receives a topic query and article IDs. The recorded heat replay continues to work independently. If a public service is unavailable, the answer shows which lookup failed and keeps the available results. Reopening the conversation restores the recorded evidence.

## Coaching and data

- Python computes recent weekly distance, duration, distance-weighted pace and longest run. The schedule uses recent volume, race date, available time and four training phases. Target distances are coaching estimates. The seven-day calendar rolls forward when the workspace is opened.
- RunPilot compares available time slots using temperature, precipitation, wind and European AQI. It preserves occupied workout days and checks that the full workout fits. Weather and air quality come from a local MCP server using Open-Meteo. The same server can be used over stdio with `python -m app.mcp_tools`. Live weather requires Internet access. The explicitly selected replay uses bundled historical reanalysis. [Open-Meteo weather](https://open-meteo.com/en/docs) · [Air quality](https://open-meteo.com/en/docs/air-quality-api) · [Public API terms](https://open-meteo.com/en/terms)
- The included routes are available in all three cities without a routing key. For custom routes, enable TomTom Search and Routing v1 on a server-side `TOMTOM_API_KEY`, then name an origin and destination. The MCP routing tool looks up landmarks near the requested city and fetches the pedestrian path. [TomTom Routing v1](https://docs.tomtom.com/routing-api/documentation/tomtom-maps/v1/calculate-route)
- The composer offers real model and effort selections, file and photo attachments, live web search, dictation, cancellation and `/summarize`. Dictation uses the backend OpenAI transcription service when configured and browser speech recognition where available. OpenAI web search uses linked results, with Europe PMC as the public literature-search fallback.
- SQLite stores profiles, activities, messages, evidence and accepted schedule changes under `backend/data`. Original uploads use the selected file store. Chroma indexes the attributed research passages on the first research query. If the vector service is unavailable, the tool log identifies local text retrieval. If the model is unavailable, the response identifies the data-only summary.

## Change providers

The chat model, embeddings, vector database, file store and application database are independent. The local defaults are OpenAI, Chroma, local files and SQLite. Use the provider guide for Azure AI Search, Azure Blob, Azure OpenAI, Amazon S3 Vectors, S3, Bedrock and PostgreSQL. [Provider setup](docs/providers.md) · [Environment example](backend/.env.example)

## Verification

~~~powershell
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m app.cli verify all
~~~

The regression suite uses isolated data and model doubles. Cloud SDK contract tests run when the optional cloud dependencies are installed. The verification command uses the selected real providers. To exercise two actual coaching turns with OpenAI and live weather against a disposable database, run `.\.venv\Scripts\python.exe tests\live_demo.py`.

To check the three hosted MCP servers end to end through chat, run `.\.venv\Scripts\python.exe tests\live_demo.py --mcp` from the backend folder. This uses the configured model, checks the Barcelona daylight calculation and both terrain profiles, and verifies that the saved conversation includes a PubMed abstract.

~~~powershell
cd frontend
npm run test:e2e
~~~

The browser suite builds the UI and starts its own fixture server on port 8769. It checks citation previews, tool history, calendar approval, cancellation, reloads, mobile navigation and importing personal runs. It uses installed Chrome on Windows. Set `RUNPILOT_BROWSER_CHANNEL=chromium` to use a Playwright Chromium installation.

The composer is adapted from React Bits. The interface prefers locally available OpenAI Sans and Söhne and bundles Inter. Attribution and licenses ship with the frontend and source data. [React Bits Prompt Bar](https://reactbits.dev/micro/prompt-bar)
