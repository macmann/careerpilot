FROM node:22-bookworm-slim AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
RUN --mount=type=bind,source=frontend,target=/src \
    --mount=type=secret,id=dependency_ca --mount=type=tmpfs,target=/tmp/npm-cache \
    set -eu; \
    if [ -f /run/secrets/dependency_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/dependency_ca; fi; \
    cp -a /src/. . \
    && npm ci --no-audit --no-fund --cache /tmp/npm-cache \
    && npm run build \
    && cp -a public .next/standalone/public \
    && cp -a .next/static .next/standalone/.next/static \
    && rm -rf node_modules .next/cache

FROM node:22-bookworm-slim
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build --chown=node:node /app/.next/standalone ./
USER node
EXPOSE 3000
CMD ["node", "server.js"]
