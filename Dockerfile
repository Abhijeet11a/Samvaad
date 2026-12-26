FROM node:24-bookworm-slim AS web
WORKDIR /build
RUN npm install --global pnpm@11.25.0
COPY apps/web/package.json apps/web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY apps/web/ ./
RUN pnpm build

# Private integration image. No external listener or provider configuration.
FROM python:3.11-slim AS studio
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY services/ services/
COPY --from=web /build/dist/ web/
USER 10001
ENV PYTHONDONTWRITEBYTECODE=1
RUN python -c "import services.director.main, services.projects.main, services.voice.worker, services.gateway.main"
CMD ["python", "-m", "uvicorn", "services.gateway.main:app", "--host", "127.0.0.1", "--no-access-log"]

# Only this stage is publishable. No server code, user files or API proxy.
FROM nginxinc/nginx-unprivileged:stable-alpine AS preview
COPY preview/index.html /usr/share/nginx/html/index.html
EXPOSE 8080
