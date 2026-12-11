"""Pre-build the ChromaDB knowledge base (optional; the app also builds it on first start)."""
from pipeline.rag import KnowledgeBase

if __name__ == "__main__":
    kb = KnowledgeBase()
    print("Knowledge base ready. Sample query ->", kb.search("how much should I save?", k=1))
