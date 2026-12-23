# Frontend — Q&A Data Analysis Agent

This frontend is the React + Vite client for the Q&A Data Analysis Agent.
It provides dataset selection, upload, question entry, chat-style conversation history, and result rendering for tables and charts.

## Key features

- React + Vite app with Tailwind CSS styling
- Dataset list, metadata preview, and upload support
- Natural-language question input with analysis results in a chat workflow
- Table, chart, generated code, and logs tabs for each answer
- History sidebar that replays prior questions and results
- Same-origin API requests through Vite to http://127.0.0.1:8000

## Local development

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open http://127.0.0.1:5173 in your browser. Follow the [Windows setup](../START_HERE.md) to configure and start the API.

## Build for production

```bash
cd frontend
npm run build
```

## Runtime configuration

The frontend API client is defined in `frontend/src/services/api.js`.
Leave `VITE_API_BASE_URL` unset to use the Vite or Nginx proxy for `/api` and `/outputs`. With a separate same-site API, set this public build variable to its origin, optionally ending in `/api`, and allow the exact frontend origin on the server. Never put private keys or database URLs in Vite variables.

## Project structure

- `frontend/src/pages/Dashboard.jsx` — main application page and dataset/chat workflow
- `frontend/src/services/api.js` — backend API client
- `frontend/src/components/Sidebar/Sidebar.jsx` — dataset list, metadata, and history
- `frontend/src/components/Chat/ChatWorkspace.jsx` — message entry and result interaction
- `frontend/src/components/Message/MessageCard.jsx` — answer rendering with tabs
- `frontend/src/components/Charts/ChartViewer.jsx` — chart rendering component

