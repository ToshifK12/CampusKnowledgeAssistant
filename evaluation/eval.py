import argparse
import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from evaluation.fixtures import temporary_documents
from openai import APIConnectionError, APITimeoutError
from app.answer import AnswerGenerationError


EVALUATION_DIR = Path(__file__).resolve().parent
QUESTIONS_FILE = EVALUATION_DIR / "eval_questions.json"
RESULTS_DIR = EVALUATION_DIR / "results"


EXPECTED_CATEGORIES = {
    "normal": 20,
    "course_code": 10,
    "unanswerable": 10,
    "policy_conflict": 5,
    "permission": 5,
}


REQUIRED_FIELDS = {
    "id",
    "category",
    "question",
    "expected_answer",
    "expected_document",
    "expected_page",
    "role",
    "expected_found",
}


def load_questions():
    if not QUESTIONS_FILE.exists():
        raise FileNotFoundError(
            f"Dataset not found: {QUESTIONS_FILE}"
        )

    with QUESTIONS_FILE.open("r", encoding="utf-8") as file:
        questions = json.load(file)

    return questions


def validate_questions(questions):
    if not isinstance(questions, list):
        raise ValueError("Dataset must be a JSON list.")

    if len(questions) != 50:
        raise ValueError(
            f"Expected 50 questions, found {len(questions)}."
        )

    seen_ids = set()
    seen_questions = set()

    for index, item in enumerate(questions, start=1):
        if not isinstance(item, dict):
            raise ValueError(
                f"Question {index} must be a dictionary."
            )

        missing_fields = REQUIRED_FIELDS - item.keys()

        if missing_fields:
            raise ValueError(
                f"Question {index} is missing {missing_fields}."
            )

        question_id = item["id"]

        if not isinstance(question_id, str):
            raise ValueError("Question ID must be a string.")

        if question_id in seen_ids:
            raise ValueError(
                f"Duplicate question ID: {question_id}"
            )

        seen_ids.add(question_id)

        for field in ("question", "expected_answer"):
            value = item[field]

            if not isinstance(value, str) or not value.strip():
                raise ValueError(
                    f"{question_id}: Invalid {field}."
                )

        normalized_question = " ".join(
            item["question"].lower().split()
        )

        if normalized_question in seen_questions:
            raise ValueError(
                f"{question_id}: Duplicate question."
            )

        seen_questions.add(normalized_question)

        if item["category"] not in EXPECTED_CATEGORIES:
            raise ValueError(
                f"{question_id}: Invalid category."
            )

        if item["role"] not in ("student", "professor", "admin"):
            raise ValueError(
                f"{question_id}: Invalid role."
            )

        if not isinstance(item["expected_found"], bool):
            raise ValueError(
                f"{question_id}: expected_found must be boolean."
            )

        if item["expected_found"]:
            document = item["expected_document"]
            page = item["expected_page"]

            if not isinstance(document, str) or not document.strip():
                raise ValueError(
                    f"{question_id}: Missing expected document."
                )

            if type(page) is not int or page < 1:
                raise ValueError(
                    f"{question_id}: Invalid expected page."
                )

        else:
            if (
                item["expected_document"] is not None
                or item["expected_page"] is not None
            ):
                raise ValueError(
                    f"{question_id}: Unexpected source."
                )

        if item["category"] in ("policy_conflict", "permission"):
            fixture = item.get("fixture")

            if not isinstance(fixture, dict):
                raise ValueError(
                    f"{question_id}: Missing test fixture."
                )

            documents = fixture.get("documents")

            if not isinstance(documents, list) or not documents:
                raise ValueError(
                    f"{question_id}: Missing fixture documents."
                )

    expected_ids = {
        f"Q{number:02d}" for number in range(1, 51)
    }

    if seen_ids != expected_ids:
        raise ValueError("Question IDs must cover Q01 to Q50.")

    category_counts = Counter(
        item["category"] for item in questions
    )

    if category_counts != EXPECTED_CATEGORIES:
        raise ValueError(
            f"Incorrect category distribution: {category_counts}"
        )


def print_summary(questions):
    categories = Counter(
        item["category"] for item in questions
    )

    answerable = sum(
        item["expected_found"] for item in questions
    )

    unanswerable = len(questions) - answerable

    print("\nCampus Knowledge Assistant Evaluation")
    print("=" * 45)

    print(f"Total questions: {len(questions)}")
    print(f"Expected answers: {answerable}")
    print(f"Expected refusals: {unanswerable}")

    print("\nCategory distribution")

    for category, count in categories.items():
        print(f"  {category}: {count}")

    print("\nDataset validation: PASSED")


