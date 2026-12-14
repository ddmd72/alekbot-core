# ================================
# Application
# ================================
# Debian named, not floating: trixie's OpenSSL 3.5 offers the hybrid post-quantum key exchange (X25519MLKEM768) on
# every outbound TLS connection; a floating tag that resolved to an older Debian would silently drop it. The sandbox
# images (Dockerfile.sandbox) name the same release.
FROM python:3.14-slim-trixie

# Disable output buffering so logs stream to the console immediately
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Copy the dependency list first so this layer caches across code changes
COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

# The browser goes outside /root so the unprivileged runtime user (below) can read it; set before the install, which
# writes there, and kept in the environment, where the playwright package looks for it at run time.
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright

# Playwright Chromium — required for widget rendering (ENABLE_HTML_RENDERER=true)
# Adds ~300MB. Only Chromium is installed (not Firefox/WebKit). Stays right after pip: it needs the playwright package,
# whose version is whatever requirements.txt resolves (one source of truth, no second pin in this file).
# Playwright >= 1.65 bundles a Node driver that links libatomic.so.1, absent from the slim base: without it the driver
# exits 127 before `--with-deps` can install anything.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/* \
    && python -m playwright install chromium --with-deps

COPY . .

# The services (main, indexer, relay, the research job: one image) run as a fixed unprivileged user, never root. It owns
# nothing: /app, site-packages and the browser stay root-owned and read-only to it, so a compromised process cannot
# rewrite the code it runs. Runtime writes go to the temp directory only (tempfile, Cloud Run's in-memory /tmp); HOME
# points there too, for any library that keeps a cache under ~. No .pyc is written at run time (/app is not writable):
# the interpreter compiles in memory, as every fresh instance did before.
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid 10001 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin app
ENV HOME=/tmp
USER 10001:10001

CMD ["python", "main.py"]
