import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, HttpUrl

from app.auth import UserResponse, require_admin
from app.chunking import chunk_pages
from app.pdf_parser import extract_pages
from ingest import EXCLUDED_PAGES, connect_db


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["Documents"])

MAX_UPLOAD_BYTES = 20 * 1024 * 1024


class DocumentUploadResponse(BaseModel):
    document_id: int
    title: str
    chunk_count: int
    excluded_pages: list[int]
    embedding_status: Literal["pending"] = "pending"


@router.post("", response_model=DocumentUploadResponse, status_code=201)
def upload_document(
    file: UploadFile = File(...),
    title: str = Form(..., min_length=1, max_length=200),
    department: str = Form(..., min_length=1, max_length=100),
    year: str = Form(
        ...,
        pattern=r"^[0-9]{4}(?:[-–][0-9]{2,4})?$",
    ),
    url: HttpUrl = Form(...),
    access_level: Literal[
        "public", "student", "professor", "admin"
    ] = Form("public"),
    policy_key: str | None = Form(
        None,
        min_length=1,
        max_length=100,
        pattern=r"^[a-z0-9][a-z0-9_-]*$",
    ),
    current_user: UserResponse = Depends(require_admin),
):
    title = title.strip()
    department = department.strip()

    if not title or not department:
        raise HTTPException(
            status_code=422,
            detail="Title and department cannot contain only whitespace.",
        )

    original_filename = Path(file.filename or "").name

    if Path(original_filename).suffix.lower() != ".pdf":
        raise HTTPException(
            status_code=415,
            detail="Upload a PDF file.",
        )

    source_url = str(url)

    # Reject duplicates before doing expensive PDF conversion.
    try:
        with connect_db() as conn:
            existing = conn.execute(
                "SELECT id FROM documents WHERE url = %s;",
                (source_url,),
            ).fetchone()

    except psycopg.Error as exc:
        logger.error(
            "Upload database lookup failed (%s).",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="The document database is unavailable.",
        ) from exc

    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="A document with this source URL already exists.",
        )

    try:
        content = file.file.read(MAX_UPLOAD_BYTES + 1)

        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail="PDF files must be 20 MiB or smaller.",
            )

        if not content.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=415,
                detail="The uploaded file does not have a PDF header.",
            )

        excluded_pages = set(
            EXCLUDED_PAGES.get(original_filename, set())
        )

        with TemporaryDirectory(prefix="campus-upload-") as directory:
            # Never use the client-provided filename as a storage path.
            pdf_path = Path(directory) / "document.pdf"
            pdf_path.write_bytes(content)

            try:
                pages = extract_pages(str(pdf_path))
                included_pages = [
                    page
                    for page in pages
                    if page["page"] not in excluded_pages
                ]
                chunks = chunk_pages(included_pages)

            except Exception as exc:
                logger.error(
                    "Uploaded PDF conversion failed (%s).",
                    type(exc).__name__,
                )
                raise HTTPException(
                    status_code=422,
                    detail="The PDF could not be processed.",
                ) from exc

        if not chunks:
            raise HTTPException(
                status_code=422,
                detail="No nonempty passages were extracted from the PDF.",
            )

        try:
            with connect_db() as conn:
                document_id = conn.execute(
                    """
                    INSERT INTO documents
                        (title, department, year, url, access_level, policy_key)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING id;
                    """,
                    (
                        title,
                        department,
                        year,
                        source_url,
                        access_level,
                        policy_key,
                    ),
                ).fetchone()[0]

                with conn.cursor() as cursor:
                    cursor.executemany(
                        """
                        INSERT INTO chunks (document_id, page, text)
                        VALUES (%s, %s, %s);
                        """,
                        [
                            (
                                document_id,
                                chunk["page"],
                                chunk["text"],
                            )
                            for chunk in chunks
                        ],
                    )

        except psycopg.errors.UniqueViolation as exc:
            # Also handles another upload inserting the URL concurrently.
            raise HTTPException(
                status_code=409,
                detail="A document with this source URL already exists.",
            ) from exc

        except psycopg.Error as exc:
            logger.error(
                "Document upload storage failed (%s).",
                type(exc).__name__,
            )
            raise HTTPException(
                status_code=503,
                detail="The document could not be stored.",
            ) from exc

        return DocumentUploadResponse(
            document_id=document_id,
            title=title,
            chunk_count=len(chunks),
            excluded_pages=sorted(excluded_pages),
        )

    finally:
        file.file.close()