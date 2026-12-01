from collections import Counter
from pathlib import Path
from langchain_chroma import Chroma
from langchain_openai import OpenAIEmbeddings
from langchain_community.document_loaders import PyMuPDFLoader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
import chromadb
import logging
import re
import pycountry


logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Use absolute path or path relative to where script is running from
dir_path = Path(__file__).parent / "data"

DEFAULT_COUNTRY = "Singapore"
COUNTRIES = [c.name for c in pycountry.countries]


# --- 1. Country Detection ---
def detect_country(title: str, sample_text: str) -> str:
    """Detect primary country from filename + first few pages by counting country-name mentions."""
    text = f"{title}\n{sample_text}".lower()
    counts = Counter()
    for country in COUNTRIES:
        count = text.count(country.lower())
        if count > 0:
            counts[country] += count
    if counts:
        return counts.most_common(1)[0][0]
    return "Unknown"


# --- 2. PDF Text Cleaning ---
def preprocess_pdf_text(text: str) -> str:
    if not text:
        return ""
    # remove weird spaces
    text = text.replace("\xa0", " ")
    # normalize whitespace
    text = re.sub(r"\s+", " ", text)
    # remove page numbers
    text = re.sub(r"^\s*\d+\s*$", "", text, flags=re.MULTILINE)
    # remove separators
    text = re.sub(r"[-_=]{3,}", " ", text)
    # fix punctuation spacing
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    # create paragraph breaks
    text = re.sub(r"\.\s+", ".\n\n", text)
    return text.strip()


# --- 3. Document Type Detection ---
def detect_doc_type(text: str) -> str:
    text = text.lower()
    if "day 1" in text or "day 2" in text or "day 3" in text or "itinerary" in text:
        return "itinerary"
    return "general"


# --- 4. PDF Loading ---
def load_pdf(file_path: Path) -> list[Document]:
    loader = PyMuPDFLoader(str(file_path))
    pages = loader.load()
    logger.info(f"Loaded {len(pages)} pages from {file_path.name}")

    sample_text = "\n".join(page.page_content for page in pages[:3])
    country = detect_country(file_path.name, sample_text)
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
                    "source_file": file_path.name,
                    "page": page_num,
                    "country": country,
                },
            )
        )
    return docs


# --- 5. Splitter ---
splitter = RecursiveCharacterTextSplitter(
    chunk_size=700,
    chunk_overlap=150,
    separators=["\n\n", "\n", ". ", " ", ""],
)


# --- 6. Vectorstore Setup & Helpers ---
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


def add_all_pdf_to_vectorstore():
    logger.info(f"Starting PDF processing for : {dir_path}")
    
    if not dir_path.exists():
        logger.error(f"Data directory not found: {dir_path}")
        return
    
    pdf_files = list(dir_path.glob("*.pdf"))
    if not pdf_files:
        logger.warning(f"No PDF files found in {dir_path}")
        return

    vectorstore = get_vectorstore()

    for file in pdf_files:
        logger.info(f"Processing: {file.name}")
        docs = load_pdf(file)

        logger.info("Splitting document into chunks...")
        chunks = splitter.split_documents(docs)
        logger.info(f"Created {len(chunks)} chunks")

        for idx, chunk in enumerate(chunks):
            chunk.metadata["chunk_id"] = idx
            chunk.metadata["doc_type"] = detect_doc_type(chunk.page_content)

        logger.info(f"Removing previous vectors for {file.name}...")
        vectorstore._collection.delete(where={"source_file": file.name})
        logger.info(f"Previous vectors removed")

        logger.info(f"Inserting {len(chunks)} chunks in batches of 32...")
        batch_size = 32
        logger.info(f"Iterating for  {(len(chunks)//batch_size)+1} times.")
        for i in range(0, len(chunks), batch_size):
            batch = chunks[i : i + batch_size]
            vectorstore.add_documents(batch)
            logger.info(f"Batch {i//batch_size + 1} inserted ({len(batch)} chunks)")

        logger.info(f"PDF ingestion complete: {len(chunks)} chunks added")


if __name__ == "__main__":
    add_all_pdf_to_vectorstore()
