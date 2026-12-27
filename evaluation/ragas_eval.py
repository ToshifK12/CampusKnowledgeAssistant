import argparse
import asyncio
import json
import math
import os
from pathlib import Path

os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")

from dotenv import load_dotenv
from openai import AsyncOpenAI
from ragas.embeddings import OpenAIEmbeddings
from ragas.llms import llm_factory
from ragas.metrics.collections import (
    AnswerRelevancy,
    ContextPrecision,
    ContextRecall,
    Faithfulness,
)

from evaluation.metrics import (
    load_outcome,
    read_json,
)

from evaluation.config import (
    QUESTIONS_FILE,
    RAGAS_DIR,
    ERRORS_DIR,
)


PROJECT_DIR = Path(__file__).resolve().parent.parent

LLM_MODEL = "gpt-4.1-mini"
EMBEDDING_MODEL = "text-embedding-3-small"

METRIC_NAMES = (
    "context_precision",
    "context_recall",
    "faithfulness",
    "answer_relevancy",
)


def load_eligible_questions():
    questions = read_json(QUESTIONS_FILE)

    eligible = []

    for item in questions:
        result, failed = load_outcome(item)

        if failed:
            continue

        if not item["expected_found"]:
            continue

        if not result["found"]:
            continue

        contexts = [
            json.dumps(source, ensure_ascii=False)
            for source in result["sources"]
        ]

        if not contexts:
            continue

        if not all(
            isinstance(context, str) and context.strip()
            for context in contexts
        ):
            raise ValueError(
                f"{item['id']}: Invalid retrieved context."
            )

        eligible.append(
            {
                "id": item["id"],
                "category": item["category"],
                "question": item["question"],
                "reference": item["expected_answer"],
                "response": result["generated_answer"],
                "contexts": contexts,
            }
        )

    return eligible


def print_dataset_summary(eligible):
    questions = read_json(QUESTIONS_FILE)

    total = len(questions)

    print("\nRAGAS EVALUATION")
    print("=" * 45)

    print(f"Total questions: {total}")
    print(f"Eligible questions: {len(eligible)}")
    print(f"Excluded questions: {total - len(eligible)}")

    print(f"Evaluator model: {LLM_MODEL}")
    print(f"Embedding model: {EMBEDDING_MODEL}")

    print("\nMetrics:")

    for name in METRIC_NAMES:
        print(f"  - {name}")

    print("=" * 45)


def create_metrics(client):
    llm = llm_factory(
        LLM_MODEL,
        client=client,
    )

    embeddings = OpenAIEmbeddings(
        client=client,
        model=EMBEDDING_MODEL,
    )

    return {
        "context_precision": ContextPrecision(
            llm=llm,
        ),
        "context_recall": ContextRecall(
            llm=llm,
        ),
        "faithfulness": Faithfulness(
            llm=llm,
        ),
        "answer_relevancy": AnswerRelevancy(
            llm=llm,
            embeddings=embeddings,
        ),
    }


def validate_score(value, metric_name):
    score = float(value)

    if not math.isfinite(score):
        raise ValueError(
            f"{metric_name} returned a non-finite score."
        )

    return score


async def score_question(item, metrics):
    question = item["question"]
    reference = item["reference"]
    response = item["response"]
    contexts = item["contexts"]

    print("  Evaluating context precision...")

    precision = await metrics["context_precision"].ascore(
        user_input=question,
        reference=reference,
        retrieved_contexts=contexts,
    )

    print("  Evaluating context recall...")

    recall = await metrics["context_recall"].ascore(
        user_input=question,
        reference=reference,
        retrieved_contexts=contexts,
    )

    print("  Evaluating faithfulness...")

    faithfulness = await metrics["faithfulness"].ascore(
        user_input=question,
        response=response,
        retrieved_contexts=contexts,
    )

    print("  Evaluating answer relevancy...")

    relevancy = await metrics["answer_relevancy"].ascore(
        user_input=question,
        response=response,
    )

    scores = {
        "context_precision": validate_score(
            precision.value,
            "context_precision",
        ),
        "context_recall": validate_score(
            recall.value,
            "context_recall",
        ),
        "faithfulness": validate_score(
            faithfulness.value,
            "faithfulness",
        ),
        "answer_relevancy": validate_score(
            relevancy.value,
            "answer_relevancy",
        ),
    }

    return {
        "id": item["id"],
        "category": item["category"],
        "question": question,
        "evaluator_model": LLM_MODEL,
        "embedding_model": EMBEDDING_MODEL,
        "scores": scores,
    }


