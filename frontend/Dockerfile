# syntax=docker/dockerfile:1
# Frontend image: build the React app with Node, then serve the static files with nginx.
# Build from the repo root:
#   docker build -f frontend/Dockerfile -t insurewise/frontend .

# ---- stage 1: build (Node is needed only here, never in the final image) --------------
FROM node:22.23.5-alpine AS build
WORKDIR /app
# Lock file first: "npm ci" installs EXACTLY what package-lock.json says, and this layer
# stays cached until the dependencies change.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
# VITE_* values are baked into the JavaScript at BUILD time (chapter 07), so the API
# address is a build argument, not a runtime environment variable.
ARG VITE_API_BASE_URL=http://localhost:8000/api/v1
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

# ---- stage 2: serve (about 50 MB: nginx + the built files, no Node, no source) --------
# The "unprivileged" nginx variant runs as a normal user and listens on 8080, not 80.
FROM nginxinc/nginx-unprivileged:1.28.2-alpine AS runtime
# Files in /etc/nginx/templates are run through envsubst at start-up, so ${API_ORIGIN}
# in the CSP can differ per environment without rebuilding the image.
COPY frontend/nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY frontend/nginx/security-headers.inc.template /etc/nginx/templates/security-headers.inc.template
COPY --from=build /app/dist /usr/share/nginx/html
ENV API_ORIGIN=http://localhost:8000
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
