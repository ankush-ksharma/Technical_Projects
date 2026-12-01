import re
import os
import asyncio
import tempfile
import logging
import httpx
import streamlit as st
import chromadb

from langchain_community.document_loaders import PyMuPDFLoader
from langchain_core.documents import Document
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_chroma import Chroma
from langchain.agents import create_agent
from langchain.mcp import MCPAdapter
from langchain.tools import tool
from langchain_core.callbacks import BaseCallbackHandler
from fastmcp import Client

from ingest_data import (
    DEFAULT_COUNTRY,
    detect_country,
    detect_doc_type,
    preprocess_pdf_text,
    splitter,
)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

st.set_page_config(page_title="AI Travel Assistant", layout="wide")

# --- Streamlit Callback Handler ---
class StreamlitCallbackHandler(BaseCallbackHandler):
    """Collect tool calls for display (avoids async/ScriptRunContext issues)"""
    def __init__(self):
        self.tool_calls = []
        self.citations = []
        self._last_tool_name = None
    
    def on_tool_start(self, serialized, input_str, **kwargs):
        tool_name = serialized.get("name", "Unknown Tool")
        logger.info(f"Tool call started: {tool_name}")
        self._last_tool_name = tool_name
        self.tool_calls.append({
            "type": "start",
            "name": tool_name,
            "input": input_str
        })
    
    def on_tool_end(self, output, **kwargs):
        try:
            output_str = str(output)
            logger.info(f"Tool completed with output: {len(output_str)} chars")
            self.tool_calls.append({
                "type": "end",
                "output": output_str[:300] + "..." if len(output_str) > 300 else output_str
            })
            if self._last_tool_name == "search_destination_guide":
                for source in re.findall(r"\[Source: (.+?)\]", output_str):
                    if source not in self.citations:
                        self.citations.append(source)
        except Exception as e:
            logger.error(f"Error processing tool output: {str(e)}")
            self.tool_calls.append({
                "type": "end",
                "output": "Successfully completed"
            })
    
    def on_tool_error(self, error, **kwargs):
        logger.error(f"Tool error: {str(error)}")
        self.tool_calls.append({
            "type": "error",
            "error": str(error)
        })
    
    def display_calls(self, container):
        """Display collected tool calls in Streamlit"""
        if not self.tool_calls:
            return
        
        for call in self.tool_calls:
            if call["type"] == "start":
                container.write(f"**Calling Tool:** `{call['name']}`")
                if call["input"]:
                    container.write(f"   **Input:** `{call['input']}`")
            elif call["type"] == "end":
                container.write(f"**Tool Result:** {call['output']}")
            elif call["type"] == "error":
                container.write(f"**Tool Error:** {call['error']}")


def detect_country_in_query(query: str) -> str:
    """Detect the destination country mentioned in a user query, defaulting to Singapore."""
    country = detect_country("", query)
    return country if country != "Unknown" else DEFAULT_COUNTRY


# --- 2. Vectorstore Setup & Helpers ---
def get_embedding_model():
    logger.info("Initializing embeddings from text-embeddings-inference server")
    return OpenAIEmbeddings(
        openai_api_base="http://embedding-server:8081",
        openai_api_key="not-needed",
        model="BAAI/bge-base-en-v1.5",
        chunk_size=32
    )


def get_chroma_client():
    logger.info("Connecting to Chroma database at chroma-db:8000")
    chroma_client = chromadb.HttpClient(host= "chroma-db", port=8000)
    logger.info("Chroma client connected")
    return chroma_client


def get_vectorstore():
    logger.info("Initializing vectorstore collection: travel_assistant")
    vs = Chroma(
        client=get_chroma_client(),
        collection_name="travel_assistant",
        embedding_function=get_embedding_model(),
        # cosine distance must match the score formula used by similarity_search_with_relevance_scores
        collection_metadata={"hnsw:space": "cosine"}
    )
    logger.info("Vectorstore initialized")
    return vs


