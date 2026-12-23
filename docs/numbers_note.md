# How analysis works

## Check a result

Use the two synthetic datasets in [START_HERE.md](../START_HERE.md). The application can answer these questions with Groq disabled.

| Question | Computation | Expected result |
|---|---|---|
| What is the total revenue? | Sum each row's quantity times its unit price | 100000 + 2500 + 3000 = 105500 |
| Which product has the highest revenue? | Sum revenue per product and retain all ties at the maximum | Laptop, 100000 |
| What is the average salary in IT? | Filter department names case-insensitively, then average salaries | (50000 + 60000) / 2 = 55000 |
| Show department-wise salary comparison. | Average salaries per department | HR 40000, IT 55000, Sales 45000 |
| Identify missing values. | Count missing cells per column | Zero for the two complete examples |

If a Revenue column is present, the built-in calculation uses it directly. Pandas normally excludes missing values from sums and means. Check missing values, currency units, column types and duplicate rows before drawing conclusions. A mean of recorded salaries can change when you fill missing values.

## Local computation and data sent to Groq

Uploads, profiling, data quality, cleaning, automatic insights, PDF generation and the built-in questions in `src/local_analysis.py` run on the application server. Cleaning creates a separate file. CSV input uses UTF-8 with a Latin-1 fallback. XLSX and XLS input uses the first sheet, read by openpyxl and xlrd respectively.

**A question outside the built-in patterns can send actual data values to Groq.** Only enable this integration with datasets you are authorized to share. Leave `GROQ_API_KEY` empty in the server environment for local-only analysis. The application returns an error for questions that need Groq when the key is missing.

1. The API prepares a summary of roughly 6000 characters. It can include the filename, column names and types, statistics, categories, missing counts, correlations and a sample of the first three rows. Optional planning uses the first 2000 characters of that summary.
2. Groq receives the question and summary and proposes operations. If the response is invalid or the operations are unsupported, the agent can request one correction.
3. The server computes a result on the selected file. To explain it, Groq receives the question, a short description of the proposed analysis and a sample of the computed result, up to 50 rows and 8000 characters. If this last call fails, the table remains available.

The proposed operation and the explanation can both be wrong. Check the returned table, selected columns, filters and calculation before relying on the answer. The optional command `python check_groq.py` sends a synthetic three-row dataset through both model calls and checks that the computed median is 8. It requires a configured key and may consume API credits. See [TEST_RESULTS.md](../TEST_RESULTS.md) for actual verification status.

## Execution and display limits

The interpreter in `src/sandbox.py` parses assignments and evaluates only approved table operations on a copy of the DataFrame. It rejects imports, loops, reflection and arbitrary calls. The server chooses all chart paths and ignores model-supplied save paths. Model output is never passed to Python's `exec` or `eval`.

The interpreter limits expressions to 4096 characters and 128 syntax nodes. It checks elapsed time between operations and after calculation. A single expensive Pandas operation can exceed the 10-second budget. The interpreter runs in the application process, so deployments should also set worker and memory limits.

Returned tables are capped at 1000 rows. The generated bar-chart image uses at most 25 rows. Browser charts can show up to 30 rows for standard comparisons. PDF tables show at most 50 rows. Check the underlying file if a chart or table only shows a subset.

## History and privacy

The API takes the account UUID from the verified session. That UUID selects the file, cache, output and SQLite history directories. Access to `/outputs/{filename}` requires authentication. Older unassigned files stay separate from these account directories.

History stores questions, answers, generated operations, summaries and chart references. New successful queries also save table, chart and plan data up to 64 KiB per entry. Oversized entries omit the table first. Older entries may have only a summary and link. Removing an uploaded dataset preserves earlier history and charts. Protect the data, logs and outputs volumes as private user data and keep them out of source archives.
