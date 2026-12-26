import json
from pathlib import Path


EVALUATION_DIR = Path(__file__).resolve().parent
QUESTIONS_FILE = EVALUATION_DIR / "eval_questions.json"
RESULTS_DIR = EVALUATION_DIR / "results"
FAILURES_DIR = RESULTS_DIR / "failures"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_outcome(item):
    qid = item["id"]

    result = RESULTS_DIR / f"{qid}.json"
    failure = FAILURES_DIR / f"{qid}.json"

    if result.is_file() == failure.is_file():
        raise ValueError(
            f"{qid}: Expected exactly one result or failure."
        )

    failed = failure.is_file()

    data = read_json(failure if failed else result)

    for key in ("id", "question", "category"):
        if data[key] != item[key]:
            raise ValueError(
                f"{qid}: Mismatched {key}."
            )

    if failed:
        if data["status"] != "failed" or not data["error_type"]:
            raise ValueError(
                f"{qid}: Invalid failure record."
            )

    elif data["role"] != item["role"]:
        raise ValueError(
            f"{qid}: Role mismatch."
        )

    return data, failed


def citations_match(item, result):
    expected = {
        (
            item["expected_document"],
            item["expected_page"],
        )
    }

    if item["category"] == "policy_conflict":
        expected.add(
            (
                item["expected_historical_document"],
                item["expected_historical_page"],
            )
        )

    actual = {
        (
            citation["title"],
            citation["page"],
        )
        for citation in result["citations"]
    }

    return (
        result["found"] is True
        and expected.issubset(actual)
    )


def correct_refusal(result):
    return (
        result["found"] is False
        and result["generated_answer"].strip() == "I don't know."
        and result["citations"] == []
    )


def show_rate(label, count, total):
    rate = f"{count / total:.2%}" if total else "N/A"

    print(f"{label}: {count}/{total} ({rate})")


def main():
    questions = read_json(QUESTIONS_FILE)

    expected_ids = {
        f"Q{i:02d}" for i in range(1, 51)
    }

    if (
        len(questions) != 50
        or {q["id"] for q in questions} != expected_ids
    ):
        raise ValueError(
            "Expected Q01 through Q50 exactly once."
        )

    total = len(questions)

    answerable = sum(
        q["expected_found"] for q in questions
    )

    refusals = total - answerable

    matches = 0
    correct = 0

    failures = {}
    citation_misses = []
    refusal_misses = []

    for item in questions:
        qid = item["id"]

        data, failed = load_outcome(item)

        if failed:
            failures[qid] = data["error_type"]
            continue

        if item["expected_found"]:
            if citations_match(item, data):
                matches += 1
            else:
                citation_misses.append(qid)

        elif correct_refusal(data):
            correct += 1

        else:
            refusal_misses.append(qid)

    generation_errors = list(
        failures.values()
    ).count("AnswerGenerationError")

    print("BASELINE METRICS")

    show_rate(
        "Execution completion",
        total - len(failures),
        total,
    )

    show_rate(
        "Expected citation match",
        matches,
        answerable,
    )

    show_rate(
        "Strict correct refusal",
        correct,
        refusals,
    )

    show_rate(
        "Generation failure",
        generation_errors,
        total,
    )

    print(
        "\nCompleted questions missing citations:",
        citation_misses,
    )

    print(
        "Completed questions failing refusal check:",
        refusal_misses,
    )

    print("Recorded failures:", failures)


if __name__ == "__main__":
    main()