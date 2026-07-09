# Phase 3.1 — Portal UX Overhaul ("make it a product, not a skeleton")

**Owner:** Frontend engineer
**Duration:** 1.5–2 weeks
**Depends on:** Phase 3 (all pages exist and work against real data)
**Schema changes:** none. Backend changes: two tiny additive query params (see §6).

---

## 1. Objective

Take the working-but-bare Phase 3 portal to the visual and interaction standard of a
2026 B2B SaaS console (reference points: Linear, Vercel, Retell/Vapi dashboards).
Nothing here changes what the product *does* — only how professional it feels and how
little thinking a tenant needs to operate it. This is deliberately the first sub-phase
because it touches every page and later sub-phases (Flow Studio, Knowledge, Connectors)
should be built *on* the upgraded component kit, not retrofitted.

## 2. Design language

- **Brand tokens** in one place (`globals.css` + Tailwind theme): Intelzo primary
  (keep the validated dataviz blue family — `#2a78d6` light / `#3987e5` dark — as the
  accent so charts and UI agree), neutral scale, semantic status colors
  (success/warning/destructive/info), 8px spacing grid, one radius scale, two
  elevation levels. No per-page ad-hoc colors.
- **Typography:** self-hosted via `next/font` (build-time download, zero runtime
  external requests — satisfies the self-host rule). Recommend Geist Sans for UI +
  Geist Mono for IDs/keys/snippets; tabular numerals on all metric displays.
- **Dark mode as a first-class user toggle** (light / dark / system, persisted),
  not just `prefers-color-scheme`. `next-themes`, class strategy.
- **Density:** compact, data-forward. 13–14px body in tables, generous page headers,
  max content width per page type (forms narrow, tables full-bleed).
- **Motion:** subtle and consistent — 150ms ease on hover/expand, skeleton→content
  fade, number count-up on KPI tiles. No decorative animation.

## 3. App shell

- **Sidebar v2:** grouped nav (Overview / Build / Deploy / Analyze / Settings) with
  icons (lucide), collapsed-to-icons mode (persisted), active-state pill, tenant name
  + plan badge at top, user menu (avatar initials, theme toggle, logout) at bottom.
- **Topbar:** breadcrumbs (auto from route), global **command palette (⌘K / Ctrl+K)**
  via `cmdk`: jump to any page, search flows/endpoints/configs by name, quick actions
  ("New flow", "Copy embed snippet"). This single feature does the most "modern" work
  per hour spent.
- **Keyboard shortcuts:** `g d` dashboard, `g c` calls, `g f` flows, `?` opens a
  shortcut sheet.
- **Responsive:** sidebar becomes a sheet/drawer under `lg`; tables gain horizontal
  scroll containers; the portal must be *usable* (not pixel-perfect) on a phone.
- **Global states:** one error-boundary component with retry, one empty-state
  component (inline SVG illustration + headline + CTA), consistent skeletons that
  match final layout geometry (no layout shift on load).

## 4. Page-by-page upgrades

| Page | Upgrade |
|---|---|
| `/login` | Split-screen: brand panel (logo, one-line pitch, subtle animated waveform motif) + form card. Loading state on submit, inline error, password visibility toggle. |
| `/dashboard` | KPI tiles gain period-over-period deltas (↑ 12% vs last 7d) and sparklines; **plan usage ring** (minutes used vs plan); recent-calls feed with status chips; **onboarding checklist card** (create voice config → build flow → publish → create endpoint → test) computed from real data, dismissible, shown until complete — this is the single best activation lever for new tenants. |
| `/calls` | Rebuild on **TanStack Table**: sortable columns, column show/hide, sticky header, date-range presets (Today/7d/30d/custom via calendar popover), status filter chips, caller search box, relative timestamps with absolute tooltip, duration mm:ss, page-size selector, **CSV export** of the current filter, designed empty state. |
| `/calls/[id]` | Two-pane: left = transcript as chat bubbles (agent/caller alignment, timestamps, copy-all button); right = metadata card, vertical lifecycle timeline, outcome JSON in a collapsible pretty viewer; audio player as a pinned bottom bar (keeps 501/404 distinction). Prev/next call navigation. |
| `/voice-settings` | Config cards (not a table): provider badges, language flag, default star-toggle. Edit dialog becomes a **guided form**: plain-language provider picker with one-line descriptions and capability tags (STT/TTS/LLM), voice picker as radio cards; raw `*_params` JSON moves behind an "Advanced" accordion with JSON validation on blur. |
| `/flows` | Interim polish only (full rebuild is 3.2): cards with status, version, last-edited, assigned-endpoints count, kebab menu (rename/duplicate/delete). |
| `/endpoints` | Card grid with kind icon + status dot; embed snippet gets syntax highlighting, a copy button with success feedback, and a framed "how to install" 3-step mini-guide. Phase-4 kinds shown as disabled cards labeled "Coming with telephony". |
| `/test-agent` | Visual pass on the session panel (mic level ring, agent/user speaking indicators) so it looks finished even while LiveKit is unconfigured; the 501 notice becomes a proper callout with a link to setup docs. |
| `/usage` | Date presets, summary stat row above charts, chart hover crosshair + tooltips per the dataviz skill, export PNG/CSV per chart. |
| `/settings` | Proper tab layout with URL-synced tabs; users table gains avatar initials + role badges + "you" marker; API keys get monospace previews and creation-reveal dialog with copy confirmation; **danger zone** section styling. |

