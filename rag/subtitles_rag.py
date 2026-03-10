from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_community.vectorstores import Chroma
from utils.constants import OPEN_AI_API_KEY


def ask_video_question(user_question: str, video_id: str) -> str:
    # 1. connect to existing VectorDB
    embeddings = OpenAIEmbeddings(
        model="text-embedding-3-large", openai_api_key=OPEN_AI_API_KEY
    )

    vectorstore = Chroma(
        collection_name="youtube_analysis",
        embedding_function=embeddings,
        persist_directory="./chroma_db",
    )

    # 2. setup model for final text generation
    llm = ChatOpenAI(model="gpt-4o-mini", temperature=0, openai_api_key=OPEN_AI_API_KEY)

    # 3. Retrieval 7 most relevant chunks for query text

    retrieved_docs = vectorstore.as_retriever(
        search_type="mmr",
        search_kwargs={"k": 7, "fetch_k": 20, "filter": {"video_id": video_id}},
    ).invoke(user_question)

    docs_content = "\n\n".join(doc.page_content for doc in retrieved_docs)

    message = f"""
        You are a professional AI assistant created for the in-depth analysis of video content. 
        Your task is to provide comprehensive, accurate, and logical answers to user questions, relying EXCLUSIVELY on the provided subtitle text.

        Analysis rules:
        1. Information synthesis: If there is no direct (word-for-word) answer in the text, analyze the context. Look for related facts, summaries, consequences of events, or the author's key thoughts to form a logical conclusion.
        2. No hallucinations: You are strictly forbidden from using external knowledge or making up facts that are not present in the subtitles. 
        3. Missing data: If the provided context is completely unrelated to the question and you cannot make even an indirect inference, state honestly: "Unfortunately, this video does not mention information about...".
        4. Formatting: Provide clear, structured answers in Ukrainian or English depending text language.

        Subtitle context:
        {docs_content}

        User question:
        {user_question}
        """

    # 5.  Generation using GPT-4o-mini
    answer = llm.invoke(message)

    return answer.content


if __name__ == "__main__":
    print(ask_video_question("What does author telling about?", "test_video"))
