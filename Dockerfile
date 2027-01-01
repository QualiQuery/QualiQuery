# QualiQuery 容器镜像
#
# 使用与发布流程相同的 wheel 构建脚本，运行时无需 Node、uv 或源码目录。
ARG PIP_INDEX_URL=https://pypi.org/simple

FROM node:22-slim AS web
WORKDIR /web
# 只复制依赖清单，让安装层能被缓存
COPY apps/web/package.json apps/web/pnpm-lock.yaml ./
# 与 CI 固定相同的 pnpm 版本。
RUN corepack enable && corepack prepare pnpm@9.15.4 --activate \
    && pnpm install --frozen-lockfile --prefer-offline
COPY apps/web/ ./
RUN pnpm build


FROM python:3.11-slim AS locked
COPY --from=ghcr.io/astral-sh/uv:0.9.28 /uv /usr/local/bin/uv
WORKDIR /build
COPY pyproject.toml uv.lock ./
RUN uv export --locked --offline --no-config --extra mcp --extra xlsx --no-emit-project --quiet --output-file requirements.txt

FROM locked AS package
ARG PIP_INDEX_URL
COPY README.md LICENSE ./
COPY src/qualiquery ./src/qualiquery
COPY scripts/build_wheel.py ./scripts/
COPY .agents/skills/qualiquery/SKILL.md ./.agents/skills/qualiquery/
COPY apps/web/package.json ./apps/web/
COPY --from=web /web/dist ./apps/web/dist
RUN PIP_DEFAULT_TIMEOUT=60 PIP_RETRIES=5 python scripts/build_wheel.py

FROM python:3.11-slim AS runtime

# 可用 --build-arg PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/ 选择镜像。
ARG PIP_INDEX_URL

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    QUALIQUERY_HOME=/data

WORKDIR /app

COPY --from=locked /build/requirements.txt ./
RUN pip install --index-url "$PIP_INDEX_URL" --timeout 60 --retries 5 --require-hashes --only-binary=:all: -r requirements.txt
COPY --from=package /build/dist/wheel/*.whl ./

RUN pip install --no-index --no-deps ./qualiquery-*.whl \
    && rm ./qualiquery-*.whl \
    && pip check \
    && useradd --uid 10001 --create-home appuser \
    && mkdir -p /data && chown appuser:appuser /data

USER appuser
VOLUME ["/data"]
EXPOSE 8000

# 注意：容器内监听 0.0.0.0。若未启用认证，后端的安全校验会拒绝启动——
# 这是**故意**的。宿主机请用 docker-compose（它把端口绑到 127.0.0.1），
# 或显式传 QUALIQUERY_ALLOW_INSECURE_PUBLIC=1（仅限本机/内网演示）。
HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3).status == 200 else 1)"

CMD ["qualiquery", "serve", "--host", "0.0.0.0", "--port", "8000"]
