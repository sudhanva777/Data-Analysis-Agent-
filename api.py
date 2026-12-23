import logging
import os
import re
import time
from typing import List, Optional

from fastapi import FastAPI, File, UploadFile, HTTPException, Query, Request, Response, Depends, BackgroundTasks
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi import APIRouter
from sqlalchemy.exc import SQLAlchemyError
from src.services.auth import get_secret_key
from pydantic import BaseModel, Field

from src.workspace import owner, directory, member
from src.config import AnalysisUnavailable, MODEL_NAME
from src.analysis_service import (
    answer_question,
    clean_dataset_file,
    delete_dataset_file,
    fetch_history,
    get_dataset_details,
    get_dataset_insights,
    get_dataset_profile,
    get_dataset_quality,
    load_dataset_snapshot,
    list_datasets,
    upload_dataset_file,
)
from src.auth.dependencies import get_current_user
from src.auth.routes import router as auth_router
from src.dataset_summary import build_rich_dataset_summary
from src.db.postgresql import check_ready
from src.schemas.pdf_export import PDFExportRequest
from src.services.pdf_generator import generate_analysis_pdf

# Create required directories
os.makedirs("data", exist_ok=True)
os.makedirs("outputs", exist_ok=True)
os.makedirs("logs", exist_ok=True)


get_secret_key()

# CORS and docs configuration
allowed_origins_raw = os.environ.get("ALLOWED_ORIGINS", "")
ALLOWED_ORIGINS = [origin.strip().rstrip("/") for origin in allowed_origins_raw.split(",")
                   if origin.strip().startswith(("https://", "http://"))]
ENABLE_OPENAPI_DOCS = os.environ.get("ENABLE_OPENAPI_DOCS", "true").lower() in ("1", "true", "yes")


def check_origin(request: Request):
    """Enforce browser write origins even for requests that need no CORS preflight."""
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    origin = request.headers.get("origin")
    if origin is None or origin in ALLOWED_ORIGINS:
        return
    host = request.headers.get("host")
    # A TLS-terminating proxy forwards the original Host over HTTP internally.
    if origin in (f"https://{host}", f"{request.url.scheme}://{host}"):
        return
    raise HTTPException(403, "Untrusted request origin")


app = FastAPI(
    dependencies=[Depends(check_origin)],
    title="CSV/Excel Data Q&A Agent API",
    description="REST API for authenticated tabular analysis",
    version="1.0.0",
    docs_url="/docs" if ENABLE_OPENAPI_DOCS else None,
    redoc_url="/redoc" if ENABLE_OPENAPI_DOCS else None,
    openapi_url="/openapi.json" if ENABLE_OPENAPI_DOCS else None,
)

logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(levelname)s %(message)s")
logger = logging.getLogger("api")

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    # Pydantic includes raw input and sometimes non-serializable context.
    details = [{"loc": err["loc"], "msg": err["msg"]} for err in exc.errors()]
    return JSONResponse(status_code=422, content={"error": "Invalid request payload.", "details": details})


@app.exception_handler(SQLAlchemyError)
async def unavailable(request: Request, exc: SQLAlchemyError):
    logger.error("Database operation failed (%s)", type(exc).__name__)
    return JSONResponse(status_code=503, content={"detail": "Service temporarily unavailable. Please try again later."})


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled server error (%s)", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={"error": "Something went wrong processing this request."},
    )

# Enable CORS for React frontend (Vite dev server)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type", "X-Session-Mode"],
    expose_headers=["Retry-After", "Content-Disposition"],
)

async def bind_workspace(response: Response, user=Depends(get_current_user)):
    response.headers["Cache-Control"] = "private, no-store"
    token = owner.set(user.id)
    try:
        if user.id is None:
            raise HTTPException(401, "Authentication required")
        yield
    finally:
        owner.reset(token)


protected = APIRouter(dependencies=[Depends(bind_workspace)])


