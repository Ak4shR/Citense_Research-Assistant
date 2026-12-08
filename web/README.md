# Citense web app

Next.js front end for Citense. See [`../docs/WEB_APP.md`](../docs/WEB_APP.md) for the architecture, deployment and
local development without any accounts.

```bash
npm install
npm run dev          # needs the variables in .env.example
npm run lint && npm run typecheck && npm test
npx playwright test  # end to end in Chrome, against ../scripts/e2e_stack.py
```

Layout: `src/app` (routes: landing, sign-in, and the signed-in workspace under `(workspace)`), `src/components`
(reader, PDF viewer with passage highlighting, chat, agent activity, dialogs), `src/lib` (API client with
server-sent events, Supabase queries, hooks), `tests/unit` (Vitest), `e2e` (Playwright). Fonts are self-hosted
(SIL Open Font License, `src/fonts`).
