FROM python:3.11-slim-bullseye

WORKDIR /MoneyPrinterTurbo
RUN chmod 777 /MoneyPrinterTurbo
ENV PYTHONPATH="/MoneyPrinterTurbo"

# Use Aliyun mirror for apt
RUN sed -i 's/deb.debian.org/mirrors.aliyun.com/g' /etc/apt/sources.list && \
    sed -i 's/security.debian.org/mirrors.aliyun.com\/debian-security/g' /etc/apt/sources.list

# Single layer: all system deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    git imagemagick ffmpeg xvfb \
    libnss3 libatk-bridge2.0-0 libcups2 libdrm2 libdbus-1-3 \
    libxkbcommon0 libgbm1 libasound2 libxcomposite1 libxdamage1 \
    libxfixes3 libxrandr2 libpango-1.0-0 libcairo2 libatk1.0-0 \
    libgdk-pixbuf-2.0-0 libgtk-3-0 libx11-xcb1 libxcb-dri3-0 \
    fonts-wqy-zenhei \
    && rm -rf /var/lib/apt/lists/*

# Fix ImageMagick policy
RUN sed -i '/<policy domain="path" rights="none" pattern="@\*"/d' /etc/ImageMagick-6/policy.xml 2>/dev/null; true

# === Install social-auto-upload ===
ENV SAU_REPO_DIR="/opt/social-auto-upload"
ENV SAU_VENV="${SAU_REPO_DIR}/venv"

RUN git clone --depth=1 https://github.com/dreammis/social-auto-upload.git ${SAU_REPO_DIR} && \
    python3 -m venv ${SAU_VENV} && \
    ${SAU_VENV}/bin/pip install --no-cache-dir \
        -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com \
        -e ${SAU_REPO_DIR} biliup

# Patch conf.py for env var overrides
RUN cp ${SAU_REPO_DIR}/conf.example.py ${SAU_REPO_DIR}/conf.py && \
    printf '\n# --- Docker env overrides ---\nimport os\nfrom pathlib import Path\nif os.environ.get("SAU_BASE_DIR"): BASE_DIR = Path(os.environ["SAU_BASE_DIR"]).resolve()\nif os.environ.get("SAU_CHROME_HEADLESS","").lower()=="false": LOCAL_CHROME_HEADLESS=False\n_ytp=os.environ.get("SAU_YT_PROXY","")\nif _ytp and _ytp.lower()!="none": YT_PROXY=_ytp\n' >> ${SAU_REPO_DIR}/conf.py

# Install Chromium for patchright (runs in xvfb)
RUN xvfb-run --auto-servernum ${SAU_VENV}/bin/patchright install chromium || \
    (echo "patchright chromium install failed, will retry on server if needed")

# Create cookies dir
RUN mkdir -p ${SAU_REPO_DIR}/cookies && chmod 777 ${SAU_REPO_DIR}/cookies

# === Install Python deps ===
COPY requirements.txt ./
RUN pip install --no-cache-dir \
    -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com \
    -r requirements.txt

# === Copy app code ===
COPY . .

# Entrypoint
COPY scripts/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 8501 8080
ENTRYPOINT ["/entrypoint.sh"]
CMD ["streamlit", "run", "./webui/Main.py","--browser.serverAddress=127.0.0.1","--server.enableCORS=True","--browser.gatherUsageStats=False"]
