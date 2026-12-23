import json

from src.config import client, completion, MODEL_NAME
from src.prompts import CODE_GEN_SYSTEM_PROMPT


def generate_code(
    question: str, schema_summary: str, retry_error: str | None = None
) -> dict:
    """Call Groq to translate a natural-language question into pandas code.

    Returns a dict with keys: reasoning, code, needs_chart.
    """
    user_message = f"Dataset schema:\n{schema_summary}\n\nQuestion: {question}"

    if retry_error:
        user_message += (
            f"\n\nPrevious attempt errored with:\n{retry_error}\n"
            "Fix the root cause and try again."
        )

    response = completion(
        client,
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": CODE_GEN_SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ],
        response_format={"type": "json_object"},
        temperature=0,
    )

    raw = response.choices[0].message.content
    try:
        plan = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as e:
        raise ValueError("Invalid AI response") from e

    if not (isinstance(plan, dict) and isinstance(plan.get("reasoning"), str)
            and isinstance(plan.get("code"), str) and plan["code"].strip()
            and isinstance(plan.get("needs_chart"), bool)):
        raise ValueError("Incomplete AI response")

    return plan
