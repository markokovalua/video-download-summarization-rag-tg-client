from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_openai import OpenAIEmbeddings
from langchain_community.vectorstores import Chroma
from langchain_core.documents import Document
from utils.constants import OPEN_AI_API_KEY


def store_text_to_chroma(raw_text: str, video_id: str) -> Chroma:
    # 1. Create doc for text

    doc = Document(
        page_content=raw_text,
        metadata={"source": "memory_string", "video_id": video_id},
    )

    # 2. split text into chunks
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000, chunk_overlap=200, add_start_index=True
    )
    all_splits = text_splitter.split_documents([doc])

    # 3. Transform text into vectors
    embeddings = OpenAIEmbeddings(
        model="text-embedding-3-large", openai_api_key=OPEN_AI_API_KEY
    )

    # 4. Save into ChromaDB
    Chroma.from_documents(
        documents=all_splits,
        embedding=embeddings,
        collection_name="youtube_analysis",
        persist_directory="./chroma_db",
    )


if __name__ == "__main__":
    with open("../test_subtitles.txt", "r") as f:
        text = f.read()
        store_text_to_chroma(text, "test_video")