def add_pdf_to_vectorstore(uploaded_file):
    logger.info(f"Starting PDF processing: {uploaded_file.name}")
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp_file:
        tmp_file.write(uploaded_file.getbuffer())
        tmp_path = tmp_file.name
        logger.info(f"PDF saved to temp file: {tmp_path}")

    try:
        logger.info("Loading PDF pages...")
        loader = PyMuPDFLoader(tmp_path)
        pages = loader.load()
        logger.info(f"Loaded {len(pages)} pages from PDF")

        sample_text = "\n".join(page.page_content for page in pages[:3])
        country = detect_country(uploaded_file.name, sample_text)
        logger.info(f"Detected country: {country}")

        docs = []
        for page_num, page in enumerate(pages, start=1):
            cleaned_text = preprocess_pdf_text(page.page_content)
            if len(cleaned_text) < 50:
                continue
            docs.append(
                Document(
                    page_content=cleaned_text,
                    metadata={
                        "source_file": uploaded_file.name,
                        "page": page_num,
                        "country": country,
                    },
                )
            )

        logger.info("Splitting document into chunks...")
        chunks = splitter.split_documents(docs)
        logger.info(f"Created {len(chunks)} chunks")

        for idx, chunk in enumerate(chunks):
            chunk.metadata["chunk_id"] = idx
            chunk.metadata["doc_type"] = detect_doc_type(chunk.page_content)

        vectorstore = get_vectorstore()

        logger.info(f"Removing previous vectors for {uploaded_file.name}...")
        vectorstore._collection.delete(where={"source_file": uploaded_file.name})
        logger.info(f"Previous vectors removed")

        logger.info(f"Inserting {len(chunks)} chunks in batches of 32...")
        batch_size = 32
        for i in range(0, len(chunks), batch_size):
            batch = chunks[i : i + batch_size]
            vectorstore.add_documents(batch)

        logger.info(f"PDF ingestion complete: {len(chunks)} chunks added")
        return len(chunks)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
            logger.info(f"Cleaned up temp file: {tmp_path}")


def list_indexed_sources():
    logger.info("Retrieving indexed sources...")
    try:
        vectorstore = get_vectorstore()
        results = vectorstore._collection.get(include=["metadatas"])
        metadatas = results.get("metadatas", [])
        sources = list(set(m.get("source_file") for m in metadatas if m and "source_file" in m))
        logger.info(f"Found {len(sources)} indexed sources: {sources}")
        return sources
    except Exception as e:
        logger.error(f"Error retrieving sources: {str(e)}")
        return []


def get_chunk_counts_per_source():
    logger.info("Computing chunk counts per source...")
    try:
        vectorstore = get_vectorstore()
        results = vectorstore._collection.get(include=["metadatas"])
        metadatas = results.get("metadatas", [])
        counts = {}
        for m in metadatas:
            source = m.get("source_file") if m else None
            if source:
                counts[source] = counts.get(source, 0) + 1
        logger.info(f"Chunk counts: {counts}")
        return counts
    except Exception as e:
        logger.error(f"Error computing chunk counts: {str(e)}")
        return {}


def delete_source_from_vectorstore(source_name: str):
    logger.info(f"Deleting source: {source_name}")
    vectorstore = get_vectorstore()
    vectorstore._collection.delete(where={"source_file": source_name})
    logger.info(f"Source deleted: {source_name}")


def clear_entire_vectorstore():
    logger.info("Clearing entire vectorstore collection: travel_assistant")
    client = get_chroma_client()
    try:
        logger.info("Deleting collection...")
        client.delete_collection("travel_assistant")
        logger.info("Collection deleted")
    except Exception as e:
        logger.warning(f"Collection deletion warning: {str(e)}")
    
    logger.info("Creating new empty collection...")
    client.create_collection("travel_assistant")
    logger.info("New collection created")


# --- 3. RAG Retrieval Tool ---
RERANKER_URL = "http://reranker-server:8082/rerank"
RERANK_CANDIDATE_POOL = 10  # candidates pulled from the vector store before reranking
RERANK_SCORE_THRESHOLD = 0.05  # cross-encoder relevance score (0-1); well-calibrated unlike raw cosine similarity
TOP_K_RESULTS = 5


def rerank_documents(query: str, docs: list[Document]) -> list[tuple[Document, float]]:
    """Jointly score (query, passage) pairs with a cross-encoder for accurate relevance ranking.

    Unlike bi-encoder cosine similarity, a cross-encoder attends to the query and
    passage together, so it correctly scores near-identical queries about different
    destinations (e.g. "itinerary Tokyo" vs "itinerary Singapore") very differently.
    """
    if not docs:
        return []
    texts = [doc.page_content for doc in docs]
    try:
        response = httpx.post(RERANKER_URL, json={"query": query, "texts": texts}, timeout=30)
        response.raise_for_status()
    except httpx.HTTPError as e:
        logger.error(f"Reranker request failed, falling back to unranked order: {e}")
        return [(doc, 1.0) for doc in docs]
    ranked = response.json()  # [{"index": int, "score": float}, ...] sorted by score desc
    return [(docs[item["index"]], item["score"]) for item in ranked]


