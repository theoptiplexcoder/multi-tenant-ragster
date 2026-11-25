from fastapi import FastAPI
from src.embeddings.routes import embeddings_router
from src.auth.routes import auth_router
from src.vector_store.routes import vector_store_router

version = "v1"

description = """
A RAG application by theoptiplexcoder
    """

version_prefix =f"/api/{version}"

app = FastAPI(
    title="Ragster",
    description=description,
    version=version,
)

app.include_router(embeddings_router, prefix=f"{version_prefix}/embeddings", tags=["embeddings"])
app.include_router(auth_router, prefix=f"{version_prefix}/auth", tags=["auth"])

app.include_router(vector_store_router, prefix=f"{version_prefix}/vector-store", tags=["vector-store"])

@app.get("/health")
async def root():
    return {"status": "ok"}