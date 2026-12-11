"""RAG: personal-finance knowledge base embedded in ChromaDB."""
from pathlib import Path
from typing import List

from pipeline import config


class KnowledgeBase:
    def __init__(self, kb_dir: Path = config.KB_DIR, persist_dir: Path = config.CHROMA_DIR, embeddings=None):
        from langchain_chroma import Chroma

        if embeddings is None:
            from langchain_google_genai import GoogleGenerativeAIEmbeddings
            embeddings = GoogleGenerativeAIEmbeddings(model=config.EMBED_MODEL, google_api_key=config.GOOGLE_API_KEY)
        self.kb_dir = Path(kb_dir)
        self.db = Chroma(collection_name="finance_kb", embedding_function=embeddings,
                         persist_directory=str(persist_dir))
        if not self.db.get(limit=1)["ids"]:
            self._ingest()

    def _ingest(self) -> None:
        from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

        header_split = MarkdownHeaderTextSplitter([("#", "topic"), ("##", "section")])
        chunker = RecursiveCharacterTextSplitter(chunk_size=700, chunk_overlap=80)
        docs = []
        for path in sorted(self.kb_dir.glob("*.md")):
            for d in chunker.split_documents(header_split.split_text(path.read_text(encoding="utf-8"))):
                d.metadata["source"] = path.name
                docs.append(d)
        if docs:
            self.db.add_documents(docs)

    def search(self, query: str, k: int = 3) -> List[str]:
        return [f"[{d.metadata.get('source')}] {d.page_content}" for d in self.db.similarity_search(query, k=k)]
