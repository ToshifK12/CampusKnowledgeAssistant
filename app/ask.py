from app.answer import generate_answer, unknown_answer
from app.hybrid_search import hybrid_search
from app.reranker import rerank
from app.policy_versions import add_policy_history


MIN_RELEVANCE_SCORE = 0.01
CANDIDATE_LIMIT = 20
SELECTED_LIMIT = 5


def ask_question(question, *, role):
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Question must be a nonempty string.")

    question = question.strip()

    candidates = hybrid_search(
        question,
        limit=CANDIDATE_LIMIT,
        candidate_limit=CANDIDATE_LIMIT,
        role = role,
    )

    if not candidates:
        return unknown_answer()

    selected = rerank(
        question,
        candidates,
        limit=SELECTED_LIMIT,
    )

    if not selected:
        return unknown_answer()

    best_score = selected[0]["rerank_score"]

    if best_score < MIN_RELEVANCE_SCORE:
        return unknown_answer()

    sources = add_policy_history(question, selected, role=role)
    return generate_answer(question, sources)