@protected.get("/api/outputs/{filename}")
@protected.get("/outputs/{filename}")
def chart(filename: str):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+\.png", filename, re.I):
        raise HTTPException(404, "Chart unavailable")
    try:
        path = member("outputs", filename)
    except (ValueError, OSError):
        raise HTTPException(404, "Chart unavailable") from None
    if path.parent != directory("outputs") or path.suffix.lower() != ".png" or not path.is_file():
        raise HTTPException(404, "Chart unavailable")
    return FileResponse(path, headers={"Cache-Control": "private, no-store"})


@app.get("/ready")
@app.get("/api/ready")
def readiness():
    check_ready()
    return {"status": "ready"}


# Include authentication routes
app.include_router(auth_router)
app.include_router(auth_router, prefix="/api")


class QueryRequest(BaseModel):
    dataset_id: str
    question: str = Field(min_length=1, max_length=2000)


class CleanRequest(BaseModel):
    dataset_id: str
    operations: List[str] = []


@app.get("/health")
def health_check():
    """Basic health check endpoint."""
    return {
        "status": "ok",
        "service": "CSV/Excel Data Q&A Agent API",
        "model": MODEL_NAME,
        "timestamp": time.time(),
    }


@protected.get("/datasets")
def list_dataset_metadata():
    """List available datasets in data/ folder with metadata."""
    return {"status": "success", "datasets": list_datasets()}


