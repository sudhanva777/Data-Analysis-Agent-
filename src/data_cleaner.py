import os
import tempfile
import time
from typing import Any, Dict, List
from uuid import uuid4

import pandas as pd

from src import sqlite_logging as db
from src.workspace import directory, member

OPERATIONS = frozenset({
    "trim_whitespace", "normalize_casing", "normalize_currencies", "normalize_percentages",
    "fix_date_formats", "convert_dtypes", "remove_duplicates", "remove_empty_columns",
    "remove_constant_columns", "handle_missing", "handle_outliers",
})


def _save_cleaned(df, dataset_name):
    """Publish complete files and preserve earlier copies, including concurrent saves."""
    if df.shape[1] == 0:
        raise ValueError("Cleaning would remove every column. Select fewer operations.")
    stem, ext = os.path.splitext(dataset_name)
    ext = ".xlsx" if ext.lower() in (".xls", ".xlsx") else ".csv"
    # Leave room for the workspace path on Windows hosts without long paths.
    budget = min(170, 258 - len(str(directory("data")))) if os.name == "nt" else 170
    if budget < 24:
        raise ValueError("The workspace path is too long. Move the project to a shorter path.")
    stem = stem.removesuffix("_cleaned")[:budget - len("_cleaned") - len(ext)]
    path = member("data", f"{stem}_cleaned{ext}")
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".clean-", suffix=ext, delete=False) as tmp:
        pass
    try:
        if ext == ".xlsx":
            # Uploaded text should remain literal even when it looks like a formula.
            with pd.ExcelWriter(tmp.name, engine="openpyxl") as writer:
                df.to_excel(writer, index=False)
                for row in writer.sheets["Sheet1"].iter_rows():
                    for cell in row:
                        if cell.data_type == "f":
                            cell.data_type = "s"
        else:
            df.to_csv(tmp.name, index=False)
        while True:
            try:
                # Both operations fail when the destination already exists.
                if os.name == "nt":
                    os.rename(tmp.name, path)
                else:
                    os.link(tmp.name, path)
                return path.name
            except FileExistsError:
                suffix = f"_cleaned_{uuid4().hex[:8]}{ext}"
                path = member("data", stem[:budget - len(suffix)] + suffix)
    finally:
        if os.path.exists(tmp.name):
            os.unlink(tmp.name)