def save_scores(result):
    RAGAS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    output_file = RAGAS_DIR / f"{result['id']}.json"
    temporary_file = output_file.with_suffix(".tmp")

    with temporary_file.open(
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            result,
            file,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )

    temporary_file.replace(output_file)

    error_file = ERRORS_DIR / f"{result['id']}.json"
    error_file.unlink(missing_ok=True)


def save_error(item, error):
    ERRORS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    error_record = {
        "id": item["id"],
        "category": item["category"],
        "error_type": type(error).__name__,
        "status": "failed",
    }

    output_file = ERRORS_DIR / f"{item['id']}.json"

    with output_file.open(
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            error_record,
            file,
            indent=2,
            ensure_ascii=False,
        )


def already_scored(item):
    output_file = RAGAS_DIR / f"{item['id']}.json"

    if not output_file.is_file():
        return False

    result = read_json(output_file)

    if result["id"] != item["id"]:
        raise ValueError("Saved question ID mismatch.")

    if result["question"] != item["question"]:
        raise ValueError("Saved question text mismatch.")

    if result["evaluator_model"] != LLM_MODEL:
        raise ValueError("Evaluator model mismatch.")

    if result["embedding_model"] != EMBEDDING_MODEL:
        raise ValueError("Embedding model mismatch.")

    for name in METRIC_NAMES:
        validate_score(
            result["scores"][name],
            name,
        )

    return True


def print_question_scores(result):
    print(f"\nScores for {result['id']}")

    for name, value in result["scores"].items():
        print(f"  {name}: {value:.4f}")


def print_average_scores(eligible):
    totals = {
        name: 0.0
        for name in METRIC_NAMES
    }

    completed = 0

    for item in eligible:
        if not already_scored(item):
            continue

        output_file = RAGAS_DIR / f"{item['id']}.json"

        result = read_json(output_file)

        for name in METRIC_NAMES:
            totals[name] += result["scores"][name]

        completed += 1

    print("\nRAGAS SCORE SUMMARY")
    print("=" * 45)

    print(f"Eligible questions: {len(eligible)}")
    print(f"Scored questions: {completed}")
    print(f"Remaining questions: {len(eligible) - completed}")

    if completed == 0:
        print("No scores available yet.")
        return

    print("\nAverage scores:")

    for name in METRIC_NAMES:
        average = totals[name] / completed

        print(f"  {name}: {average:.4f}")

    print("=" * 45)


async def run_evaluation(items):
    pending = [
        item
        for item in items
        if not already_scored(item)
    ]

    skipped = len(items) - len(pending)

    if not pending:
        print("\nAll selected questions already scored.")
        return

    load_dotenv(PROJECT_DIR / ".env")

    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError(
            "OPENAI_API_KEY is missing."
        )

    completed = 0
    failed = 0

    async with AsyncOpenAI() as client:
        metrics = create_metrics(client)

        for index, item in enumerate(pending, start=1):
            print(
                f"\n[{index}/{len(pending)}] "
                f"Evaluating {item['id']}"
            )

            try:
                result = await score_question(
                    item,
                    metrics,
                )

            except Exception as error:
                failed += 1

                save_error(item, error)

                print(
                    f"ERROR: {item['id']} - "
                    f"{type(error).__name__}"
                )

                print(
                    "Stopping to avoid repeated API charges."
                )

                raise

            save_scores(result)

            completed += 1

            print_question_scores(result)

    print("\nRAGAS EXECUTION SUMMARY")
    print("=" * 45)
    print(f"Selected: {len(items)}")
    print(f"Previously scored: {skipped}")
    print(f"Completed this run: {completed}")
    print(f"Failed this run: {failed}")


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate saved RAG responses with Ragas."
    )

    group = parser.add_mutually_exclusive_group()

    group.add_argument(
        "--question",
        type=str,
        help="Score one eligible question.",
    )

    group.add_argument(
        "--all",
        action="store_true",
        help="Score all eligible questions.",
    )

    group.add_argument(
        "--summary",
        action="store_true",
        help="Display saved Ragas scores.",
    )

    args = parser.parse_args()

    eligible = load_eligible_questions()

    print_dataset_summary(eligible)

    if args.summary:
        print_average_scores(eligible)
        return

    if args.all:
        asyncio.run(
            run_evaluation(eligible)
        )

        print_average_scores(eligible)
        return

    if args.question is not None:
        question_id = args.question.strip().upper()

        selected = next(
            (
                item
                for item in eligible
                if item["id"] == question_id
            ),
            None,
        )

        if selected is None:
            parser.error(
                f"{question_id} is not eligible for Ragas scoring."
            )

        asyncio.run(
            run_evaluation([selected])
        )

        return

    print("\nDry run complete.")
    print("No scoring API requests were made.")


if __name__ == "__main__":
    main()