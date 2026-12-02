import json
import re

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel

from app.answer_prompt import (
    ANSWER_INSTRUCTIONS,
    prepare_sources,
    resolve_citations,
)


load_dotenv()

MODEL = "gpt-4.1-mini"
UNKNOWN_ANSWER = "I don't know."
CITATION_PATTERN = re.compile(r"\[(S\d+)\]")

OUTPUT_INSTRUCTIONS = """
Return answer, found, and source_ids.

If the passages support an answer:
- Set found to true.
- Cite factual claims using individual markers such as [S1].
- Put every cited source ID in source_ids.
- Do not use combined markers such as [S1, S2].

If the passages do not support an answer:
- Set found to false.
- Set answer to exactly "I don't know."
- Set source_ids to an empty list.

A related passage does not necessarily answer the question.
A related passage does not necessarily answer the question.

The source_ids field does not replace inline citations.
When found is true, answer must contain citation markers.

Example of a correctly formatted supported response:
{
  "answer": "The required minimum is six credits. [S1]",
  "found": true,
  "source_ids": ["S1"]
}
Use this example only for formatting, never as evidence.
"""


class AnswerDraft(BaseModel):
    answer: str
    found: bool
    source_ids: list[str]


class AnswerGenerationError(RuntimeError):
    pass


def unknown_answer():
    return {
        "answer": UNKNOWN_ANSWER,
        "citations": [],
        "found": False,
    }


def validate_answer(draft, source_lookup):
    answer = draft.answer.strip()

    if not draft.found:
        if answer != UNKNOWN_ANSWER or draft.source_ids:
            raise AnswerGenerationError(
                "An unsupported answer must contain no citations."
            )

        return unknown_answer()

    if not answer or answer == UNKNOWN_ANSWER:
        raise AnswerGenerationError(
            "A supported answer must contain answer text."
        )

    inline_ids = CITATION_PATTERN.findall(answer)

    if not inline_ids:
        raise AnswerGenerationError(
            "The answer contains no inline citations."
        )

    if set(inline_ids) != set(draft.source_ids):
        raise AnswerGenerationError(
            "Inline citations do not match the listed source IDs."
        )

    try:
        citations = resolve_citations(inline_ids, source_lookup)
    except ValueError as exc:
        raise AnswerGenerationError(
            "The answer cites an unknown source."
        ) from exc

    def replace_marker(match):
        source = source_lookup[match.group(1)]
        return f"[{source['title']}, p. {source['page']}]"

    answer = CITATION_PATTERN.sub(replace_marker, answer)

    return {
        "answer": answer,
        "citations": citations,
        "found": True,
    }


def generate_answer(question, passages):
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Question must be a nonempty string.")

    source_content, source_lookup = prepare_sources(passages)

    if not source_lookup:
        return unknown_answer()

    request_content = json.dumps(
        {
            "question": question.strip(),
            "sources": json.loads(source_content),
        },
        ensure_ascii=False,
    )

    with OpenAI(timeout=30.0, max_retries=0) as client:
        response = client.responses.parse(
            model=MODEL,
            instructions=ANSWER_INSTRUCTIONS + OUTPUT_INSTRUCTIONS,
            input=request_content,
            text_format=AnswerDraft,
            max_output_tokens=1000,
            store=False,
        )

    if response.status != "completed":
        raise AnswerGenerationError(
            "The answer response did not complete."
        )

    draft = response.output_parsed

    if draft is None:
        raise AnswerGenerationError(
            "The model did not return a structured answer."
        )

    return validate_answer(draft, source_lookup)