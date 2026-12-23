"""Common questions computed directly on the selected file, including offline."""
import re
import pandas as pd
from src.sandbox import render_bar


def local_analysis(question, df):
    q = " ".join(question.casefold().split()).rstrip("?.!")
    cols = {str(c).casefold(): c for c in df}
    if len(cols) != len(df.columns):
        return None  # Case-insensitive matching would select an arbitrary column.
    q = re.sub(r" (?:across|for) all (?:records|rows)$", "", q)
    if q.endswith(" amount") and not any(col.endswith(" amount") for col in cols):
        q = q.removesuffix(" amount")
    numeric = list(df.select_dtypes("number"))
    categories = [c for c in df if c not in numeric]
    plot = bool(re.search(r"\b(chart|bar|graph|plot|comparison|compare)\b", q))
    def mentioned(columns):
        return next((c for c in sorted(columns, key=lambda k: -len(str(k)))
                     if re.search(r"\b" + re.escape(str(c).casefold()) + r"\b", q)), None)
    metric = mentioned(numeric)
    category = mentioned(categories)
    if re.fullmatch(r"(?:identify|show|count|find|list|how many) (?:the )?(?:missing values|nulls)(?: per column)?", q):
        table = df.isna().sum().rename_axis("Column").reset_index(name="Missing")
        answer = f"{int(table['Missing'].sum())} missing values."
        code = "result = df.isna().sum()"
    elif re.fullmatch(r"(?:what is |show |calculate )?(?:the )?(?:total |sum of )revenue(?: across all records)?|(?:which |what )?product (?:has |with )(?:the )?highest revenue|(?:generate |show )?(?:a )?(?:bar chart|chart|plot)(?: of revenue by product)?", q) and (
            "revenue" in cols or {"quantity","price"} <= cols.keys()):
        expr = f"df[{cols['revenue']!r}]" if "revenue" in cols else f"df[{cols['quantity']!r}] * df[{cols['price']!r}]"
        if "revenue" in cols:
            sales = pd.to_numeric(df[cols["revenue"]], errors="raise")
        else:
            sales = pd.to_numeric(df[cols["quantity"]], errors="raise") * pd.to_numeric(df[cols["price"]], errors="raise")
        if not ("highest" in q or plot):
            total = sales.sum(min_count=1)
            if pd.isna(total):
                raise ValueError("No numeric values")
            table = pd.DataFrame({"Revenue": [total]})
            answer = f"Total revenue is {total}."
            code = f"result = ({expr}).sum(min_count=1)"
        else:
            if "product" in q and "product" not in cols:
                return None
            key = cols.get("product", category or next(iter(categories), None))
            if key is None or sales.dropna().empty:
                return None
            table = sales.groupby(df[key]).sum(min_count=1).dropna().sort_values(ascending=False).reset_index(name="Revenue")
            if table.empty:
                return None
            code = f"result = ({expr}).groupby(df[{key!r}]).sum(min_count=1).dropna().sort_values(ascending=False)"
            if "highest" in q:
                table = table[table.Revenue == table.Revenue.max()]
                code += "\nresult = result[result == result.max()]"
                answer = f"Highest revenue: {', '.join(map(str, table[key]))} ({table.Revenue.iloc[0]})."
            else:
                answer = f"Revenue by {key}."
    elif metric is not None and (match := re.fullmatch(
        r"(?:what is |calculate |show )?(?:the )?(average|mean|total|sum of|maximum|minimum) "
        + re.escape(str(metric).casefold()) + r"(?: (?:in|for) (.+))?", q
    )):
        operation = {"average": "mean", "mean": "mean", "total": "sum", "sum of": "sum",
                     "maximum": "max", "minimum": "min"}[match[1]]
        series = df[metric]
        expr = f"df[{metric!r}]"
        if match[2]:
            matches = [k for k in categories if df[k].astype("string").str.strip().str.casefold().eq(match[2]).any()]
            if len(matches) != 1:
                return None
            key = matches[0]
            series = series[df[key].astype("string").str.strip().str.casefold().eq(match[2])]
            expr += f"[df[{key!r}].astype('string').str.strip().str.casefold() == {match[2]!r}]"
        if not series.notna().any():
            return None
        value = getattr(series, operation)()
        table = pd.DataFrame({str(metric): [value]})
        code = f"result = {expr}.{operation}()"
        answer = f"{operation.title()} {metric}: {value}."
    elif plot and numeric and categories:
        generic = re.fullmatch(r"(?:generate |show )?(?:a )?(?:bar chart|chart|plot)", q)
        if not generic and (metric is None or category is None):
            return None
        if generic and (len(numeric) != 1 or len(categories) != 1):
            return None
        metric = metric if metric is not None else numeric[0]
        key = category or categories[0]
        if not generic:
            group, value = re.escape(str(key).casefold()), re.escape(str(metric).casefold())
            if not re.fullmatch(
                rf"(?:show |generate )?(?:a )?(?:{group}(?:[- ]wise)? {value} comparison|"
                rf"(?:compare |bar chart of |chart of |plot ){value} by {group})", q
            ):
                return None
        table = df.groupby(key)[metric].mean().reset_index()
        code = f"result = df.groupby({key!r})[{metric!r}].mean()"
        answer = f"Mean {metric} by {key}."
    else:
        return None
    table = table.head(1000)
    return dict(result=table, raw_result=table, code=code, answer=answer,
                chart_path=render_bar(table) if plot else None,
                analysis_plan={"enabled":True,"intent":"local_pandas","plan_summary":"Computed directly on this file."})