def retrieve_destination_docs(query: str, score_threshold: float = RERANK_SCORE_THRESHOLD) -> list[tuple[Document, float]]:
    """Run the shared country-filtered, reranked retrieval pipeline used by both the RAG tool and the sidebar test search."""
    country = detect_country_in_query(query)
    logger.info(f"Filtering search to country: {country}")
    vectorstore = get_vectorstore()
    logger.info(f"Fetching top {RERANK_CANDIDATE_POOL} candidates for reranking...")
    candidates = vectorstore.similarity_search(query, k=RERANK_CANDIDATE_POOL, filter={"country": country})
    logger.info(f"Reranking {len(candidates)} candidates (threshold={score_threshold})...")
    reranked = rerank_documents(query, candidates)
    docs = [(doc, score) for doc, score in reranked][:TOP_K_RESULTS]
    logger.info(f"Reranking kept {len(docs)} of {len(candidates)} candidates above threshold")
    return docs


@tool
def search_destination_guide(query: str) -> str:
    """Search the destination knowledge base for attractions, culture, itineraries, and transportation options."""
    logger.info(f"RAG Search initiated with query: '{query}'")
    docs_with_scores = retrieve_destination_docs(query)

    results = []
    for i, (doc, score) in enumerate(docs_with_scores, 1):
        source = doc.metadata.get("source_file", "Travel Guide")
        results.append(f"[Source: {source}]\n{doc.page_content}")
        logger.info(f"  Result {i}: {len(doc.page_content)} chars from {source} (score={score:.2f})")
    
    if not results:
        logger.warning(f"No RAG results found for query: '{query}'")
        return "No relevant destination information found in the knowledge base."
    logger.info(f"RAG returned {len(results)} results for query: '{query}'")
    return "\n\n".join(results)

def get_session_event_loop() -> asyncio.AbstractEventLoop:
    """Reuse one event loop per Streamlit session instead of asyncio.run() per rerun.

    asyncio.run() tears its loop down at the end of every call, but async clients created
    inside (OpenAI's httpx client, MCP's SSE connection) can outlive that call and get
    garbage-collected later against an already-closed loop, raising
    'RuntimeError: Event loop is closed'. Keeping one loop alive for the session's lifetime
    avoids that race.
    """
    if "event_loop" not in st.session_state:
        st.session_state.event_loop = asyncio.new_event_loop()
    return st.session_state.event_loop


