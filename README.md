# AI Travel Planning Assistant

Github repo link - [ankush-sharma03_nagarro/NAGP_Assignments at travel_assistant](https://github.com/ankush-sharma03_nagarro/NAGP_Assignments/tree/travel_assistant)


## Approach & Analysis
- Docker Compose project: central embedding server + Chroma vector DB + MCP server + Streamlit app, all containerized.
- Built and validated each piece in notebooks first, then ported logic into `src/app.py`.
- App auto-loads all PDFs from `src/data/` into the vector store on startup (no manual upload needed).
- **Embedding model change**: started with `sentence-transformers/all-MiniLM-L6-v2` — hit its 256-token limit on longer chunks. Tried `nomic-embed-text-v1` (8192 token context) to fix truncation. Settled on `BAAI/bge-base-en-v1.5` as the final model — good quality, works well with the reranker below.
- **Relevance score bug found & fixed**: off-topic queries (e.g. "3-day itinerary Tokyo" — not in the Singapore-only KB) were scoring as high as relevant ones.
  - Cause: Chroma collection created without `hnsw:space`, defaulting to **L2 distance**. LangChain's `similarity_search_with_relevance_scores()` assumes **cosine**. Mismatch → invalid scores.
  - Fix: set `collection_metadata={"hnsw:space": "cosine"}` in `get_vectorstore()`. Required `docker compose down -v` + rebuild since `hnsw:space` is fixed at collection creation.
  - Verified: off-topic queries now score clearly lower.
- **Cosine similarity still wasn't enough**: near-identical queries about different destinations ("itinerary to Singapore" vs "itinerary to Tokyo") embedded almost the same and returned the same chunks. A bi-encoder scores query and passage independently, so it mostly reads sentence shape, not the place name.
  - Fix: added a **cross-encoder reranker** (`BAAI/bge-reranker-base`, own `reranker-server` TEI container) that scores query + passage together, so it can tell destinations apart. Also added a `country` metadata field (auto-detected with `pycountry`) and filter it on search, to narrow candidates by destination before reranking.
  - Retrieval is now two-stage: `similarity_search(k=10, filter={country}) → cross-encoder rerank → keep scores ≥ threshold → top 3`.
  - Challenges: reranker scores use a different scale than cosine — the old `0.5` threshold returned nothing, re-tuned to `~0.05`. Added a Docker service + HTTP call per query, so `rerank_documents()` falls back to unranked order on failure instead of breaking the chat.
  - Renamed the Chroma collection from `singapore_travel` to `travel_assistant` since it's no longer Singapore-only in shape (even though the bundled PDFs still are).

## Project Overview
Helps users plan trips by combining:
1. Semantic search over a travel knowledge base (RAG)
2. Live data via MCP tools (weather, currency conversion)
3. Combined, weather-aware, budget-adjusted recommendations

**Example queries:**
- "Plan a 3-day Singapore itinerary and adjust activities based on the weather forecast"
- "I have a budget of INR 60,000. Convert it to SGD and suggest a three-day itinerary to Singapore"

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                   Streamlit Web App                         │
│              (src/app.py - User Interface)                  │
└────────────────┬────────────────────────────────────────────┘
                 │
        ┌────────┴────────────┐
        ▼                     ▼
   ┌─────────────┐      ┌──────────────┐
   │ LangChain   │      │ MCP Client   │
   │ Orchestrator│      │ & Tools      │
   └─────┬───────┘      └──────┬───────┘
         │                     │
    ┌────┴─────────────────────┴───────────┬──────────┐
    ▼                                      ▼          ▼
┌──────────────┐                    ┌────────────┐  ┌──────────────┐
│  Chroma DB   │                    │ MCP Server │  │ OpenWeather  │
│(Vector Store)│                    │(FastMCP)   │  │ & Frankfurter│
└──────────────┘                    └────────────┘  └──────────────┘
    ▲                                      │
    │                                      │
┌───┴──────────────┐          ┌────────────┴──────┐
│ Embeddings +      │          │ MCP Tools:        │
│ Reranker (Text-   │          │ • Weather         │
│ embed / bge-rerank)│          │ • Currency Conv.  │
└──────────────────┘          └───────────────────┘
```

### Technology Stack
| Component | Technology |
|---|---|
| Web UI | Streamlit |
| Orchestration | LangChain |
| Vector DB | Chroma (cosine distance, collection: `travel_assistant`) |
| Embeddings | `BAAI/bge-base-en-v1.5` via text-embeddings-inference (previously tried `all-MiniLM-L6-v2`, then `nomic-embed-text-v1`) |
| Reranker | `BAAI/bge-reranker-base` cross-encoder, its own text-embeddings-inference container (`reranker-server`) |
| LLM | OpenAI GPT-4o |
| MCP Tools | FastMCP + OpenWeatherMap + Frankfurter |
| Containerization | Docker & Docker Compose |

---

## Development Workflow

**Phase 1 — Notebooks (exploration):**
- `01_pdf_extraction_exp.ipynb`: PDF text extraction & cleaning
- `02_vector_store_tst.ipynb`: Chroma setup & retrieval testing
- `03_check_mcps.ipynb`: weather/currency MCP tool testing

**Phase 2 — Backend (Docker):**
- `entrypoint.sh` (streamlit-app service only): runs `ingest_data.py` to ingest all PDFs, then `exec streamlit run ...`. Exits early if ingestion fails. `mcp-server` shares the same image but keeps its own `fastmcp run` command.
- `mcp_server.py` exposes `fetch_weather(location, days)` and `fetch_currency_conversion(amount, from_curr, to_curr)`.
- Services: `chroma-db`, `embedding-server`, `mcp-server`, `streamlit-app` — all with health checks for correct startup order.

**Phase 3 — Frontend (Streamlit):**
- Multi-turn chat with history
- RAG pipeline with source display
- Auto tool selection (weather / currency / KB search)
- Sidebar: upload/delete documents, chunk-count table, test-retrieval box, reset index, new chat

---

## Knowledge Base
Singapore travel content from public sources:
1. Wikivoyage Singapore Travel Guide
2. Visit Singapore — Essential Travel Information
3. Visit Singapore — Sample Itineraries
4. Visit Singapore — Things to Do

## RAG Workflow
`PDF → extract (PyMuPDF) → clean → chunk (700/150 overlap) → detect country per page (pycountry) → tag doc_type (itinerary vs general) → embed (bge-base-en-v1.5) → store in Chroma`

`Query → detect country in query (default: Singapore) → cosine search (k=10, filtered by country) → cross-encoder rerank (bge-reranker-base) → keep top 3 above score threshold → prompt LLM with context → cited answer`

### Why add a cross-encoder reranker?
A bi-encoder embeds the query and each passage *separately*, then compares vectors with cosine similarity. Fast, but it never looks at query + passage together — so near-identical queries about different destinations ("itinerary to Singapore" vs "itinerary to Tokyo") can embed to almost the same vector and return the same chunks. A cross-encoder scores query + passage *together* in one pass, so it picks up the actual destination mismatch. It's slower, so it only runs on a small candidate pool (`k=10`) after the country filter narrows things down — not the whole collection.

Trade-offs hit while adding it:
- **Threshold isn't portable across scoring methods.** Reranker scores use a different scale than cosine similarity — the old `0.5` threshold returned zero results. Re-tuned to `~0.05` against real Singapore/Japan test queries.
- **Extra moving part = extra failure mode.** Reranker is its own Docker service, called over HTTP. If that call fails, `rerank_documents()` falls back to the unranked candidate order instead of breaking the chat.
- **Filtering and reranking are complementary.** The `country` filter (via `pycountry`, defaulting to Singapore) narrows candidates by destination first; the reranker then ranks what's left. Without the filter, every query would rerank the whole collection — doesn't scale as more destinations get added.

## MCP Integration
- Weather tool triggers on: weather/forecast/rain/indoor keywords
- Currency tool triggers on: budget/convert/cost/price/currency codes
- Fallback: state tool unavailability honestly, never fabricate live data

---

## Prompt Engineering Strategy
System prompt (`src/app.py`) is split into sections: **Role, Available Tools, Workflow, Grounding & Citation Rules, Conversation Memory, Output Format, Scope.**

| Requirement | Prompt section handling it |
|---|---|
| Use KB for destination facts | Workflow forces `search_destination_guide` calls; never answer from memory |
| Use MCP for current info | Workflow forces `fetch_weather`/`fetch_currency_conversion` before relevant answers |
| No unsupported facts | Grounding rules forbid inventing facts; must trace to tool output |
| State when info unavailable | Fixed fallback message + naming unsupported sub-topics |
| Structured output | Output Format defines day-by-day itinerary template |
| Source references | Inline `(Source: <file>)` / `(Live: <tool>)` + trailing Sources list |
| Fact vs. AI suggestion | Facts tagged with Source/Live; own synthesis tagged `(AI Suggestion)` |
| Preserve preferences | Conversation Memory tracks budget/pace/interests across turns |

App-layer backup: `StreamlitCallbackHandler` extracts `[Source: <file>]` tags from tool output and renders a "Sources" panel regardless of what the LLM outputs inline.

---

## Setup & Installation

**Prerequisites:** Docker & Docker Compose, OpenAI API key, OpenWeatherMap API key

```bash
cd /home/ankushsharma03/AI4T/ai_travel_assistant
```

Create `.env`:
```env
OPENAI_API_KEY=your-openai-key
OPENWEATHER_API_KEY=your-openweathermap-key
```

Start:
```bash
docker compose up -d --build
```

- embedding-server ready → http://localhost:8081/health
- reranker-server ready → http://localhost:8082/health
- mcp-server ready → http://localhost:8080/health
- chroma-db ready → localhost:8000
- streamlit-app → http://localhost:8501

**Knowledge base ingestion is automatic** on `streamlit-app` startup (`entrypoint.sh`). Watch progress:
```bash
docker compose logs -f streamlit-app
```
Add/replace individual docs later via the sidebar uploader.

---

## Usage Examples

1. **"What are the must-visit attractions in Singapore?"** → KB lookup, cites Wikivoyage
2. **"Plan a 3-day outdoor itinerary and adjust for weather"** → KB + weather tool combined, indoor/outdoor swaps
3. **"Convert 15,000 INR to SGD and suggest a budget itinerary"** → currency tool + KB, cost-aware plan

---

## File Structure
```
ai_travel_assistant/
├── notebooks/                         # exploration notebooks
├── src/
│   ├── app.py                         # Streamlit app
│   ├── mcp_server.py                  # MCP tools
│   ├── ingest_data.py                 # bulk PDF ingestion (auto-run by entrypoint.sh)
│   └── data/                          # knowledge base PDFs
├── entrypoint.sh                      # ingest then start streamlit (streamlit-app only)
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── .env                                # create manually
└── README.md
```

## Key Design Decisions
- Docker Compose: isolated services, clear dependencies
- Chroma + TEI embeddings: lightweight, sufficient for semantic search
- LangChain: RAG + tool orchestration
- FastMCP: simple MCP tool server
- Streamlit: fast iteration for demo/prototype

## Acceptance Criteria Met
- Knowledge base from 3+ travel sources
- Embedding-based semantic retrieval
- Grounded answers with source references
- Weather + currency MCP tools integrated
- Combined RAG + MCP responses
- Multi-turn conversation with context
- Tool selection logic
- Handles missing knowledge/failures gracefully
- Usable Streamlit interface

## Next Steps
- More destinations (Bangkok, Tokyo, London)
- More MCP tools (flights, hotels, events)
- Persist chat history across sessions
- Usage analytics
- Map/image UI enhancements
- Per-destination prompt tuning




## Example Q&A Runs

### Q1: "Plan a three-day trip to Singapore and adjust the activities based on the weather forecast"
```
Available Tools: fetch_weather + fetch_currency_conversion + RAG Search

Calling Tool: search_destination_guide

Input: {'query': 'three-day itinerary Singapore'}

Tool Result: content="[Source: Singapore – Travel guide at Wikivoyage.pdf]\nBook early for popular departure times like Friday evenings (heading from Singapore to Malaysia) and Sunday evenings (heading from Malaysia to Singapore), Chinese New Year, Hari Raya Aidilfitri, etc., and factor in some extra time for th...

Calling Tool: search_destination_guide

Input: {'query': 'Singapore attractions and activities'}

Tool Result: content="[Source: Singapore – Travel guide at Wikivoyage.pdf]\nCity parks full of locals jogging or doing tai chi can be found everywhere.\n\nSee Botanical tourism in Singapore for details on where to see trees and plants.\n\nSkyscrapers and shopping: The heaviest shopping mall concentration is in O...

Calling Tool: fetch_weather

Input: {'location': 'Singapore', 'days': 3}

Tool Result: content=[{'type': 'text', 'text': '2026-09-17 12:00:00: 31.68°C, broken clouds\n2026-09-17 15:00:00: 30.11°C, overcast clouds\n2026-09-17 18:00:00: 28.28°C, broken clouds', 'id': 'lc_9e625ad7-4a4b-4588-8657-65515a608648'}] name='fetch_weather' tool_call_id='call_OBi6sJV7fQDnE2RhztYkdxzG' artifact={'...
```
```
Here's a suggested three-day itinerary for Singapore, adjusted for the current weather forecast:

Day 1: Cultural Exploration
Weather: High of 31.68°C with broken clouds (Live: fetch_weather)
Activities:
Morning: Visit the iconic Marina Bay Sands and enjoy the panoramic views of the city from the SkyPark Observation Deck (Source: Singapore – Travel guide at Wikivoyage.pdf).
Afternoon: Explore the diverse religious sites such as the Buddha Tooth Relic Temple in Chinatown and the Sri Mariamman Temple, Singapore's oldest Hindu temple (Source: Singapore – Travel guide at Wikivoyage.pdf).
Evening: Stroll through the vibrant streets of Little India and enjoy a traditional Indian dinner.
Day 2: Nature and Shopping
Weather: High of 30.11°C with overcast clouds (Live: fetch_weather)
Activities:
Morning: Start your day at the Singapore Botanic Gardens, a UNESCO World Heritage site, perfect for a leisurely walk amidst lush greenery (Source: Singapore – Travel guide at Wikivoyage.pdf).
Afternoon: Head to Orchard Road for some shopping at the numerous malls and boutiques (Source: Singapore – Travel guide at Wikivoyage.pdf).
Evening: Visit Gardens by the Bay to see the Supertree Grove and enjoy the Garden Rhapsody light show.
Day 3: Adventure and Relaxation
Weather: High of 28.28°C with broken clouds (Live: fetch_weather)
Activities:
Morning: Spend the day at Sentosa Island, where you can visit attractions like Universal Studios Singapore or relax on the beaches (AI Suggestion).
Afternoon: Explore the S.E.A. Aquarium or take a cable car ride for stunning views of the island.
Evening: Return to the city and enjoy a farewell dinner at a local hawker center, sampling Singapore's famous street food.
Sources:

Singapore – Travel guide at Wikivoyage.pdf
Live: fetch_weather
Sources

Singapore – Travel guide at Wikivoyage.pdf
Singapore Travel Guide & Tips _ Travel Essentials.pdf

```

### Q2: "I have a budget of INR 60,000. Convert it to SGD and suggest a three-day itinerary to Singapore"
```
Available Tools: fetch_weather + fetch_currency_conversion + RAG Search

Calling Tool: fetch_currency_conversion

Input: {'amount': 60000, 'from_curr': 'INR', 'to_curr': 'SGD'}

Calling Tool: search_destination_guide

Input: {'query': 'three-day itinerary Singapore'}

Tool Result: content=[{'type': 'text', 'text': '60000.0 INR = 796.11 SGD', 'id': 'lc_7de9a691-440c-401d-8781-b0fb391bb8ee'}] name='fetch_currency_conversion' tool_call_id='call_CDiOGe6MAatVzMrG1OjHR2TA' artifact={'structured_content': {'result': '60000.0 INR = 796.11 SGD'}}

Tool Result: content="[Source: Singapore – Travel guide at Wikivoyage.pdf]\nBook early for popular departure times like Friday evenings (heading from Singapore to Malaysia) and Sunday evenings (heading from Malaysia to Singapore), Chinese New Year, Hari Raya Aidilfitri, etc., and factor in some extra time for th...
```
```
Your budget of INR 60,000 converts to approximately SGD 796.11 (Live: fetch_currency_conversion). Here's a suggested three-day itinerary for your trip to Singapore:

Day 1: Explore the City Center

Weather: Check the local forecast for specific conditions.
Activities:
Visit Marina Bay Sands and enjoy the panoramic views from the SkyPark Observation Deck (AI Suggestion).
Explore Gardens by the Bay, including the Cloud Forest and Flower Dome (AI Suggestion).
In the evening, take a leisurely walk along the Marina Bay Waterfront Promenade (AI Suggestion).
Day 2: Cultural and Historical Insights

Weather: Check the local forecast for specific conditions.
Activities:
Start your day at the National Museum of Singapore to learn about the country's history (AI Suggestion).
Head to Chinatown for lunch and explore the vibrant streets and temples (AI Suggestion).
Visit the Buddha Tooth Relic Temple and Museum (AI Suggestion).
Day 3: Adventure and Relaxation

Weather: Check the local forecast for specific conditions.
Activities:
Spend the morning at Sentosa Island, enjoying attractions like Universal Studios Singapore or S.E.A. Aquarium (AI Suggestion).
Relax at Siloso Beach or try some water sports (AI Suggestion).
End your trip with a visit to Clarke Quay for dinner and nightlife (AI Suggestion).
I don't have specific information on attractions or itineraries from the knowledge base, so these suggestions are based on common tourist activities in Singapore. Be sure to check the weather closer to your travel dates for any adjustments needed.

Sources

Singapore – Travel guide at Wikivoyage.pdf
```

### Q3: "Create a three-day Singapore cultural itinerary for next week, budget INR 60,000, adjusted for weather, show budget in destination currency"
```
Available Tools: fetch_weather + fetch_currency_conversion + RAG Search

Calling Tool: fetch_weather

Input: {'location': 'Singapore', 'days': 3}

Calling Tool: search_destination_guide

Input: {'query': 'Singapore cultural itinerary'}

Calling Tool: fetch_currency_conversion

Input: {'amount': 60000, 'from_curr': 'INR', 'to_curr': 'SGD'}

Tool Result: content=[{'type': 'text', 'text': '2026-09-17 12:00:00: 31.68°C, broken clouds\n2026-09-17 15:00:00: 30.11°C, overcast clouds\n2026-09-17 18:00:00: 28.28°C, broken clouds', 'id': 'lc_052beecf-f005-429d-9312-c78991ab1bea'}] name='fetch_weather' tool_call_id='call_8c4eybsYc5d5EwqHhXfuQBls' artifact={'...

Tool Result: content=[{'type': 'text', 'text': '60000.0 INR = 796.11 SGD', 'id': 'lc_ce7586d7-7c98-406b-baed-5f7f87c85716'}] name='fetch_currency_conversion' tool_call_id='call_rQ18Y1IKQdypDteeQay7bB1t' artifact={'structured_content': {'result': '60000.0 INR = 796.11 SGD'}}

Tool Result: content='[Source: Singapore – Travel guide at Wikivoyage.pdf]\nRiver (including the Gardens by the Bay) and Bishan-Ang Mo Kio Park, catching fish and squeakily trooping across pathways.\n\nJust don't get too close: they have viciously sharp teeth and are protective of their young.\n\nOtterWatch (ht...
```
```
Here's a three-day cultural itinerary for Singapore next week, adjusted for weather and budget:

Day 1: Colonial Core and Museums

Weather: Expect temperatures around 31.68°C with broken clouds in the afternoon (Live: fetch_weather).
Activities:
Explore the Bras Basah area, which is Singapore's colonial core. Visit historical buildings and museums to get a sense of the city's rich history (Source: Singapore – Travel guide at Wikivoyage.pdf).
Consider visiting the National Museum of Singapore and the Singapore Art Museum for a deep dive into local culture and art (AI Suggestion).
Day 2: Gardens and Nature

Weather: The day will be overcast with temperatures around 30.11°C (Live: fetch_weather).
Activities:
Spend the morning at Gardens by the Bay, enjoying the Cloud Forest and Flower Dome. These indoor attractions are perfect for an overcast day (AI Suggestion).
In the afternoon, visit Bishan-Ang Mo Kio Park. You might spot otters, which are a unique part of Singapore's wildlife (Source: Singapore – Travel guide at Wikivoyage.pdf).
Day 3: Chinatown and Boutique Hotels

Weather: The evening will have broken clouds with temperatures around 28.28°C (Live: fetch_weather).
Activities:
Explore Chinatown, where you can see beautifully renovated shophouses and enjoy local cuisine. This area also offers boutique hotels that provide good value (Source: Singapore – Travel guide at Wikivoyage.pdf).
Consider staying in one of these boutique hotels to experience the local charm and hospitality (AI Suggestion).
Budget: Your budget of INR 60,000 converts to approximately SGD 796.11 (Live: fetch_currency_conversion). This should cover mid-range accommodations and entry fees to attractions, with some room for dining and transportation.

Sources:

Singapore – Travel guide at Wikivoyage.pdf
Live weather and currency conversion data
```