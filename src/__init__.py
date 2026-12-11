from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from src.embeddings.routes import embeddings_router
from src.auth.routes import auth_router
from src.auth.dependencies import get_optional_principal
from src.auth.schemas import Principal
from src.vector_store.routes import vector_store_router
from src.enterprises.routes import enterprise_router
from src.documents.routes import documents_router
from src.ingestion.routes import ingestion_router
from src.retrieval.routes import retrieval_router
from src.chat.routes import chat_router

version = "v1"

description = """
A RAG application by theoptiplexcoder
    """

version_prefix =f"/api/{version}"
frontend_dist = Path(__file__).parent.parent / "web" / "dist"

app = FastAPI(
    title="Ragster",
    description=description,
    version=version,
)


@app.middleware("http")
async def protect_cookie_sessions_from_cross_site_writes(request, call_next):
    if (request.method in {"POST", "PUT", "PATCH", "DELETE"}
            and request.cookies.get("ragster_session")
            and not request.headers.get("authorization")):
        origin = request.headers.get("origin")
        expected_origin = str(request.base_url).rstrip("/")
        if origin != expected_origin:
            return JSONResponse({"detail": "Cross-origin request denied"}, status_code=403)
    return await call_next(request)

app.include_router(embeddings_router, prefix=f"{version_prefix}/embeddings", tags=["embeddings"])
app.include_router(auth_router, prefix=f"{version_prefix}/auth", tags=["auth"])

app.include_router(vector_store_router, prefix=f"{version_prefix}/vector-store", tags=["vector-store"])
app.include_router(retrieval_router, prefix=f"{version_prefix}/retrieval", tags=["retrieval"])
app.include_router(enterprise_router, prefix=f"{version_prefix}/enterprise", tags=["enterprise"])
app.include_router(documents_router, prefix=f"{version_prefix}/documents", tags=["documents"])
app.include_router(ingestion_router, prefix=f"{version_prefix}/documents", tags=["ingestion"])
app.include_router(chat_router, prefix=f"{version_prefix}/chat", tags=["chat"])

if (frontend_dist / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=frontend_dist / "assets"), name="frontend-assets")


def frontend_page(legacy_name: str):
    built_index = frontend_dist / "index.html"
    if built_index.is_file():
        return FileResponse(built_index)
    return FileResponse(Path(__file__).parent / "static" / legacy_name)

@app.get("/login", include_in_schema=False)
async def login_page():
    return frontend_page("login.html")

@app.get("/app", include_in_schema=False)
async def user_workspace(principal: Principal | None = Depends(get_optional_principal)):
    if principal is None:
        return RedirectResponse(url="/login?next=/app", status_code=303)
    return frontend_page("workspace.html")

@app.get("/app/departments/{department_id}", include_in_schema=False)
async def department_workspace(
    department_id: str,
    principal: Principal | None = Depends(get_optional_principal),
):
    if principal is None:
        return RedirectResponse(url=f"/login?next=/app/departments/{department_id}", status_code=303)
    if department_id not in principal["department_ids"]:
        raise HTTPException(status_code=404, detail="Department not found")
    return frontend_page("workspace.html")

@app.get("/admin", include_in_schema=False)
async def admin_dashboard(principal: Principal | None = Depends(get_optional_principal)):
    if principal is None:
        return RedirectResponse(url="/login?next=/admin", status_code=303)
    if principal["role"] != "admin":
        raise HTTPException(status_code=403, detail="Enterprise admin access required")
    return frontend_page("admin.html")


@app.get("/", include_in_schema=False)
async def frontend_root():
    if (frontend_dist / "index.html").is_file():
        return FileResponse(frontend_dist / "index.html")
    return RedirectResponse(url="/login", status_code=303)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/{frontend_path:path}", include_in_schema=False)
async def frontend_routes(frontend_path: str):
    if frontend_path.startswith("api/") or "." in frontend_path:
        raise HTTPException(status_code=404, detail="Not found")
    if (frontend_dist / "index.html").is_file():
        return FileResponse(frontend_dist / "index.html")
    raise HTTPException(status_code=404, detail="Not found")