def generate_cleaning_code(operations: List[str], df: pd.DataFrame) -> str:
    """Generate safe, clean pandas code lines for specified cleaning operations."""
    lines: List[str] = [
        "cleaned_df = df.copy()",
    ]

    ops_set = set(operations)

    if "trim_whitespace" in ops_set:
        lines.append("# Trim leading and trailing whitespace in string columns")
        lines.append("for col in cleaned_df.select_dtypes(include=['object', 'string']).columns:")
        lines.append("    cleaned_df[col] = cleaned_df[col].apply(lambda x: x.strip() if isinstance(x, str) else x)")

    if "normalize_casing" in ops_set:
        lines.append("# Normalize categorical text casing (title case for low-cardinality text)")
        lines.append("for col in cleaned_df.select_dtypes(include=['object', 'string']).columns:")
        lines.append("    if cleaned_df[col].nunique(dropna=True) < 50:")
        lines.append("        cleaned_df[col] = cleaned_df[col].apply(lambda x: x.title() if isinstance(x, str) else x)")

    if "normalize_currencies" in ops_set:
        lines.append("# Strip currency symbols and parse float")
        lines.append("for col in cleaned_df.select_dtypes(include=['object', 'string']).columns:")
        lines.append("    s_str = cleaned_df[col].astype(str)")
        lines.append("    if s_str.str.contains(r'[$€£¥₹]', regex=True).any():")
        lines.append("        cleaned = s_str.str.replace(r'[$€£¥₹,]', '', regex=True)")
        lines.append("        num = pd.to_numeric(cleaned, errors='coerce')")
        lines.append("        if num.notnull().sum() == cleaned_df[col].notna().sum():")
        lines.append("            cleaned_df[col] = num")

    if "normalize_percentages" in ops_set:
        lines.append("# Strip % symbols and convert to float")
        lines.append("for col in cleaned_df.select_dtypes(include=['object', 'string']).columns:")
        lines.append("    s_str = cleaned_df[col].astype(str)")
        lines.append("    if s_str.str.contains(r'%').any():")
        lines.append("        cleaned = s_str.str.replace(r'[%,]', '', regex=True)")
        lines.append("        num = pd.to_numeric(cleaned, errors='coerce')")
        lines.append("        if num.notnull().sum() == cleaned_df[col].notna().sum():")
        lines.append("            cleaned_df[col] = num")

    if "fix_date_formats" in ops_set or "convert_dtypes" in ops_set:
        lines.append("# Parse dates and numeric dtypes stored as text")
        lines.append("for col in cleaned_df.select_dtypes(include=['object', 'string']).columns:")
        lines.append("    if 'date' in str(col).lower() or 'time' in str(col).lower():")
        lines.append("        parsed = pd.to_datetime(cleaned_df[col], format='mixed', errors='coerce')")
        if "convert_dtypes" in ops_set:
            lines.append("    else:")
            lines.append("        parsed = pd.to_numeric(cleaned_df[col], errors='coerce')")
        else:
            lines.append("    else:")
            lines.append("        continue")
        lines.append("    if parsed.notna().sum() == cleaned_df[col].notna().sum():")
        lines.append("        cleaned_df[col] = parsed")

    if "remove_duplicates" in ops_set:
        lines.append("# Remove duplicate rows")
        lines.append("cleaned_df = cleaned_df.drop_duplicates()")

    if "remove_empty_columns" in ops_set:
        lines.append("# Remove empty (100% null) columns")
        lines.append("cleaned_df = cleaned_df.dropna(how='all', axis=1)")

    if "remove_constant_columns" in ops_set:
        lines.append("# Remove constant columns")
        lines.append("constant_cols = [c for c in cleaned_df.columns if cleaned_df[c].nunique(dropna=True) <= 1 and cleaned_df[c].isnull().sum() < len(cleaned_df)]")
        lines.append("cleaned_df = cleaned_df.drop(columns=constant_cols)")

    if "handle_missing" in ops_set:
        lines.append("# Fill missing values (median for numeric, mode for text)")
        lines.append("for col in cleaned_df.columns:")
        lines.append("    if cleaned_df[col].isnull().sum() > 0:")
        lines.append("        if pd.api.types.is_numeric_dtype(cleaned_df[col]):")
        lines.append("            cleaned_df[col] = cleaned_df[col].fillna(cleaned_df[col].median())")
        lines.append("        elif pd.api.types.is_object_dtype(cleaned_df[col]) or pd.api.types.is_string_dtype(cleaned_df[col]):")
        lines.append("            mode_val = cleaned_df[col].mode()")
        lines.append("            if not mode_val.empty:")
        lines.append("                cleaned_df[col] = cleaned_df[col].fillna(mode_val.iloc[0])")

    if "handle_outliers" in ops_set:
        lines.append("# Clip numeric outliers to IQR bounds")
        lines.append("for col in cleaned_df.select_dtypes(include=[np.number]).columns:")
        lines.append("    q25, q75 = cleaned_df[col].quantile(0.25), cleaned_df[col].quantile(0.75)")
        lines.append("    iqr = q75 - q25")
        lines.append("    if iqr > 0:")
        lines.append("        lower_b = q25 - 1.5 * iqr")
        lines.append("        upper_b = q75 + 1.5 * iqr")
        lines.append("        cleaned_df[col] = cleaned_df[col].clip(lower=lower_b, upper=upper_b)")

    lines.append("result = cleaned_df")
    return "\n".join(lines)


