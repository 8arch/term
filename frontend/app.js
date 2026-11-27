(() => {
  const CHEAT_SHEETS = [
    {
      title: "🐧 Linux Basics",
      items: [
        { cmd: "ls -la", desc: "// список всех файлов и прав доступа" },
        { cmd: "pwd && whoami", desc: "// текущая папка и пользователь" },
        { cmd: "htop", desc: "// живой монитор процессов (выход: q)" },
        { cmd: "curl -I http://localhost:8000/api/health", desc: "// проверить локальный HTTP-ответ" },
      ],
    },
    {
      title: "🌿 Git Practice",
      items: [
        { cmd: "git status", desc: "// какие файлы изменены в /workspace" },
        { cmd: "git log --oneline -n 10", desc: "// краткая история коммитов" },
        { cmd: "git add . && git commit -m 'practice step'", desc: "// сохранить изменения в Git" },
      ],
    },
    {
      title: "🐳 Docker Sandbox",
      items: [
        { cmd: "docker ps -a", desc: "// контейнеры внутри песочницы" },
        { cmd: "docker run --rm hello-world", desc: "// быстрый тест Docker-в-Docker" },
        { cmd: "docker run -d --name demo-web -p 8081:80 nginx:alpine", desc: "// поднять учебный контейнер с Nginx" },
      ],
    },
    {
      title: "🌐 Inner Nginx Lab",
      items: [
        { cmd: "nginx -t", desc: "// проверить синтаксис /etc/nginx/nginx.conf" },
        { cmd: "service nginx status || service nginx start", desc: "// запустить учебный Nginx внутри контейнера" },
        { cmd: "cat /etc/nginx/sites-enabled/default", desc: "// посмотреть текущий конфиг сайта" },
      ],
    },
  ];

  const tabs = document.querySelectorAll(".cli-tab");
  const panels = document.querySelectorAll(".tab-panel");
  const wsBadge = document.getElementById("ws-badge");
  const headerCounter = document.getElementById("header-counter");
  const mobileCounter = document.getElementById("mobile-counter");
  const sidebarCounter = document.getElementById("sidebar-counter");
  const sidebarServices = document.getElementById("sidebar-services");
  const sidebarFiles = document.getElementById("sidebar-files");
  const sidebarGitBranch = document.getElementById("sidebar-git-branch");
  const sidebarGitStatus = document.getElementById("sidebar-git-status");
  const sidebarEl = document.getElementById("lab-sidebar");
  const toggleSidebarBtn = document.getElementById("toggle-sidebar-btn");
  const clearBtn = document.getElementById("clear-btn");
  const reconnectBtn = document.getElementById("reconnect-btn");
  const fileModal = document.getElementById("file-modal");
  const modalFilename = document.getElementById("modal-filename");
  const modalContent = document.getElementById("modal-content");
  const modalCloseBtn = document.getElementById("modal-close-btn");

  let socket = null;
  let term = null;
  let fitAddon = null;
  let activeTab = "terminal";
  let statusInFlight = false;
  const modState = { ctrl: false, shift: false };

  function setModifier(name, enabled) {
    modState[name] = enabled;
    const btn = document.querySelector(`.key-mod[data-mod="${name}"]`);
    if (btn) {
      btn.classList.toggle("active", enabled);
      btn.setAttribute("aria-pressed", String(enabled));
    }
  }

  function applyModifiers(data) {
    let out = data;
    if (modState.ctrl && out.length === 1) {
      const code = out.toUpperCase().charCodeAt(0);
      if (code >= 64 && code <= 95) {
        out = String.fromCharCode(code & 0x1f);
      }
      setModifier("ctrl", false);
    } else if (modState.shift) {
      if (out === "\t") {
        out = "\x1b[Z";
      } else if (out.length === 1 && out >= "a" && out <= "z") {
        out = out.toUpperCase();
      }
      setModifier("shift", false);
    }
    return out;
  }

  function sendRawToSocket(data) {
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(applyModifiers(data));
    }
  }

  function escapeHtml(text) {
    return String(text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function setWsState(state, label) {
    wsBadge.className = `ws-badge ws-${state}`;
    wsBadge.textContent = label;
  }

  function initTerminal() {
    const container = document.getElementById("terminal-container");
    const isNarrow = window.innerWidth < 960;

    term = new window.Terminal({
      cursorBlink: true,
      cursorStyle: "block",
      fontFamily: "'JetBrains Mono', 'Fira Code', 'Courier New', monospace",
      fontSize: isNarrow ? 12 : 13,
      lineHeight: 1.35,
      scrollback: 3000,
      theme: {
        background: "#0B0C10",
        foreground: "#E6E8EC",
        cursor: "#FFB300",
        cursorAccent: "#0B0C10",
        selectionBackground: "rgba(229, 169, 59, 0.28)",
        black: "#0B0C10",
        red: "#F87171",
        green: "#4ADE80",
        yellow: "#E5A93B",
        blue: "#60A5FA",
        magenta: "#C084FC",
        cyan: "#5CA8D6",
        white: "#E6E8EC",
        brightBlack: "#6B7280",
        brightYellow: "#FFB300",
        brightCyan: "#7DD3FC",
        brightWhite: "#FFFFFF",
      },
    });

    fitAddon = new window.FitAddon.FitAddon();
    term.loadAddon(fitAddon);
    term.open(container);
    fitAddon.fit();

    container.addEventListener("click", () => term.focus());

    term.onData((data) => {
      sendRawToSocket(data);
    });

    term.onResize(({ cols, rows }) => {
      sendResize(cols, rows);
    });

    window.addEventListener("resize", () => {
      if (activeTab === "terminal" && fitAddon) {
        fitAddon.fit();
      }
    });

    connectWebSocket();
  }

  function sendResize(cols, rows) {
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: "resize", cols, rows }));
    }
  }

  function connectWebSocket() {
    if (socket) {
      try {
        socket.close();
      } catch (_) {}
    }

    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${proto}//${window.location.host}/ws/terminal`;
    setWsState("connecting", "● connecting");

    socket = new WebSocket(wsUrl);

    socket.onopen = () => {
      setWsState("connected", "● ws:connected");
      if (fitAddon) {
        fitAddon.fit();
        sendResize(term.cols, term.rows);
      }
      term.focus();
    };

    socket.onmessage = (event) => {
      term.write(event.data);
    };

    socket.onclose = () => {
      setWsState("disconnected", "● ws:closed");
      term.writeln("\r\n\x1b[33m// connection closed — press 'reconnect' to open a new shell\x1b[0m");
    };

    socket.onerror = () => {
      setWsState("disconnected", "● ws:error");
    };
  }

  function sendCommandToTerminal(cmd) {
    switchTab("terminal");
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(cmd);
    }
    if (term) {
      term.focus();
    }
  }

  function switchTab(tabName) {
    activeTab = tabName;
    tabs.forEach((btn) => {
      const isMatch = btn.dataset.tab === tabName;
      btn.classList.toggle("active", isMatch);
      btn.setAttribute("aria-selected", String(isMatch));
      btn.textContent = isMatch ? `[${tabName}]` : btn.dataset.tab;
    });
    panels.forEach((panel) => {
      panel.classList.toggle("active", panel.id === `tab-${tabName}`);
    });

    if (tabName === "terminal" && fitAddon) {
      setTimeout(() => {
        fitAddon.fit();
        term.focus();
      }, 40);
    } else if (tabName === "containers") {
      refreshStatus();
    } else if (tabName === "logs") {
      refreshLogs();
    } else if (tabName === "config" || tabName === "access") {
      refreshConfig();
    }
  }

  async function refreshStatus() {
    if (statusInFlight) return;
    statusInFlight = true;
    try {
      const res = await fetch("/api/status");
      if (!res.ok) return;
      const data = await res.json();

      const badgeText = `[${data.running_count}/${data.total_count}] Containers Running`;
      if (headerCounter) headerCounter.textContent = badgeText;
      if (mobileCounter) mobileCounter.textContent = `[${data.running_count}/${data.total_count}]`;
      if (sidebarCounter) sidebarCounter.textContent = `[${data.running_count}/${data.total_count}] ▾`;

      renderServices(data.services || []);
      renderWorkspace(data.workspace || {});

      const dockerPsEl = document.getElementById("sandbox-docker-ps");
      if (dockerPsEl) {
        dockerPsEl.textContent = data.docker_ps_raw || "// no data";
      }
    } catch (_) {
      // Keep last known UI state on transient network hiccup
    } finally {
      statusInFlight = false;
    }
  }

  function renderServices(services) {
    const listHtml = services
      .map((svc) => {
        const mark = svc.running
          ? `<span class="c-green">[✔]</span>`
          : `<span class="c-gray">[ ]</span>`;
        const nameCls = svc.running ? "c-white" : "c-cyan";
        return `
          <li class="ascii-item">
            <span class="ascii-left">
              ${mark}
              <span>${escapeHtml(svc.icon)}</span>
              <span class="ascii-name ${nameCls}">${escapeHtml(svc.name)}</span>
            </span>
            <span class="c-gray">${escapeHtml(svc.running ? "up" : "idle")}</span>
          </li>
        `;
      })
      .join("");
    sidebarServices.innerHTML = listHtml;

    const treeBox = document.getElementById("containers-tree");
    if (treeBox) {
      treeBox.innerHTML = services
        .map((svc) => {
          const mark = svc.running
            ? `<span class="c-green">[✔]</span>`
            : `<span class="c-gray">[ ]</span>`;
          return `
            <div class="tree-row">
              <div>
                ${mark} <span>${escapeHtml(svc.icon)}</span>
                <strong class="c-amber">${escapeHtml(svc.name)}</strong>
                <span class="c-gray">// ${escapeHtml(svc.role)}</span>
              </div>
              <span class="c-cyan">${escapeHtml(svc.detail)}</span>
            </div>
          `;
        })
        .join("");
    }
  }

  function renderWorkspace(ws) {
    const branch = ws.git_branch || "main";
    const changes = ws.git_changes || [];
    sidebarGitBranch.textContent = `git:${branch}`;
    sidebarGitStatus.textContent = changes.length
      ? `// ${changes.length} uncommitted change(s)`
      : "// clean working tree";

    const entries = ws.entries || [];
    if (!entries.length) {
      sidebarFiles.innerHTML = `<li class="comment-line">// workspace is empty</li>`;
      return;
    }

    sidebarFiles.innerHTML = entries
      .map((item) => {
        const pad = Math.max(0, (item.depth - 1) * 12);
        if (item.type === "dir") {
          return `<li class="file-item is-dir" style="padding-left:${pad}px">├── 📁 ${escapeHtml(item.name)}</li>`;
        }
        return `<li class="file-item" data-path="${escapeHtml(item.path)}" style="padding-left:${pad}px">
          <span>├── 📄 ${escapeHtml(item.name)}</span>
          <span class="c-gray">${item.size}B</span>
        </li>`;
      })
      .join("");

    sidebarFiles.querySelectorAll(".file-item[data-path]").forEach((el) => {
      el.addEventListener("click", () => openFilePreview(el.dataset.path));
    });
  }

  async function openFilePreview(relPath) {
    try {
      const res = await fetch(`/api/files/content?path=${encodeURIComponent(relPath)}`);
      const data = await res.json();
      modalFilename.textContent = `/workspace/${relPath}`;
      modalContent.textContent = data.content || data.detail || "// empty file";
      fileModal.classList.remove("hidden");
    } catch (err) {
      modalFilename.textContent = relPath;
      modalContent.textContent = `// failed to load file: ${err}`;
      fileModal.classList.remove("hidden");
    }
  }

  async function refreshLogs() {
    try {
      const res = await fetch("/api/logs?lines=80");
      if (!res.ok) return;
      const data = await res.json();
      document.getElementById("log-backend").textContent = (data.backend || []).join("\n");
      document.getElementById("log-git").textContent = (data.git_history || []).join("\n");
      document.getElementById("log-nginx-err").textContent = (data.inner_nginx_error || []).join("\n");
    } catch (_) {}
  }

  async function refreshConfig() {
    try {
      const res = await fetch("/api/config");
      if (!res.ok) return;
      const data = await res.json();

      const toolsGrid = document.getElementById("config-tools");
      if (toolsGrid) {
        const tools = data.tools || {};
        const cards = Object.entries(tools).map(
          ([k, v]) => `
            <div class="kv-card">
              <div class="kv-key">${escapeHtml(k)}</div>
              <div class="kv-val">${escapeHtml(v)}</div>
            </div>
          `
        );
        cards.push(`
          <div class="kv-card">
            <div class="kv-key">inner nginx (practice)</div>
            <div class="kv-val">${data.inner_nginx?.running ? "[✔] running" : "[ ] stopped (start with: service nginx start)"}</div>
          </div>
          <div class="kv-card">
            <div class="kv-key">docker_host</div>
            <div class="kv-val">${escapeHtml(data.docker_host || "")}</div>
          </div>
        `);
        toolsGrid.innerHTML = cards.join("");
      }

      const accessBox = document.getElementById("access-checklist");
      if (accessBox) {
        const sec = data.security || {};
        const rows = [
          {
            ok: sec.request_via_nginx,
            name: "Nginx Reverse Proxy",
            desc: sec.request_via_nginx ? "traffic passes through nginx-proxy" : "direct backend access (dev mode)",
          },
          {
            ok: sec.nginx_basic_auth,
            name: "HTTP Basic Auth",
            desc: "login + password required by Nginx before terminal loads",
          },
          {
            ok: sec.tunnel_configured,
            name: "Cloudflare Tunnel Token",
            desc: sec.tunnel_configured ? "configured in .env" : "not set yet in .env",
          },
          {
            ok: sec.request_via_cloudflare,
            name: "Active Cloudflare Connection",
            desc: sec.request_via_cloudflare
              ? `connected via Cloudflare (IP: ${sec.client_ip})`
              : `local session (host: ${sec.host})`,
          },
        ];
        accessBox.innerHTML = rows
          .map(
            (r) => `
              <div class="tree-row">
                <div>
                  ${r.ok ? '<span class="c-green">[✔]</span>' : '<span class="c-gray">[ ]</span>'}
                  <strong class="c-amber">${escapeHtml(r.name)}</strong>
                </div>
                <span class="c-gray">${escapeHtml(r.desc)}</span>
              </div>
            `
          )
          .join("");
      }
    } catch (_) {}
  }

  function renderCheatSheets() {
    const root = document.getElementById("cheatsheet-cards");
    if (!root) return;
    root.innerHTML = CHEAT_SHEETS.map(
      (group) => `
        <div class="cheat-card">
          <div class="cheat-title">${escapeHtml(group.title)}</div>
          ${group.items
            .map(
              (item) => `
                <div class="cheat-item">
                  <button class="cheat-cmd-btn" data-cmd="${escapeHtml(item.cmd)}&#13;">$ ${escapeHtml(item.cmd)}</button>
                  <div class="cheat-desc">${escapeHtml(item.desc)}</div>
                </div>
              `
            )
            .join("")}
        </div>
      `
    ).join("");

    root.querySelectorAll(".cheat-cmd-btn").forEach((btn) => {
      btn.addEventListener("click", () => sendCommandToTerminal(btn.dataset.cmd));
    });
  }

  // Bind UI events
  tabs.forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.querySelectorAll(".cmd-chip").forEach((btn) => {
    btn.addEventListener("click", () => sendCommandToTerminal(btn.dataset.cmd));
  });

  document.querySelectorAll(".key-btn").forEach((btn) => {
    btn.addEventListener("pointerdown", (e) => {
      // Keep focus on terminal so mobile virtual keyboard stays open
      e.preventDefault();
    });

    btn.addEventListener("click", async () => {
      const mod = btn.dataset.mod;
      if (mod) {
        setModifier(mod, !modState[mod]);
        term?.focus();
        return;
      }

      if (btn.dataset.action === "paste") {
        try {
          const text = await navigator.clipboard.readText();
          if (text) sendRawToSocket(text);
        } catch (_) {
          term?.writeln("\r\n\x1b[33m// clipboard access blocked by browser — paste directly into terminal\x1b[0m");
        }
        term?.focus();
        return;
      }

      if (btn.dataset.seq !== undefined) {
        sendRawToSocket(btn.dataset.seq);
      }
      term?.focus();
    });
  });

  document.querySelectorAll(".refresh-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const t = btn.dataset.target;
      if (t === "containers") refreshStatus();
      if (t === "logs") refreshLogs();
      if (t === "config" || t === "access") refreshConfig();
    });
  });

  toggleSidebarBtn?.addEventListener("click", () => {
    sidebarEl.classList.toggle("collapsed");
    setTimeout(() => fitAddon?.fit(), 50);
  });

  clearBtn?.addEventListener("click", () => {
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send("clear\r");
    } else if (term) {
      term.clear();
    }
    term?.focus();
  });

  reconnectBtn?.addEventListener("click", () => {
    term?.reset();
    connectWebSocket();
  });
  modalCloseBtn?.addEventListener("click", () => fileModal.classList.add("hidden"));
  fileModal?.addEventListener("click", (e) => {
    if (e.target === fileModal) fileModal.classList.add("hidden");
  });

  // Boot
  initTerminal();
  renderCheatSheets();
  refreshStatus();
  refreshConfig();
  setInterval(refreshStatus, 10000);
})();