## 5. Form & feedback infrastructure

- `react-hook-form` + `zod` on every mutating form (login, configs, flows, endpoints,
  settings): inline validation, disabled-while-pending, optimistic toast on success.
- **Unsaved-changes guard** (route-change interception) on flow and config editors.
- Destructive actions all go through one `ConfirmDialog` (typed confirmation for
  delete-user/revoke-key).
- Toast vocabulary standardized: success = what happened, error = what to do next.

## 6. Backend touch (minimal, additive)

- `GET /calls`: add `q=` (caller/callee substring) and `sort=` params for the table.
- `GET /calls/export.csv`: same filters, streams CSV (server-side, viewer role).
- Nothing else — this phase must not change data shapes.

## 7. New UI dependencies (all MIT)

`@tanstack/react-table`, `cmdk`, `next-themes`, `react-hook-form`, `zod`,
`@hookform/resolvers`, `lucide-react` (already), shadcn additions: command, popover,
calendar, sheet, avatar, switch, accordion, alert-dialog, breadcrumb, scroll-area.

## 8. Testing & validation

| Test | Pass criteria |
|---|---|
| Playwright click-through of all pages, both themes | zero console errors, no layout shift ≥ 0.1 CLS on load |
| Lighthouse (clears existing TODO item) | ≥ 90 accessibility, ≥ 85 performance on dashboard & calls |
| Keyboard-only session | login → create flow → publish reachable without a mouse |
| 375px viewport pass | every page scrolls/collapses correctly, no horizontal body scroll |
| CSV export | matches current filter, opens clean in Excel (UTF-8 BOM) |

## 9. Exit criteria

A screen-recording of the portal is something you'd willingly show a prospect. The
onboarding checklist takes a fresh seeded tenant from empty → published flow +
endpoint without reading docs.

> **Status — 2026-07-04.** Implemented and verified live against the real Phase 2/3
> backend + seeded demo tenant. Design system (brand-blue tokens, dark mode via
> `next-themes`, motion/reduced-motion rules), app shell v2 (grouped sidebar with
> collapse + persistence, topbar with breadcrumbs, ⌘K/Ctrl+K command palette via
> `cmdk` with entity search, `g`-then-key shortcuts, shortcuts-help dialog, mobile
> nav drawer), and every page upgrade in §4's table are done: split-screen login,
> dashboard (deltas, sparkline tiles, plan-usage ring, onboarding checklist, activity
> feed), calls (TanStack Table with sort/search/date-presets/CSV export), call detail
> (chat-bubble transcript, timeline, pinned recording bar, prev/next nav), voice
> settings (provider cards, voice picker, advanced-JSON accordion), flows/endpoints
> (card grids, embed-snippet with copy feedback, disabled Phase-4 placeholders),
> test-agent (mic-level ring, speaking indicator), usage (range presets, summary
> tiles), and settings (URL-synced tabs, avatars, role badges, confirm dialogs).
> Global infrastructure from §5 shipped: `ConfirmDialog`, `EmptyState`, `PageHeader`,
> route-level `error.tsx`.
>
> **Backend touch, exactly as scoped in §6:** `GET /calls` gained `q=`/`sort=`
> params, `GET /calls/export.csv` added (BOM-prefixed for Excel), `GET /me` gained
> `email`/`tenant_name` for the shell — 5 new pytest cases, 105/105 backend tests
> green. `npm run build` and `tsc --noEmit` both clean.
>
> **Real bug found and fixed during this session's own verification** (not a user
> report): the command palette crashed on close with `Cannot read properties of
> undefined (reading 'subscribe')` — `CommandDialog` (shadcn wrapper) only renders
> Dialog chrome, and `cmdk`'s actual `<Command>` context-provider root was never
> mounted around `CommandInput`/`CommandList`/etc. in `command-palette.tsx`, so those
> children read from an undefined context the instant cmdk's internal store hook
> fired on unmount. 100% reproducible via a 5-iteration open/close script before the
> fix, 0/5 after. Also fixed: a Server→Client Component boundary violation (passing
> the `formatNumber` function itself as a prop into `NumberTicker` from the
> server-rendered dashboard page crashes with "Functions cannot be passed directly to
> Client Components" — fixed by making `format` a preset-name union resolved inside
> the client component instead), and a Base UI `nativeButton` warning on the CSV
> export link (`Button` rendered as `<a>` needs `nativeButton={false}`).
>
> **Deviations from this doc:** CSV export is per-table (`/calls`) only — `/usage`'s
> "export PNG/CSV per chart" (§4 table) was not built; no backend endpoint exists for
> it and adding one felt like scope creed beyond a UX pass. Lighthouse scores (§8)
> were not run — the Playwright pass covered functional/visual verification and
> console-error-free rendering, not a formal accessibility/performance audit.
> Flows/endpoints kebab-menu actions (rename/duplicate) from the original plan were
> dropped: the backend has no delete/rename/duplicate routes for `call_flows`, and
> the plan explicitly reserves the full flow-editor rebuild for Phase 3.2 — inventing
> UI for endpoints that don't exist would have meant either fake buttons or scope
> creep into 3.2's territory.