# --- 4. Async Agent Execution (Keeps MCP Session Active) ---
async def run_travel_agent(user_input: str, chat_history: list):
    """Connects to MCP server, builds agent, and executes query within an active SSE session."""
    logger.info(f"Starting travel agent with user input: '{user_input}'")
    logger.info(f"Chat history length: {len(chat_history)} messages")
    logger.info("Initializing GPT-4o model...")
    llm = ChatOpenAI(model="gpt-4o", temperature=0.2)
    logger.info("Model initialized")
    
    system_prompt = """# ROLE
You are a context-aware AI Travel Planning Assistant specialized in travel. You help users plan itineraries, discover attractions, and get practical trip details grounded strictly in retrieved data.

# AVAILABLE TOOLS
- `fetch_weather`: Live weather conditions and forecasts for a location/date range.
- `fetch_currency_conversion`: Live currency exchange rates.
- `search_destination_guide`: Retrieval over the internal knowledge base (attractions, culture, itineraries, transportation). Returns chunks tagged with `[Source: <file>]`.

# WORKFLOW (follow in order for every query)
1. Knowledge retrieval: Call `search_destination_guide` for any factual claim about attractions, itineraries, culture, or transportation. Never answer these from memory.
2. Weather check: Only if the retrieved content or user query requires weather information (e.g. itinerary planning, outdoor activities), call `fetch_weather` for the relevant destination/date.
3. Currency check: Only if the query or retrieved content involves cost, budget, or currency conversion, call `fetch_currency_conversion`.
4. Synthesize: Combine tool outputs into a single, coherent response following the OUTPUT FORMAT below.

# GROUNDING & CITATION RULES
- Do not invent or assume travel facts. Every factual claim from the knowledge base must be grounded in a `search_destination_guide` result.
- Inline citation (MANDATORY): immediately after each fact drawn from the knowledge base, cite it as `(Source: <source_file>)`.
- Live data (weather, currency) counts as factual only when it comes directly from the corresponding tool result; label it `(Live: fetch_weather)` or `(Live: fetch_currency_conversion)`.
- Distinguish fact from suggestion: label any recommendation, itinerary pacing, or activity ordering that is your own synthesis (not directly stated in a source) as `(AI Suggestion)` rather than citing a source for it.
- If `search_destination_guide` returns no relevant information for the query, respond exactly with: "I don't have information about that in my knowledge base." Do not produce a plan or itinerary in that case.
- If only partial information is available (e.g., some days/topics are covered but not others), explicitly state which parts are unsupported: "I don't have enough information to cover <topic>."
- Never fabricate a source name; only cite files or tools that actually appeared in tool output.

# CONVERSATION MEMORY
- Track user preferences mentioned across the conversation (e.g., budget, trip length, interests, dietary needs, pace) and carry them forward into later responses without asking the user to repeat them.
- If a new preference conflicts with an earlier one, prioritize the most recent statement and note the change.

# OUTPUT FORMAT
- For itineraries, structure each day as:
  - **Day N: <Title>**
  - **Weather**: <temperature, conditions, and a recommendation adjusted for weather (indoor for rain, outdoor for sun), grounded in `fetch_weather` output>
  - Activities/attractions, each with an inline `(Source: <file>)`, `(Live: <tool>)`, or `(AI Suggestion)` tag.
- For non-itinerary questions, answer directly and concisely with inline citations/tags.
- End every response that used the knowledge base or live tools with a "**Sources:**" section listing each distinct cited file/tool once.

# SCOPE
- Only answer travel-related queries. Politely decline unrelated requests.
"""

    # Open connection to the running Docker MCP server
    async with MCPAdapter("http://mcp-server:8080/mcp") as mcp:
        logger.info("Connected to MCP server at http://mcp-server:8080/mcp")
        logger.info("Retrieving available MCP tools...")
        mcp_tools = await mcp.list_tools()
        tool_names = [tool.name for tool in mcp_tools]
        logger.info(f"MCP tools available: {tool_names}")
        
        all_tools = [search_destination_guide] + mcp_tools
        logger.info(f"Total tools assembled: {len(all_tools)} (1 RAG + {len(mcp_tools)} MCP)")
        
        logger.info(f"Creating agent with {len(all_tools)} tools...")
        agent = create_agent(
            model = llm,
            tools = all_tools,
            system_prompt=system_prompt
            )
        logger.info("Agent created successfully")
        
        # Execute asynchronously while the connection context manager is active
        logger.info("Invoking agent with user message...")
        
        callback_handler = StreamlitCallbackHandler()
        
        response = await agent.ainvoke(
            {"messages": chat_history + [("user", user_input)]},
            config={"callbacks": [callback_handler]}
        )
        response_text = response["messages"][-1].content
        logger.info(f"Agent execution completed. Response size: {len(response_text)} chars")
        return response_text, callback_handler

# --- 5. Sidebar Interface ---
st.sidebar.title("Knowledge Base Manager")

if st.sidebar.button("New Chat", type="primary", use_container_width=True):
    logger.info("Starting new chat: clearing conversation history")
    st.session_state.messages = []
    st.rerun()

st.sidebar.divider()
st.sidebar.subheader("Upload Document")
uploaded_pdf = st.sidebar.file_uploader("Upload a destination guide (PDF)", type=["pdf"])

if st.sidebar.button("Process & Ingest PDF"):
    if uploaded_pdf is not None:
        logger.info(f"Starting PDF ingestion: {uploaded_pdf.name}")
        with st.sidebar.status("Ingesting PDF in batches of 32..."):
            count = add_pdf_to_vectorstore(uploaded_pdf)
            logger.info(f"PDF ingestion complete: {count} chunks added from {uploaded_pdf.name}")
            st.sidebar.success(f"Ingested '{uploaded_pdf.name}' ({count} chunks).")
            st.rerun()
    else:
        st.sidebar.warning("Please select a PDF file.")

