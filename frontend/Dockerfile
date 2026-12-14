# Build from repository root:
#   docker build -f frontend/Dockerfile -t gearflow-ingress:latest .

FROM node:22.20.0-alpine AS builder

RUN corepack enable && corepack prepare pnpm@11.21.0 --activate

WORKDIR /app

COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile

COPY frontend/ ./
RUN test -f src/mock/seed.json || cp src/mock/seed.example.json src/mock/seed.json

ARG VITE_API_MODE=real
ARG VITE_API_REAL_MODULES=
ARG VITE_API_BASE_URL=/api
ARG VITE_ENABLE_DEMO_TOOLS=false

ENV VITE_API_MODE=${VITE_API_MODE} \
    VITE_API_REAL_MODULES=${VITE_API_REAL_MODULES} \
    VITE_API_BASE_URL=${VITE_API_BASE_URL} \
    VITE_ENABLE_DEMO_TOOLS=${VITE_ENABLE_DEMO_TOOLS}

RUN pnpm build

FROM caddy:2.9.1-alpine AS runtime

COPY --from=builder /app/dist /srv/gearflow
COPY deploy/Caddyfile /etc/caddy/Caddyfile

EXPOSE 80 443
