import logging

import psycopg
from openai import APIError, APITimeoutError, RateLimitError
from pydantic import BaseModel, Field, field_validator
from app.auth import UserResponse, get_current_user
from app.documents import router as documents_router


from fastapi import Depends, FastAPI, HTTPException
from app.answer import AnswerGenerationError
from app.ask import ask_question
from app.hybrid_search import hybrid_search

from app.auth import router as auth_router
from fastapi.middleware.cors import CORSMiddleware


logger = logging.getLogger(__name__)

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(auth_router)
app.include_router(documents_router)

class QuestionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)

    @field_validator("question")
    @classmethod
    def validate_question(cls, value):
        cleaned = value.strip()

        if not cleaned:
            raise ValueError("Question cannot contain only whitespace.")

        return cleaned


class SearchRequest(QuestionRequest):
    limit: int = Field(default=20, ge=1, le=100, strict=True)


class AskRequest(QuestionRequest):
    pass


class SearchResult(BaseModel):
    chunk_id: int
    document_id: int
    title: str
    page: int
    url: str
    text: str
    rrf_score: float
    source_ranks: dict[str, int]


class SearchResponse(BaseModel):
    question: str
    count: int
    results: list[SearchResult]


class Citation(BaseModel):
    source_id: str
    chunk_id: int
    document_id: int
    title: str
    page: int = Field(ge=1)
    url: str


class AskResponse(BaseModel):
    answer: str
    citations: list[Citation]
    found: bool


@app.get("/")
def hello():
    return {"message": "Welcome"}


@app.post("/search", response_model=SearchResponse)
def search(
    request: SearchRequest,
    current_user: UserResponse = Depends(get_current_user),
):
    try:
        results = hybrid_search(
            request.question,
            limit=request.limit,
            candidate_limit=max(20, request.limit),
            role=current_user.role,
        )

    except APITimeoutError as exc:
        logger.exception("Embedding service timed out.")
        raise HTTPException(
            status_code=504,
            detail="The embedding service timed out. Try again later.",
        ) from exc

    except RateLimitError as exc:
        logger.exception("Embedding service request limit reached.")
        raise HTTPException(
            status_code=503,
            detail="The embedding service is temporarily unavailable.",
        ) from exc

    except APIError as exc:
        logger.exception("Embedding service request failed.")
        raise HTTPException(
            status_code=502,
            detail="The embedding service request failed.",
        ) from exc

    except psycopg.Error as exc:
        logger.exception("Database search failed.")
        raise HTTPException(
            status_code=503,
            detail="The database search service is unavailable.",
        ) from exc

    return SearchResponse(
        question=request.question,
        count=len(results),
        results=results,
    )


@app.post("/ask", response_model=AskResponse)
def ask(
    request: AskRequest,
    current_user: UserResponse = Depends(get_current_user),
):
    try:
        result = ask_question(
        request.question,
        role=current_user.role,
    )

    except APITimeoutError as exc:
        logger.exception("An AI service timed out.")
        raise HTTPException(
            status_code=504,
            detail="An AI service timed out. Try again later.",
        ) from exc

    except RateLimitError as exc:
        logger.exception("AI service request limit reached.")
        raise HTTPException(
            status_code=503,
            detail="An AI service is temporarily unavailable.",
        ) from exc

    except APIError as exc:
        logger.exception("An AI service request failed.")
        raise HTTPException(
            status_code=502,
            detail="An AI service request failed.",
        ) from exc

    except psycopg.Error as exc:
        logger.exception("Database access failed while answering.")
        raise HTTPException(
            status_code=503,
            detail="The database service is unavailable.",
        ) from exc

    except AnswerGenerationError as exc:
        logger.exception("Generated answer failed validation.")
        raise HTTPException(
            status_code=502,
            detail="A valid cited answer could not be generated.",
        ) from exc

    return AskResponse(**result)