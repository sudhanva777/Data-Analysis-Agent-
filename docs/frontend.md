# QA Data Analysis Agent frontend

## Start locally

Complete [Windows setup](../START_HERE.md) and verify [PostgreSQL readiness](../DATABASE_SETUP.md) first. Use run.bat for both services or start FastAPI on 127.0.0.1 port 8000 and run the following from the project root.

```powershell
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open http://127.0.0.1:5173 and use that same hostname in every tab. The API exposes [liveness](http://127.0.0.1:8000/api/health) and [database readiness](http://127.0.0.1:8000/api/ready) separately.

## Requests and sessions

- Leave `VITE_API_BASE_URL` unset by default. Vite forwards relative `/api` and `/outputs` paths to FastAPI. Nginx serves this role after deployment.
- If the API uses another same-site origin, set the public build variable `VITE_API_BASE_URL` to the API origin, optionally ending in `/api`. Allow the exact frontend origin on the backend. Never include database or signing credentials in Vite settings.
- `src/context/AuthContext.jsx` retrieves the signed-in profile from `/api/auth/me`. React Router guards both the dashboard and settings. Axios sends credentials and the session mode header. The browser keeps the session in an HttpOnly cookie. The storage event only signals account changes to other tabs.
- `src/services/api.js` shares simultaneous GET requests, cancels outstanding requests when sessions change and handles unauthorized API responses. The protected React subtree remounts when identity changes.

## Analysis and history

1. Upload a CSV or Excel file in the dashboard. Choose a dataset in the sidebar to view its profile, insights and quality checks.
2. Ask a question. The Chat workspace sends the selected dataset and question to `/api/query`. Inspect the Summary, Table, Chart, Generated Code and Logs tabs to check the result.
3. Select a history entry to replay its saved response. Older entries may lack table or chart data. If the original dataset has been removed, the existing dataset selection stays active for new questions.
4. In the Chart tab, choose PDF to send the result to `POST /api/export/pdf`. The backend embeds available PNG charts from the signed-in user's workspace and returns an attachment. Simple scalar answers can also be exported.

## Verification

Run `npm run lint` and `npm run build` inside frontend. See [test results](../TEST_RESULTS.md) for real browser prerequisites. Use only a dedicated local PostgreSQL database. Browser tests create two synthetic users, expire the second user's test session and finish by exercising both one-minute rate limits. Allow a minute before rerunning.
