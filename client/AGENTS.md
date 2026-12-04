# Client working guide

Root `AGENTS.md` applies. Before changing behavior, read `../docs/assignment-plan.md`
(Resume here) and `../docs/design-questions/10-client-app.md`. Exact API contracts
are in `../docs/design-questions/09-api-contract.md`; startup is in `../README.md`.
Check the active branch and working tree; preserve existing uncommitted work.

## Structure and conventions

- Vue 3 Composition API, strict TypeScript, Vite, Tailwind v4; npm lockfile.
- `src/App.vue`: dashboard composition and job commands. `components/`: canvas,
  native modal dialogs, submission form and status badges.
- `src/api.ts` / `types.ts`: typed HTTP operations and public models.
- `composables/`: jobs polling, health SSE and theme state; clean up connections,
  timers and superseded requests. Avoid adding a router/store without a need.
- `src/style.css`: shared semantic colors for both themes. Dark is the default;
  `public/theme-init.js` restores the saved choice before rendering. Keep its
  storage key/default aligned with `useTheme.ts`; check both themes and mobile.

## Contracts to preserve

- Use `/api` through Vite/Nginx proxies; default backend is localhost:8000.
  `QUEUEKIT_API_TARGET` overrides the Vite target. Keep SSE proxy buffering off.
- Health uses named `health` SSE events; jobs use independently adjustable polling.
  Unknown counts are `—`, never invented zero; disconnected snapshots are stale.
- Cancel only pending/scheduled jobs; refresh on races. Retry uses the original
  expected cycle across uncertain responses. Never automatically replay mutations.
- Workload bursts total 1–100 jobs and use one UUID request identity. Retrying an
  uncertain submission must preserve its identity/input. Server acceptance is atomic.
- All actions are mocked. Worker statistics are aggregates. No fixed DB seed exists;
  10 is the jobs page size, and browser tests create real demo jobs.

## Run and verify

From `client/` (Node 22.12+, preferably 24):

```sh
npm ci
npm run dev          # 5173; backend must be running
npm run build        # TypeScript + production build
npm run check:format # use npm run format to fix
```

For meaningful UI changes, inspect affected desktop/mobile and light/dark states.
`npm run test:e2e` uses the running dashboard/backend; `DASHBOARD_URL` overrides
the origin. Prefer disposable data because tests submit jobs. Existing confirmed
test seams are real HTTP and browser user journeys; follow root skill rules for
new seams. Backend changes require appropriate backend checks as well.

Production: build `client` with Compose from the root; rebuilding is required to
update its static bundle. Dev and container both default to 5173, so avoid a port
collision. The previous session ran dev on 5173 and the container on 5180; inspect
current services before assuming either is still running.