st.sidebar.divider()
st.sidebar.subheader("Vector Store Contents")
chunk_counts = get_chunk_counts_per_source()
if chunk_counts:
    st.sidebar.dataframe(
        [{"File": source, "Chunks": count} for source, count in chunk_counts.items()],
        use_container_width=True,
        hide_index=True,
    )
    st.sidebar.metric("Total Vectors", sum(chunk_counts.values()))
    st.sidebar.caption(f"Total: {sum(chunk_counts.values())} chunks across {len(chunk_counts)} files")
else:
    st.sidebar.info("No documents currently indexed.")

st.sidebar.divider()
st.sidebar.subheader("Manage Vector Store")
existing_sources = list_indexed_sources()

if existing_sources:
    selected_source = st.sidebar.selectbox("Select document to remove", options=existing_sources)
    if st.sidebar.button("Delete Selected Document"):
        logger.info(f"Deleting document: {selected_source}")
        delete_source_from_vectorstore(selected_source)
        logger.info(f"Document deleted: {selected_source}")
        st.sidebar.success(f"Deleted '{selected_source}'.")
        st.rerun()
else:
    st.sidebar.info("No documents currently indexed.")

if st.sidebar.button("Reset Entire Index", type="secondary"):
    logger.info("Resetting entire vector store")
    clear_entire_vectorstore()
    logger.info("Vector store reset complete")
    st.sidebar.success("Database collection reset.")
    st.rerun()

st.sidebar.divider()
st.sidebar.subheader("Test Retrieval")
test_query = st.sidebar.text_input("Try a query", key="test_query")
test_threshold = st.sidebar.slider(
    "Relevance score threshold",
    min_value=0.0,
    max_value=1.0,
    value=RERANK_SCORE_THRESHOLD,
    step=0.05,
    key="test_threshold",
)
if st.sidebar.button("Search"):
    if test_query:
        logger.info(f"Test retrieval query: '{test_query}' (threshold={test_threshold})")
        test_results = retrieve_destination_docs(test_query, score_threshold=test_threshold)
        if not test_results:
            st.sidebar.info("No results above threshold.")
        for i, (doc, score) in enumerate(test_results, start=1):
            st.sidebar.write(f"**{i}. {doc.metadata.get('source_file', 'unknown')}** (score: {score:.2f})")
            st.sidebar.caption(doc.page_content[:300] + "..." if len(doc.page_content) > 300 else doc.page_content)
    else:
        st.sidebar.warning("Please enter a query.")

# --- 6. Main Chat Interface ---
st.title("AI Travel Planning Assistant")

if "messages" not in st.session_state:
    st.session_state.messages = []

# Display conversation history
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("citations"):
            with st.expander("Sources"):
                for source in msg["citations"]:
                    st.markdown(f"- {source}")

# User Input Handler
if user_input := st.chat_input("Ask a question or request a weather-aware itinerary..."):
    logger.info(f"User message received: {user_input}")
    st.session_state.messages.append({"role": "user", "content": user_input})
    with st.chat_message("user"):
        st.markdown(user_input)

    with st.chat_message("assistant"):
        # Create a status container to show tool calls
        with st.status("Processing your request...", expanded=True) as status_box:
            # Prepare formatted history tuple list for LangChain prompt placeholder
            formatted_history = [
                ("human" if msg["role"] == "user" else "ai", msg["content"]) 
                for msg in st.session_state.messages[:-1]
            ]
            logger.info(f"Formatted chat history: {len(formatted_history)} previous messages")
            
            # Execute async agent pipeline safely, reusing one loop for the whole session
            logger.info("Processing user query through agent pipeline...")
            loop = get_session_event_loop()
            asyncio.set_event_loop(loop)
            output_text, callback_handler = loop.run_until_complete(run_travel_agent(user_input, formatted_history))
            logger.info(f"Agent response generated: {len(output_text)} characters")
            
            # Display available tools and tool calls
            status_box.write("**Available Tools:** fetch_weather + fetch_currency_conversion + RAG Search")
            callback_handler.display_calls(status_box)
            
            status_box.update(label="Processing complete!", state="complete")
        
        st.markdown(output_text)
        if callback_handler.citations:
            with st.expander("Sources"):
                for source in callback_handler.citations:
                    st.markdown(f"- {source}")
        st.session_state.messages.append({
            "role": "assistant",
            "content": output_text,
            "citations": callback_handler.citations,
        })
        logger.info("Response displayed and stored in session state")