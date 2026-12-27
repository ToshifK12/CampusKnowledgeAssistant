from pathlib import Path


# Evaluation directory
EVALUATION_DIR = Path(__file__).resolve().parent

# Original evaluation dataset
QUESTIONS_FILE = EVALUATION_DIR / "eval_questions.json"

# Experiment configuration
EXPERIMENT_NAME = "top3"

# Original baseline results
BASELINE_DIR = EVALUATION_DIR / "results"

# Experiment results
RESULTS_DIR = BASELINE_DIR / EXPERIMENT_NAME

# Failed evaluations
FAILURES_DIR = RESULTS_DIR / "failures"

# Ragas evaluation scores
RAGAS_DIR = RESULTS_DIR / "ragas_metadata"

# Ragas grading errors
ERRORS_DIR = RAGAS_DIR / "errors"