def run_evaluation(item):

    from app.ask import ask_question
    from app.answer_prompt import prepare_sources

    captured_sources = []

    def capture_sources(passages):
        source_content, source_lookup = prepare_sources(
            passages
        )

        captured_sources.extend(
            json.loads(source_content)
        )

        return source_content, source_lookup

    with patch(
        "app.answer.prepare_sources",
        side_effect=capture_sources,
    ):
        result = ask_question(
            item["question"],
            role=item["role"],
        )

    return {
        "id": item["id"],
        "category": item["category"],
        "question": item["question"],
        "role": item["role"],
        "expected_answer": item["expected_answer"],
        "expected_document": item["expected_document"],
        "expected_page": item["expected_page"],
        "expected_found": item["expected_found"],
        "generated_answer": result["answer"],
        "found": result["found"],
        "citations": result["citations"],
        "retrieved_contexts": [
            source["text"] for source in captured_sources
        ],
        "sources": captured_sources,
    }

def evaluate_question(item):
    if item["category"] in ("policy_conflict", "permission"):
        from app.embeddings import embed_text

        with temporary_documents(item, embedder=embed_text):
            return run_evaluation(item)

    return run_evaluation(item)

def save_result(result):
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    output_file = RESULTS_DIR / f"{result['id']}.json"

    with output_file.open("w", encoding="utf-8") as file:
        json.dump(
            result,
            file,
            indent=2,
            ensure_ascii=False,
        )

    print(f"\nResult saved to {output_file}")

def run_batch(questions):
    total = len(questions)
    completed = 0
    failed = 0
    skipped = 0

    print(f"\nStarting evaluation of {total} questions.")

    for index, item in enumerate(questions, start=1):
        question_id = item["id"]
        if already_processed(question_id):
            skipped += 1
            print(f"SKIP: {question_id} already processed")
            continue

        print(f"\n[{index}/{total}] Evaluating {question_id}")
        print(item["question"])

        try:
            result = evaluate_question(item)
            save_result(result)

            completed += 1
            print(f"PASS: {question_id} evaluated")

        except (
            APIConnectionError,
            APITimeoutError,
            AnswerGenerationError,
        ) as error:
            failed += 1
            save_failure(item, error)
            print(f"ERROR: {question_id} - {type(error).__name__}")
            continue

        except Exception as error:
            print(f"STOPPED: {question_id} - {type(error).__name__}")
            raise

    attempted = completed + failed

    print("\n" + "=" * 45)
    print("BATCH EVALUATION SUMMARY")
    print("=" * 45)
    print(f"Total questions: {total}")
    print(f"Previously processed: {skipped}")
    print(f"Attempted this run: {attempted}")
    print(f"Completed this run: {completed}")
    print(f"Failed this run: {failed}")

    if attempted > 0:
        print(f"Completion rate this run: {completed / attempted:.1%}")
    else:
        print("No new questions to evaluate.")

def already_processed(question_id):
    result_file = RESULTS_DIR / f"{question_id}.json"
    failure_file = RESULTS_DIR / "failures" / f"{question_id}.json"

    return result_file.exists() or failure_file.exists()

def save_failure(item, error):
    failure_dir = RESULTS_DIR / "failures"
    failure_dir.mkdir(parents=True, exist_ok=True)

    failure = {
        "id": item["id"],
        "category": item["category"],
        "question": item["question"],
        "error_type": type(error).__name__,
        "status": "failed",
    }

    path = failure_dir / f"{item['id']}.json"
    with path.open("w", encoding="utf-8") as file:
        json.dump(failure, file, indent=2, ensure_ascii=False)

def main():
    parser = argparse.ArgumentParser(
        description="Evaluate Campus Knowledge Assistant."
    )

    group = parser.add_mutually_exclusive_group()

    group.add_argument(
        "--question",
        type=str,
        help="Run one live evaluation, for example Q01.",
    )

    group.add_argument(
        "--all",
        action="store_true",
        help="Run all 50 evaluation questions.",
    )

    args = parser.parse_args()

    questions = load_questions()

    validate_questions(questions)

    print_summary(questions)

    if args.all:
        run_batch(questions)
        return

    if not args.question:
        print("\nDry run complete.")
        print("No API requests were made.")
        return

    question_id = args.question.strip().upper()

    selected_question = next(
        (
            item
            for item in questions
            if item["id"] == question_id
        ),
        None,
    )

    if selected_question is None:
        raise ValueError(
            f"Question {question_id} does not exist."
        )

    print(f"\nEvaluating {question_id}...")
    print(selected_question["question"])

    result = evaluate_question(selected_question)

    print("\nGenerated answer:")
    print(result["generated_answer"])

    print("\nExpected answer:")
    print(result["expected_answer"])

    print(f"\nFound: {result['found']}")
    print(f"Citations: {len(result['citations'])}")
    print(
        f"Retrieved contexts: "
        f"{len(result['retrieved_contexts'])}"
    )

    save_result(result)


if __name__ == "__main__":
    main()