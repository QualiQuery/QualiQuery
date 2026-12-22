# QualiQuery 容器镜像
#
# 两段构建：先用 node 打前端，再装 Python 依赖。
# 目标不是"最小镜像"，而是"一条命令能跑起来、且和桌面版行为一致"。

FROM node:20-slim AS web
WORKDIR /web
# 只复制依赖清单，让安装层能被缓存
COPY apps/web/package.json apps/web/pnpm-lock.yaml ./
# 固定 pnpm 9：pnpm 10 起默认拦截依赖的 build script（esbuild 会报
# ERR_PNPM_IGNORED_BUILDS 并让安装直接失败）。容器里不值得为这个再引一层配置。
RUN corepack enable && corepack prepare pnpm@9.15.4 --activate \
    && pnpm install --frozen-lockfile --prefer-offline
COPY apps/web/ ./
RUN pnpm build


FROM python:3.11-slim AS runtime

# 默认走阿里云镜像：国内直连 files.pythonhosted.org 实测 75s 后 ReadTimeout，
# 而清华镜像对部分 wheel 返回 403（实测 setuptools 84.2.1）。
# 海外用户可 `docker build --build-arg PIP_INDEX_URL=https://pypi.org/simple`。
ARG PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_TRUSTED_HOST=mirrors.aliyun.com \
    QUALIQUERY_WEB_DIST=/app/apps/web/dist \
    QUALIQUERY_HOME=/data

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY --from=web /web/dist ./apps/web/dist

RUN pip install --index-url "$PIP_INDEX_URL" --timeout 60 --retries 5 . \
    && useradd --uid 10001 --create-home appuser \
    && mkdir -p /data && chown -R appuser:appuser /data /app

USER appuser
VOLUME ["/data"]
EXPOSE 8000

# 注意：容器内监听 0.0.0.0。若未启用认证，后端的安全校验会拒绝启动——
# 这是**故意**的。宿主机请用 docker-compose（它把端口绑到 127.0.0.1），
# 或显式传 QUALIQUERY_ALLOW_INSECURE_PUBLIC=1（仅限本机/内网演示）。
HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3).status == 200 else 1)"

CMD ["qualiquery", "serve", "--host", "0.0.0.0", "--port", "8000"]
