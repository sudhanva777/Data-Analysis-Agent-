"""Opt-in live check using only an in-memory synthetic dataset."""
import os

import pandas as pd

from src.answer_composer import compose_answer
from src.code_generator import generate_code
from src.config import AnalysisUnavailable
from src.data_loader import build_schema_summary
from src.sandbox import run_code


def main():
    if not os.getenv("GROQ_API_KEY", "").strip():
        print("Groq check blocked. Set GROQ_API_KEY privately in the project .env or environment.")
        return 1
    df = pd.DataFrame({"Units": [4, 8, 15]})
    question = "What is the median of Units? Return the scalar median."
    try:
        # Explicitly exercise both model calls, bypassing the local question shortcuts.
        plan = generate_code(question, build_schema_summary(df))
        computed = run_code(plan["code"], df)
        if computed["error"] or not pd.api.types.is_scalar(computed["result"]) or computed["result"] != 8:
            print("Groq replied but the synthetic median check failed.")
            return 1
        compose_answer(question, plan, computed)
    except AnalysisUnavailable as exc:
        print(str(exc))
        return 1
    except Exception as exc:
        print(f"Groq check failed ({type(exc).__name__}). No provider content displayed.")
        return 1
    print("Groq code generation and explanation responded. Pandas verified the median of 8.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
