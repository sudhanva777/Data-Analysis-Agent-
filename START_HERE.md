# Run the QA Data Analysis Agent on Windows

The application needs PostgreSQL for sign-in. The included archive contains no credentials, user files or installed packages. Extract it into a new folder. Keep your original folder and all its data intact. Read DATABASE_SETUP.md before using any database.

## First start

1. Install Python 3.12 with the Windows Python launcher and Node.js 22.12+ or 24 with npm.
2. Double-click setup.bat. It creates .venv, installs dependencies and creates a private .env with a new signing key on first use. The first run stops at the missing database setting. This is expected. The script never overwrites a pre-existing .env.
3. In the project root, edit .env privately. Set DATABASE_URL from the Neon Connect dialog for a disposable test branch. If the Neon hostname is unreachable, see DATABASE_SETUP.md for DNS checks and an explicit local PostgreSQL option. Leave COOKIE_SECURE=false only on local HTTP and leave frontend/.env absent. GROQ_API_KEY is optional for registration, login and built-in Pandas questions. It enables other questions that send dataset context to Groq.
4. Follow DATABASE_SETUP.md to check connectivity and apply the migrations on the approved test database. Run setup.bat again to verify the configuration. The installer and launcher do not apply migrations.
5. Double-click run.bat. It checks the database and ports, starts both services, waits for the API through Vite, and opens http://127.0.0.1:5173. Use the same hostname for all tabs.
6. Register, upload one of the examples below and ask a question. Sign out, sign back in and check your history. Double-click stop.bat when finished.

### Two local examples

Save this as sales.csv and ask “What is the total revenue?” The expected answer is 105500. Then ask “Generate a bar chart” and use the Chart tab to export a PDF.

```csv
Product,Quantity,Price
Laptop,2,50000
Mouse,5,500
Keyboard,3,1000
```

Create staff.xlsx with the following rows. Ask “What is the average salary in IT?” The expected answer is 55000. “Show department-wise salary comparison” compares department means.

| Department | Salary |
|---|---:|
| IT | 50000 |
| HR | 40000 |
| IT | 60000 |
| Sales | 45000 |

## Troubleshooting

If startup fails, inspect the displayed stage and the local .runtime folder. Keep logs private. Use http://127.0.0.1:8000/api/health for liveness and /api/ready for database readiness. A 503 at readiness requires a database check. A port warning means an existing service is listening. Stop only a service you own.

You can also run these commands manually from the extracted folder after setup and migration, in separate terminals.

```powershell
.\.venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

```powershell
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Use Ctrl+C to stop each manually started process. Windows script tests covered paths with spaces, guarded stop, and setup and startup failures. A fully connected launch remains outstanding.

## What is available offline

The server needs PostgreSQL to sign in. The example calculations run locally once authenticated. For other questions set a private Groq key and run `python check_groq.py` using the project interpreter. It sends a synthetic table and checks the median. Read [the data handling notes](docs/numbers_note.md) before using private datasets.

For local development use [registration](http://127.0.0.1:5173/register), [login](http://127.0.0.1:5173/login) and [dashboard](http://127.0.0.1:5173/dashboard). If another checkout owns port 8000, stop it from its own launcher before starting this copy. This launcher will not terminate it.
