# Optional: Linux / VPS deployment. The default Windows install does not need Docker.
FROM node:22-alpine AS web
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ backend/
COPY fixtures/ fixtures/
COPY --from=web /app/frontend/dist frontend/dist
ENV MH_HOST=0.0.0.0 MH_PORT=8765 MH_DATA_DIR=/data PYTHONUTF8=1
VOLUME ["/data"]
WORKDIR /app/backend
EXPOSE 8765
CMD ["python", "-m", "app.run"]
