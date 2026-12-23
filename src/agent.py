import pandas as pd

from src.code_generator import generate_code
from src.local_analysis import local_analysis
from src.sandbox import render_bar, run_code
from src.answer_composer import compose_answer
from src.analysis_planner import create_analysis_plan

MAX_QUESTION_LENGTH = 2000


def wrap_scalar_as_table(result):
    """Ensure result is always a pandas DataFrame or Series for guaranteed tabular rendering."""
    if isinstance(result, (pd.DataFrame, pd.Series)):
        return result
    if pd.api.types.is_list_like(result) and not isinstance(result, (str, bytes, dict)):
        return pd.Series(list(result))
    if result is None:
        return pd.DataFrame({"Result": ["None"]})
    return pd.DataFrame({"Computed Value": [result]})


def answer_question(question: str, df: pd.DataFrame, schema_summary: str) -> dict:
    """Orchestrate the full pipeline with input validation, planning, code generation, execution, and composition."""
    if len(question) > MAX_QUESTION_LENGTH:
        raise ValueError(
            f"Question length ({len(question)} chars) exceeds maximum limit of {MAX_QUESTION_LENGTH} characters."
        )

    direct = local_analysis(question, df)
    if direct is not None:
        return direct

    analysis_plan = create_analysis_plan(question, schema_summary, df)
    reason = None
    for _ in range(2):
        try:
            plan = generate_code(question, schema_summary, retry_error=reason)
            exec_result = run_code(plan["code"], df)
            if exec_result["error"] or exec_result["result"] is None:
                raise ValueError("Unsupported computation")
            break
        except ValueError:
            reason = "Use only supported table operations and assign result."
    else:
        raise RuntimeError("Unsupported analysis")
    chart_path = exec_result.get("chart_path")
    if not chart_path and plan.get("needs_chart"):
        chart_path = render_bar(exec_result["result"])
    try:
        final_answer = compose_answer(question, plan, exec_result)
    except Exception:
        final_answer = "See the computed result below."
    tabular_result = wrap_scalar_as_table(exec_result["result"])

    return {
        "answer": final_answer,
        "code": plan["code"],
        "result": tabular_result,
        "raw_result": exec_result["result"],
        "chart_path": chart_path,
        "analysis_plan": analysis_plan,
    }