@protected.get("/datasets/{dataset_id}")
def retrieve_dataset_details(dataset_id: str):
    """Retrieve detailed schema and preview for a specific dataset."""
    try:
        return get_dataset_details(dataset_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover - defensive
        logger.error("Failed to inspect dataset (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Failed to inspect dataset.") from exc


@protected.delete("/datasets/{dataset_id}")
def remove_dataset(dataset_id: str):
    """Remove a dataset file from the data directory."""
    try:
        return delete_dataset_file(dataset_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover - defensive
        logger.error("Failed to delete dataset (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Failed to delete dataset.") from exc


MAX_UPLOAD_BYTES = 50 * 1024 * 1024

@protected.post("/upload")
async def upload_dataset(file: UploadFile = File(...)):
    """Upload a CSV or Excel file and return metadata + schema."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="A file is required.")

    contents = await file.read(MAX_UPLOAD_BYTES + 1)
    if not contents:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Uploaded file exceeds maximum allowed size of 50 MB.",
        )

    try:
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(upload_dataset_file, file.filename, contents)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover - defensive
        logger.error("Failed to parse uploaded file (%s)", type(exc).__name__)
        raise HTTPException(status_code=400, detail="Failed to parse uploaded file.") from exc


@protected.post("/query")
def process_query(body: QueryRequest):
    """Execute natural language Q&A against dataset using agent pipeline."""
    dataset_id = body.dataset_id.strip()
    question = body.question.strip()

    if not dataset_id or not question:
        raise HTTPException(status_code=400, detail="dataset_id and question are required.")

    try:
        return answer_question(dataset_id, question)
    except AnalysisUnavailable as exc:
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
        raise HTTPException(exc.status_code, str(exc), headers=headers) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Analysis unavailable. Check AI configuration or try a simpler question.") from exc


@protected.get("/history")
def get_history(limit: int = Query(default=50, ge=1, le=200)):
    """Fetch recent interaction history logs from SQLite database."""
    return fetch_history(limit=limit)


# ─── New V2 Endpoints (additive — Phase 1–9) ────────────────────────────────

@protected.get("/profile/{dataset_id}")
def get_profile(dataset_id: str):
    """Return comprehensive data profiling report for a dataset."""
    try:
        return {"status": "success", "profile": get_dataset_profile(dataset_id)}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover
        logger.error("Profiling failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Profiling failed.") from exc


@protected.get("/quality/{dataset_id}")
def get_quality(dataset_id: str):
    """Return data quality score and validation issues for a dataset."""
    try:
        return get_dataset_quality(dataset_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover
        logger.error("Quality scoring failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Quality scoring failed.") from exc


@protected.get("/insights/{dataset_id}")
def get_insights(dataset_id: str):
    """Return automatically generated insights for a dataset."""
    try:
        return get_dataset_insights(dataset_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover
        logger.error("Insight generation failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Insight generation failed.") from exc


@protected.post("/clean")
def clean_dataset_endpoint(body: CleanRequest):
    """Clean a dataset using specified operations (fixed operations)."""
    try:
        return clean_dataset_file(body.dataset_id, body.operations)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail="Cleaning failed.") from exc
    except Exception as exc:  # pragma: no cover
        logger.error("Cleaning failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Cleaning failed.") from exc


@protected.get("/summary/{dataset_id}")
def get_summary(dataset_id: str):
    """Return rich dataset summary used for LLM context."""
    try:
        df, intelligence = load_dataset_snapshot(dataset_id)
        summary_text = build_rich_dataset_summary(
            df,
            dataset_name=dataset_id,
            profile=intelligence["profile"],
            quality=intelligence["quality_score"],
        )
        return {"status": "success", "dataset_id": dataset_id, "summary": summary_text}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover
        logger.error("Summary generation failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Summary generation failed.") from exc


# Compatibility aliases for the older /api/* route names used by earlier frontend builds.
@app.get("/api/health")
def health_check_api():
    return health_check()


@protected.get("/api/datasets")
def list_dataset_metadata_api():
    return list_dataset_metadata()


@protected.get("/api/datasets/{dataset_id}")
def retrieve_dataset_details_api(dataset_id: str):
    return retrieve_dataset_details(dataset_id)


@protected.delete("/api/datasets/{dataset_id}")
def remove_dataset_api(dataset_id: str):
    return remove_dataset(dataset_id)


@protected.post("/api/upload")
async def upload_dataset_api(file: UploadFile = File(...)):
    return await upload_dataset(file)


@protected.post("/api/query")
def process_query_api(body: QueryRequest):
    return process_query(body)


@protected.get("/api/history")
def get_history_api(limit: int = Query(default=50, ge=1, le=200)):
    return get_history(limit=limit)


# V2 /api/* compatibility aliases
@protected.get("/api/profile/{dataset_id}")
def get_profile_api(dataset_id: str):
    return get_profile(dataset_id)


@protected.get("/api/quality/{dataset_id}")
def get_quality_api(dataset_id: str):
    return get_quality(dataset_id)


@protected.get("/api/insights/{dataset_id}")
def get_insights_api(dataset_id: str):
    return get_insights(dataset_id)


@protected.post("/api/clean")
def clean_dataset_api(body: CleanRequest):
    return clean_dataset_endpoint(body)


@protected.get("/api/summary/{dataset_id}")
def get_summary_api(dataset_id: str):
    return get_summary(dataset_id)


# PDF Export endpoint
@protected.post("/export/pdf")
async def export_pdf(request: PDFExportRequest, current_user=Depends(get_current_user), background_tasks: BackgroundTasks = None):
    try:
        from starlette.concurrency import run_in_threadpool
        pdf_path = await run_in_threadpool(generate_analysis_pdf, request.analysis_result)
        dataset_name = request.dataset_name or request.analysis_result.get("dataset_id", "analysis")
        safe_name = "".join(c for c in dataset_name if c.isalnum() or c in (" ", "-", "_")).strip()
        safe_name = safe_name.replace(" ", "_")[:50]
        timestamp = int(time.time())
        filename = f"analysis_report_{safe_name}_{timestamp}.pdf"

        def cleanup():
            try:
                os.unlink(pdf_path)
            except Exception:
                pass

        if background_tasks:
            background_tasks.add_task(cleanup)
        else:
            # Fallback: clean up immediately if no background tasks (shouldn't happen in normal operation)
            cleanup()

        return FileResponse(
            pdf_path,
            media_type="application/pdf",
            headers={"Cache-Control": "private, no-store"},
            filename=filename,
        )
    except Exception as exc:
        logger.error("PDF generation failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="PDF generation failed") from exc


# Compatibility alias for /api/export/pdf
@protected.post("/api/export/pdf")
async def export_pdf_api(request: PDFExportRequest, current_user=Depends(get_current_user), background_tasks: BackgroundTasks = None):
    return await export_pdf(request, current_user, background_tasks)


app.include_router(protected)

