"""Interpret a limited subset of Pandas expressions. Never execute model Python."""
import ast
import operator
import time
from uuid import uuid4
from threading import Lock
import pandas as pd
from pandas.core.groupby import DataFrameGroupBy, SeriesGroupBy
from matplotlib.figure import Figure
from src.workspace import member

_METHODS = set("sum mean median min max std var count nunique size head tail groupby sort_values reset_index value_counts isna isnull dropna drop_duplicates copy round idxmax idxmin describe sort_index nlargest nsmallest".split())
_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_CMP = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.Gt: operator.gt,
        ast.LtE: operator.le, ast.GtE: operator.ge}
_CHART = Lock()


def render_bar(table):
    grouped = isinstance(table, pd.DataFrame) and any(name is not None for name in table.index.names)
    data = table.reset_index() if isinstance(table, pd.Series) or grouped else table
    if not isinstance(data, pd.DataFrame) or len(data.columns) < 2 or data.empty:
        return None
    label, value = data.columns[0], data.columns[1]
    if not pd.api.types.is_numeric_dtype(data[value]):
        return None
    path = member("outputs", f"chart_{uuid4().hex}.png")
    path.parent.mkdir(exist_ok=True, parents=True)
    with _CHART:
        fig = Figure(figsize=(8, 5), layout="constrained")
        ax = fig.subplots()
        sample = data.head(25)
        ax.bar(range(len(sample)), sample[value].fillna(0), color="#2563eb")
        ax.set_xticks(range(len(sample)), [str(x)[:32] for x in sample[label]],
                      rotation=35, ha="right", parse_math=False, usetex=False)
        ax.set_ylabel(str(value)[:50], parse_math=False, usetex=False)
        fig.savefig(path, format="png")
    return str(path)


def parse(code):
    if not isinstance(code, str) or len(code) > 4096:
        raise ValueError("Invalid analysis expression")
    try:
        tree = ast.parse(code)
    except (SyntaxError, RecursionError) as exc:
        raise ValueError("Invalid analysis syntax") from exc
    nodes = list(ast.walk(tree))
    if len(nodes) > 128:
        raise ValueError("Analysis expression too large")
    for node in nodes:
        if not isinstance(node, (ast.Module, ast.Assign, ast.Name, ast.Store, ast.Load, ast.Expr,
                                 ast.Constant, ast.Subscript, ast.List, ast.Call, ast.keyword, ast.Attribute,
                                 ast.BinOp, ast.Compare, *_BIN, *_CMP)):
            raise ValueError("Unsupported operation")
        if isinstance(node, ast.Name) and node.id.startswith("_"):
            raise ValueError("Invalid name")
        if isinstance(node, ast.Attribute) and node.attr not in _METHODS | {"plot", "savefig"}:
            raise ValueError("Invalid operation")
        if isinstance(node, ast.Call) and not isinstance(node.func, ast.Attribute):
            raise ValueError("Only table operations are supported")
        if isinstance(node, ast.Call) and node.func.attr == "value_counts" and node.args:
            # Keep bin allocation out of model control, including positional options.
            raise ValueError("Use named options for value_counts")
        if isinstance(node, ast.List):
            if len(node.elts) > 32 or any(not isinstance(v, ast.Constant) for v in node.elts):
                raise ValueError("Expected a short list of literals")
        if isinstance(node, ast.Constant) and type(node.value) not in (str, int, float, bool, type(None)):
            raise ValueError("Invalid literal")
    return tree


def validate_code(code):
    parse(code)


