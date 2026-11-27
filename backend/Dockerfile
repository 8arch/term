FROM python:3.12-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    WORKSPACE_DIR=/workspace \
    DOCKER_HOST=tcp://docker-dind:2375 \
    TERM=xterm-256color

# Install Linux basics, networking tools, git, nginx (for practice), and Docker CLI
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash \
    ca-certificates \
    curl \
    wget \
    nano \
    vim-tiny \
    htop \
    git \
    tree \
    jq \
    unzip \
    iputils-ping \
    iproute2 \
    dnsutils \
    net-tools \
    netcat-openbsd \
    openssh-client \
    procps \
    lsof \
    nginx \
    gnupg \
    lsb-release \
    && install -m 0755 -d /etc/apt/keyrings \
    && curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc \
    && chmod a+r /etc/apt/keyrings/docker.asc \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian bookworm stable" > /etc/apt/sources.list.d/docker.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends docker-ce-cli docker-compose-plugin \
    && rm -rf /var/lib/apt/lists/*

# Create a non-root friendly lab user (with sudo-like freedom inside container via standard tools, or rootless/lab user)
# Keep root or lab user? Beginners practicing `apt`, `nginx`, `service nginx start` need permissions inside the sandbox container.
# We configure a clean shell prompt `user@docker-sandbox` for an authentic retro-CLI feel.
WORKDIR /app

COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY backend/app /app/app
COPY backend/entrypoint.sh /app/entrypoint.sh
COPY frontend /app/frontend
COPY workspace /app/seed_workspace

RUN chmod +x /app/entrypoint.sh \
    && mkdir -p /workspace /var/log/lab \
    && sed -i 's/\r$//' /app/entrypoint.sh

# Configure retro bash prompt and helpful aliases for beginners
RUN cat <<'EOF' >> /etc/bash.bashrc

# --- Docker Sandbox Retro Prompt ---
export PS1='\[\e[38;2;229;169;59m\]user@docker-sandbox\[\e[0m\] \[\e[38;2;92;168;214m\]\w\[\e[0m\] \[\e[38;2;229;169;59m\]\$\[\e[0m\] '
alias ll='ls -alF --color=auto'
alias gs='git status'
alias dps='docker ps'
EOF

EXPOSE 8000

ENTRYPOINT ["/app/entrypoint.sh"]