def clean_dataset(
    df: pd.DataFrame,
    dataset_name: str,
    operations: List[str],
    save_cleaned: bool = True,
) -> Dict[str, Any]:
    """Execute cleaning operations from the fixed operation list, write output, and log audit trail."""
    start_time = time.perf_counter()
    initial_rows = len(df)
    initial_cols = len(df.columns)
    initial_nulls = int(df.isnull().sum().sum())

    if not operations:
        operations = [
            "trim_whitespace",
            "normalize_casing",
            "normalize_currencies",
            "normalize_percentages",
            "fix_date_formats",
            "remove_duplicates",
            "remove_empty_columns",
            "remove_constant_columns",
            "handle_missing",
        ]

    if set(operations) - OPERATIONS:
        raise ValueError("Unsupported cleaning operation.")
    code = generate_cleaning_code(operations, df)

    # Run fixed operations locally. The generated code is explanatory text only.
    cleaned_df = df.copy()
    for col in cleaned_df.select_dtypes(include=["object", "string"]).columns:
        series = cleaned_df[col]
        if "trim_whitespace" in operations:
            series = series.map(lambda x: x.strip() if isinstance(x, str) else x)
        if "normalize_casing" in operations and series.nunique() < 50:
            series = series.map(lambda x: x.title() if isinstance(x, str) else x)
        for op, symbols in (("normalize_currencies", "$€£¥₹"), ("normalize_percentages", "%")):
            text = series.astype("string")
            if op in operations and text.str.contains(f"[{symbols}]").any():
                nums = pd.to_numeric(text.str.replace(f"[{symbols},]", "", regex=True), errors="coerce")
                if nums.notna().sum() == series.notna().sum():
                    series = nums
        if {"fix_date_formats", "convert_dtypes"}.intersection(operations) and any(x in str(col).lower() for x in ("date", "time")):
            parsed = pd.to_datetime(series, format="mixed", errors="coerce")
            if parsed.notna().sum() == series.notna().sum():
                series = parsed
        elif "convert_dtypes" in operations:
            parsed = pd.to_numeric(series, errors="coerce")
            if parsed.notna().sum() == series.notna().sum():
                series = parsed
        cleaned_df[col] = series
    if "remove_duplicates" in operations:
        cleaned_df = cleaned_df.drop_duplicates().copy()
    if "remove_empty_columns" in operations:
        cleaned_df = cleaned_df.dropna(axis=1, how="all")
    if "remove_constant_columns" in operations:
        cleaned_df = cleaned_df.loc[:, cleaned_df.nunique() != 1].copy()
    for col in cleaned_df:
        s = cleaned_df[col]
        numeric = pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)
        if "handle_missing" in operations and s.isna().any() and s.notna().any():
            s = s.astype(float).fillna(s.median()) if numeric else s.fillna(s.mode().iloc[0])
        if numeric and "handle_outliers" in operations and s.notna().any():
            lo, hi = s.quantile([.25, .75])
            if hi > lo:
                s = s.astype(float).clip(lo - 1.5 * (hi-lo), hi + 1.5 * (hi-lo))
        cleaned_df[col] = s

    final_rows = len(cleaned_df)
    final_cols = len(cleaned_df.columns)
    final_nulls = int(cleaned_df.isnull().sum().sum())

    modifications: List[str] = []
    if final_rows != initial_rows:
        modifications.append(f"Removed {initial_rows - final_rows} duplicate or empty rows.")
    if final_cols != initial_cols:
        modifications.append(f"Removed {initial_cols - final_cols} empty or constant columns.")
    if final_nulls != initial_nulls:
        modifications.append(f"Imputed/cleaned {initial_nulls - final_nulls} null cells.")

    cleaned_dataset_id = _save_cleaned(cleaned_df, dataset_name) if save_cleaned else dataset_name

    latency_ms = (time.perf_counter() - start_time) * 1000

    # Log audit entry in SQLite DB
    try:
        db.log_interaction(
            dataset_name=dataset_name,
            question=f"[USER APPROVED CLEANING] Operations: {', '.join(operations)}",
            generated_code=code,
            result_summary=f"Cleaned {dataset_name}. Rows: {initial_rows}->{final_rows}, Nulls: {initial_nulls}->{final_nulls}",
            chart_path=None,
            answer=f"Dataset cleaned successfully as {cleaned_dataset_id}.",
            status="success",
            error_message=None,
            latency_ms=latency_ms,
        )
    except Exception:
        pass

    return {
        "status": "success",
        "message": "Dataset cleaned successfully.",
        "original_dataset_id": dataset_name,
        "cleaned_dataset_id": cleaned_dataset_id,
        "operations_applied": operations,
        "generated_code": code,
        "modifications": modifications,
        "stats_before": {"rows": initial_rows, "columns": initial_cols, "nulls": initial_nulls},
        "stats_after": {"rows": final_rows, "columns": final_cols, "nulls": final_nulls},
        "latency_ms": round(latency_ms, 2),
    }