def run_code(code, df, timeout_sec=10.0):
    started = time.monotonic()
    # Reject loops up front instead of leaving a timed-out worker running.
    if isinstance(code, str) and any(line.lstrip().startswith("while ") for line in code.splitlines()):
        return {"result": None, "error": "Execution timed out: unbounded loops refused", "chart_path": None}
    tree = parse(code)
    env = {"df": df.copy()}
    chart = False

    def check_alignment(a, b):
        # A many-to-many index alignment can expand a tiny expression quadratically.
        if isinstance(a, pd.Series) and isinstance(b, pd.Series) and not a.index.equals(b.index):
            raise ValueError("Mismatched indexes")

    def read(n):
        if time.monotonic() - started > timeout_sec:
            raise ValueError("Analysis timed out")
        if isinstance(n, ast.Name):
            return env[n.id]
        if isinstance(n, ast.Constant) and type(n.value) in (str, int, float, bool, type(None)):
            return n.value
        if isinstance(n, ast.List):
            return [ast.literal_eval(item) for item in n.elts]
        if isinstance(n, ast.Subscript):
            value, col = read(n.value), read(n.slice)
            if not isinstance(value, (pd.DataFrame, pd.Series, DataFrameGroupBy)):
                raise ValueError("Expected tabular data")
            if isinstance(col, list) and len(set(col)) != len(col):
                raise ValueError("Repeated selectors are unsupported")
            if isinstance(col, pd.Series):
                if not pd.api.types.is_bool_dtype(col) or not value.index.equals(col.index):
                    raise ValueError("Expected an aligned filter")
            elif not isinstance(col, (str, int, list)):
                raise ValueError("Unsupported selector")
            return value[col]
        if isinstance(n, ast.Compare) and len(n.ops) == 1:
            return _CMP[type(n.ops[0])](read(n.left), read(n.comparators[0]))
        if isinstance(n, ast.BinOp):
            a, b = read(n.left), read(n.right)
            check_alignment(a, b)
            for x in (a, b):
                if not (isinstance(x, pd.Series) and pd.api.types.is_numeric_dtype(x) or
                        type(x) in (int, float) and abs(x) <= 1e15):
                    raise ValueError("Numeric columns required")
            return _BIN[type(n.op)](a, b)
        if isinstance(n, ast.Call):
            obj, method = read(n.func.value), n.func.attr
            if not isinstance(obj, (pd.Series, pd.DataFrame, SeriesGroupBy, DataFrameGroupBy)) or method not in _METHODS:
                raise ValueError("Unsupported table operation")
            args = [ast.literal_eval(x) for x in n.args]
            kwargs = {k.arg: ast.literal_eval(k.value) for k in n.keywords}
            if set(kwargs) - {"ascending", "by", "name", "drop", "dropna", "numeric_only", "as_index", "axis", "n", "subset"}:
                raise ValueError("Unsupported option")
            if method == "round" and args and (type(args[0]) != int or abs(args[0]) > 15):
                raise ValueError("Unsupported precision")
            # Only resolve known methods on the type. Never look up arbitrary object attributes.
            return getattr(type(obj), method)(obj, *args, **kwargs)
        raise ValueError("Unsupported analysis expression")

    try:
        for stmt in tree.body:
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call) and stmt.value.func.attr in ("plot", "savefig"):
                chart = True
                continue
            if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
                raise ValueError("Expected assignment")
            target = stmt.targets[0]
            if isinstance(target, ast.Name):
                if target.id == "chart_path":
                    continue
                if not any(isinstance(node, ast.Name) and node.id in env for node in ast.walk(stmt.value)):
                    raise ValueError("Analysis must use the selected dataset")
                env[target.id] = read(stmt.value)
            elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) and target.value.id == "df":
                column = ast.literal_eval(target.slice)
                if not isinstance(column, str):
                    raise ValueError("Expected a single column name")
                env["df"][column] = read(stmt.value)
            else:
                raise ValueError("Unsupported assignment")
        result = env.get("result")
        if isinstance(result, (pd.Series, pd.DataFrame)):
            if isinstance(result, pd.DataFrame) and result.columns.has_duplicates:
                raise ValueError("Duplicate output names")
            result = result.head(1000)
        elif not pd.api.types.is_scalar(result):
            raise ValueError("Invalid output")
        if time.monotonic() - started > timeout_sec:
            raise ValueError("Analysis timed out")
        return {"result": result, "chart_path": render_bar(result) if chart else None, "error": None}
    except Exception as exc:
        return {"result": None, "chart_path": None, "error": str(exc)[:180]}
