from langfuse import get_client

from app.answer import generate_answer, unknown_answer
from app.hybrid_search import hybrid_search
from app.reranker import rerank
from app.policy_versions import add_policy_history


langfuse = get_client()


MIN_RELEVANCE_SCORE = 0.01
CANDIDATE_LIMIT = 20
SELECTED_LIMIT = 5


def ask_question(question, *, role):
    with langfuse.start_as_current_observation(
        as_type="span",
        name="ask-question",
    ):
        if not isinstance(question, str) or not question.strip():
            raise ValueError("Question must be a nonempty string.")

        question = question.strip()

        # Step 1: Hybrid search
        with langfuse.start_as_current_observation(
            as_type="span",
            name="hybrid-search",
        ):
            candidates = hybrid_search(
                question,
                limit=CANDIDATE_LIMIT,
                candidate_limit=CANDIDATE_LIMIT,
                role=role,
            )

        if not candidates:
            return unknown_answer()

        # Step 2: Reranking
        with langfuse.start_as_current_observation(
            as_type="span",
            name="rerank",
        ):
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

        # Step 3: Policy history
        with langfuse.start_as_current_observation(
            as_type="span",
            name="policy-history",
        ):
            sources = add_policy_history(
                question,
                selected,
                role=role,
            )

        # Step 4: Answer generation
        with langfuse.start_as_current_observation(
            as_type="span",
            name="generate-answer",
        ):
            return generate_answer(question, sources)