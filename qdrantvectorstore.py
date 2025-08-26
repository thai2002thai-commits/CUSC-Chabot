import os
from langchain.vectorstores import Qdrant
from langchain.embeddings import OpenAIEmbeddings
from qdrant_client import QdrantClient
from qdrant_client.models import VectorParams, Distance
from langchain.schema import Document

# ========== 1. Khởi tạo kết nối và embeddings ==========
os.environ['OPENAI_API_KEY'] = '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'
api_key = os.environ["OPENAI_API_KEY"]

embedding_model = OpenAIEmbeddings(api_key=api_key)
client = QdrantClient(host="localhost", port=6333)

# ========== 2. Tạo collection ==========
collection_name = "CUSCVectorStore"

if not client.collection_exists(collection_name):
    client.create_collection(
        collection_name=collection_name,
        vectors_config=VectorParams(size=3072, distance=Distance.COSINE)
    )
    print("✅ Đã tạo collection.")
else:
    print("⚠️ Collection đã tồn tại, không tạo lại.")

# ========== 4. Tạo vectorstore và thêm sub-docs ==========
vectorstore = Qdrant(
    client=client,
    collection_name=collection_name,
    embeddings=embedding_model
)

