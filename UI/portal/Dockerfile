# syntax=docker/dockerfile:1
#
# Build context is UI/portal/ itself (no workspace/local-path dependencies,
# unlike Backend/api) — build with:
#   docker build -t intelzo-portal UI/portal
# or `docker build -t intelzo-portal .` from inside UI/portal/.

FROM node:22-bookworm-slim AS base

# --- Build stage -----------------------------------------------------------
# Deliberately does NOT set NODE_ENV=production (that's set below, only in
# the final runtime stage) — npm skips devDependencies entirely whenever
# NODE_ENV=production is set at install time, and this project's Tailwind
# v4 build tooling (`@tailwindcss/postcss`, which pulls in `lightningcss`)
# lives in devDependencies. `next build` needs it even though `next start`
# doesn't. Found by an actual failed `docker build` ("Cannot find module
# '../lightningcss.linux-x64-gnu.node'") — the missing native binary was a
# symptom, the actual missing package was the whole `@tailwindcss/postcss`
# tree, never installed at all under NODE_ENV=production.
FROM base AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# --- Production stage -------------------------------------------------------
FROM base
ENV NODE_ENV=production
RUN groupadd --gid 10001 appuser \
  && useradd --uid 10001 --gid appuser --home-dir /app --shell /sbin/nologin appuser

WORKDIR /app
COPY --from=build --chown=appuser:appuser /app/node_modules ./node_modules
COPY --from=build --chown=appuser:appuser /app/.next ./.next
COPY --from=build --chown=appuser:appuser /app/public ./public
COPY --from=build --chown=appuser:appuser /app/package.json ./package.json

USER appuser
EXPOSE 3000
CMD ["npm", "start"]
