(() => {
  "use strict";

  const state = {
    sales: [],
    deliveries: [],
    customers: [],
    pipelineRuns: [],
    salesChart: null,
    deliveryChart: null,
    session: { authenticated: false, auth_enabled: false },
  };

  const tableState = {};
  const numberFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });
  const dateFormat = new Intl.DateTimeFormat(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });

  const startInput = document.querySelector("#start-date");
  const endInput = document.querySelector("#end-date");
  const dateForm = document.querySelector("#date-filter");
  const notice = document.querySelector("#notice");
  const loginOverlay = document.querySelector("#login-overlay");

  function isoDate(date) {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");
    return `${year}-${month}-${day}`;
  }

  function setNotice(message) {
    notice.textContent = message;
    notice.hidden = !message;
  }

  function setText(selector, value) {
    const element = document.querySelector(selector);
    if (element) element.textContent = value;
  }

  function clear(element) {
    element.replaceChildren();
  }

  function queryString() {
    const params = new URLSearchParams();
    if (startInput.value) params.set("start_date", startInput.value);
    if (endInput.value) params.set("end_date", endInput.value);
    return params.toString();
  }

  async function requestJson(path, options = {}) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 12000);
    try {
      const response = await fetch(path, {
        ...options,
        credentials: "same-origin",
        headers: {
          Accept: "application/json",
          ...(options.body ? { "Content-Type": "application/json" } : {}),
          ...(options.headers || {}),
        },
        signal: controller.signal,
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        const message =
          body?.error?.message ||
          body?.detail?.message ||
          body?.detail ||
          `Request failed (${response.status})`;
        throw new Error(typeof message === "string" ? message : "Request failed");
      }
      return body;
    } finally {
      window.clearTimeout(timeout);
    }
  }

  function getJson(path) {
    return requestJson(path);
  }

  function postJson(path, payload) {
    return requestJson(path, {
      method: "POST",
      body: payload ? JSON.stringify(payload) : undefined,
    });
  }

  function formatMoney(value, currency) {
    const amount = Number(value || 0);
    if (!Number.isFinite(amount)) return "—";
    try {
      return new Intl.NumberFormat(undefined, {
        style: "currency",
        currency: currency || "USD",
        maximumFractionDigits: 2,
      }).format(amount);
    } catch {
      return `${currency || ""} ${amount.toFixed(2)}`.trim();
    }
  }

  function formatDate(value) {
    if (!value) return "—";
    const date = new Date(value);
    return Number.isNaNaN(date.getTime()) ? value : dateFormat.format(date);
  }

  function selectCurrency(rows) {
    return rows.find((row) => row.currency_code === "USD") || rows[0] || null;
  }

  function initializeDates() {
    const today = new Date();
    const start = new Date(today);
    start.setDate(start.getDate() - 29);
    startInput.value = isoDate(start);
    endInput.value = isoDate(today);
  }

  function applyPreset(preset) {
    const today = new Date();
    if (preset === "all") {
      startInput.value = "1900-01-01";
    } else {
      const start = new Date(today);
      start.setDate(start.getDate() - (Number(preset) - 1));
      startInput.value = isoDate(start);
    }
    endInput.value = isoDate(today);
    document.querySelectorAll("[data-preset]").forEach((button) => {
      button.classList.toggle("active", button.dataset.preset === preset);
    });
    refresh();
  }

  function renderMetrics(metrics) {
    const sale = selectCurrency(metrics.sales);
    const delivery = selectCurrency(metrics.deliveries);
    const currencies = new Set([
      ...(metrics.sales || []).map((row) => row.currency_code),
      ...(metrics.deliveries || []).map((row) => row.currency_code),
    ]);
    setText("#sales-total", sale ? formatMoney(sale.net_sales, sale.currency_code) : "—");
    setText(
      "#sales-currency",
      currencies.size > 1
        ? "Showing one currency"
        : sale?.currency_code || "No sales in range",
    );
    setText("#orders-total", numberFormat.format(Number(sale?.order_line_count || 0)));
    setText(
      "#deliveries-total",
      numberFormat.format(Number(delivery?.delivery_attempts || 0)),
    );
    const attempts = Number(delivery?.delivery_attempts || 0);
    const delivered = Number(delivery?.delivered_attempts || 0);
    setText(
      "#delivery-rate",
      attempts ? `${((delivered / attempts) * 100).toFixed(1)}%` : "—",
    );
    setText(
      "#fulfillment-time",
      delivery?.avg_fulfillment_minutes == null
        ? "—"
        : Number(delivery.avg_fulfillment_minutes).toFixed(1),
    );
    setText("#period-label", `${formatDate(metrics.start_date)} — ${formatDate(metrics.end_date)}`);
  }

  function pipelineStatus(pipeline) {
    const name = String(pipeline.pipeline_name || "");
    if (name === "seed_data") return "seed";
    return String(pipeline.health_status || "unknown").toLowerCase();
  }

  function renderPipelineRows(container, rows) {
    clear(container);
    if (!rows.length) {
      const empty = document.createElement("p");
      empty.className = "empty-state";
      empty.textContent = "No ETL runs or watermarks have been recorded.";
      container.append(empty);
      return;
    }
    rows.forEach((pipeline) => {
      const row = document.createElement("div");
      row.className = "pipeline-row";
      const description = document.createElement("div");
      const name = document.createElement("div");
      name.className = "pipeline-name";
      name.textContent = pipeline.pipeline_name || "Pipeline";
      const source = document.createElement("div");
      source.className = "pipeline-source";
      source.textContent = pipeline.source_system || "Unknown source";
      const time = document.createElement("div");
      time.className = "pipeline-time";
      time.textContent =
        pipeline.pipeline_name === "seed_data"
          ? "Seed-only control run — no source watermark"
          : pipeline.watermark_updated_at
            ? `Updated ${formatDate(pipeline.watermark_updated_at)}`
            : "No successful watermark";
      description.append(name, source, time);
      const status = document.createElement("span");
      const value = pipelineStatus(pipeline);
      status.className = `pipeline-status status-${value.replace(/[^a-z_]/g, "")}`;
      status.textContent =
        value === "seed" ? "seed only" : value.replaceAll("_", " ");
      row.append(description, status);
      container.append(row);
    });
  }

  function renderPipelines(rows) {
    renderPipelineRows(document.querySelector("#pipeline-list"), rows);
    renderPipelineRows(document.querySelector("#quality-pipeline-list"), rows);
    document.querySelector("#seed-data-callout").hidden = !rows.some(
      (pipeline) => pipeline.pipeline_name === "seed_data",
    );
    setText("#health-updated", `Checked ${new Date().toLocaleTimeString()}`);
  }

  function makeCell(row, value, className = "") {
    const cell = document.createElement("td");
    if (className) cell.className = className;
    cell.textContent = value == null || value === "" ? "—" : String(value);
    row.append(cell);
  }

  function renderTable(container, headers, rows, emptyMessage) {
    clear(container);
    if (!rows.length) {
      const empty = document.createElement("p");
      empty.className = "empty-state";
      empty.textContent = emptyMessage;
      container.append(empty);
      return;
    }
    const table = document.createElement("table");
    const head = document.createElement("thead");
    const headerRow = document.createElement("tr");
    headers.forEach((label) => {
      const cell = document.createElement("th");
      cell.textContent = label;
      headerRow.append(cell);
    });
    head.append(headerRow);
    const body = document.createElement("tbody");
    rows.forEach((values) => {
      const row = document.createElement("tr");
      values.forEach((value, index) => {
        makeCell(row, value, index > 1 ? "numeric" : "");
      });
      body.append(row);
    });
    table.append(head, body);
    container.append(table);
  }

  function tableRows(key) {
    const table = tableState[key];
    if (!table) return [];
    const query = (table.query || "").trim().toLowerCase();
    if (!query) return table.rows;
    return table.rows.filter((row) =>
      row.some((value) => String(value ?? "").toLowerCase().includes(query)),
    );
  }

  function renderStoredTable(key) {
    const table = tableState[key];
    if (!table) return;
    renderTable(
      table.container,
      table.headers,
      tableRows(key),
      table.emptyMessage,
    );
  }

  function setTable(key, container, headers, rows, emptyMessage) {
    tableState[key] = {
      container,
      headers,
      rows,
      emptyMessage,
      query: tableState[key]?.query || "",
    };
    renderStoredTable(key);
  }

  function csvEscape(value) {
    const text = value == null ? "" : String(value);
    return /[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  }

  function exportCsv(key, filename) {
    const table = tableState[key];
    if (!table) return;
    const rows = tableRows(key);
    if (!rows.length) {
      setNotice(`No ${key} rows are available to export.`);
      return;
    }
    const csv = [
      table.headers.map(csvEscape).join(","),
      ...rows.map((row) => row.map(csvEscape).join(",")),
    ].join("\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
    URL.revokeObjectURL(url);
  }

  function renderSales(summary) {
    state.sales = summary.items;
    const rows = summary.items.map((item) => [
      formatDate(item.sale_date),
      item.product_name,
      item.warehouse_name,
      numberFormat.format(Number(item.order_line_count || 0)),
      numberFormat.format(Number(item.units_sold || 0)),
      formatMoney(item.net_sales, item.currency_code),
    ]);
    setTable(
      "sales",
      document.querySelector("#sales-table"),
      ["Date", "Product", "Warehouse", "Order lines", "Units", "Net sales"],
      rows,
      "No sales found for this period.",
    );
    renderSalesChart(summary.items);
  }

  function renderDeliveries(summary) {
    state.deliveries = summary.items;
    const rows = summary.items.map((item) => [
      formatDate(item.delivery_date),
      item.warehouse_name,
      item.delivery_status,
      numberFormat.format(Number(item.delivery_attempts || 0)),
      numberFormat.format(Number(item.delivered_attempts || 0)),
      formatMoney(item.total_delivery_fees, item.currency_code),
    ]);
    setTable(
      "deliveries",
      document.querySelector("#deliveries-table"),
      ["Date", "Warehouse", "Status", "Attempts", "Delivered", "Fees"],
      rows,
      "No deliveries found for this period.",
    );
    renderDeliveryChart(summary.items);
    const preview = summary.items.slice(0, 8).map((item) => [
      formatDate(item.delivery_date),
      item.warehouse_name,
      item.delivery_status,
      numberFormat.format(Number(item.delivered_attempts || 0)),
      formatMoney(item.total_delivery_fees, item.currency_code),
    ]);
    renderTable(
      document.querySelector("#delivery-breakdown"),
      ["Date", "Warehouse", "Status", "Delivered", "Fees"],
      preview,
      "No deliveries found for this period.",
    );
  }

  function renderCustomers(customers) {
    state.customers = customers;
    const rows = customers.map((customer) => [
      customer.customer_label,
      customer.email_masked,
      customer.phone_masked,
      [customer.city, customer.region, customer.country].filter(Boolean).join(", "),
    ]);
    setTable(
      "customers",
      document.querySelector("#customer-table"),
      ["Customer", "Masked email", "Masked phone", "Location"],
      rows,
      "No masked customer rows are available.",
    );
  }

  function canvasContext(canvas) {
    const rect = canvas.getBoundingClientRect();
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.max(320, rect.width * ratio);
    canvas.height = Math.max(240, rect.height * ratio);
    const context = canvas.getContext("2d");
    context.scale(ratio, ratio);
    return { context, width: rect.width, height: rect.height };
  }

  function drawEmpty(canvas, message) {
    const { context, width, height } = canvasContext(canvas);
    context.clearRect(0, 0, width, height);
    context.fillStyle = getComputedStyle(document.body).getPropertyValue("--muted");
    context.font = "12px system-ui";
    context.textAlign = "center";
    context.fillText(message, width / 2, height / 2);
  }

  function renderSalesChart(items) {
    const canvas = document.querySelector("#sales-chart");
    state.salesChart = items;
    const grouped = new Map();
    items.forEach((item) => {
      const key = item.sale_date;
      grouped.set(key, (grouped.get(key) || 0) + Number(item.net_sales || 0));
    });
    const entries = [...grouped.entries()].sort(([a], [b]) => a.localeCompare(b));
    if (!entries.length) {
      drawEmpty(canvas, "No sales trend in this period");
      return;
    }
    const { context, width, height } = canvasContext(canvas);
    context.clearRect(0, 0, width, height);
    const padding = { top: 16, right: 16, bottom: 34, left: 52 };
    const chartWidth = width - padding.left - padding.right;
    const chartHeight = height - padding.top - padding.bottom;
    const values = entries.map(([, value]) => value);
    const max = Math.max(...values, 1);
    const color = getComputedStyle(document.body).getPropertyValue("--teal").trim();
    const muted = getComputedStyle(document.body).getPropertyValue("--muted").trim();
    context.strokeStyle = getComputedStyle(document.body).getPropertyValue("--line").trim();
    context.lineWidth = 1;
    for (let index = 0; index <= 4; index += 1) {
      const y = padding.top + (chartHeight * index) / 4;
      context.beginPath();
      context.moveTo(padding.left, y);
      context.lineTo(width - padding.right, y);
      context.stroke();
    }
    context.strokeStyle = color;
    context.lineWidth = 2.5;
    context.beginPath();
    entries.forEach(([date, value], index) => {
      const x = padding.left + (chartWidth * index) / Math.max(entries.length - 1, 1);
      const y = padding.top + chartHeight - (value / max) * chartHeight;
      if (index === 0) context.moveTo(x, y);
      else context.lineTo(x, y);
    });
    context.stroke();
    context.fillStyle = color;
    entries.forEach(([date, value], index) => {
      const x = padding.left + (chartWidth * index) / Math.max(entries.length - 1, 1);
      const y = padding.top + chartHeight - (value / max) * chartHeight;
      context.beginPath();
      context.arc(x, y, 3.2, 0, Math.PI * 2);
      context.fill();
    });
    context.fillStyle = muted;
    context.font = "10px system-ui";
    context.textAlign = "center";
    const labelStep = Math.max(1, Math.ceil(entries.length / 6));
    entries.forEach(([date], index) => {
      if (index % labelStep !== 0 && index !== entries.length - 1) return;
      const x = padding.left + (chartWidth * index) / Math.max(entries.length - 1, 1);
      context.fillText(date.slice(5), x, height - 10);
    });
    setText("#sales-trend-caption", `${entries.length} active day${entries.length === 1 ? "" : "s"}`);
  }

  function renderDeliveryChart(items) {
    const canvas = document.querySelector("#delivery-chart");
    state.deliveryChart = items;
    const grouped = new Map();
    items.forEach((item) => {
      const key = item.warehouse_name || "Unknown";
      grouped.set(key, (grouped.get(key) || 0) + Number(item.delivery_attempts || 0));
    });
    const entries = [...grouped.entries()].sort((a, b) => b[1] - a[1]).slice(0, 8);
    if (!entries.length) {
      drawEmpty(canvas, "No delivery breakdown in this period");
      return;
    }
    const { context, width, height } = canvasContext(canvas);
    context.clearRect(0, 0, width, height);
    const padding = { top: 14, right: 12, bottom: 34, left: 40 };
    const chartWidth = width - padding.left - padding.right;
    const chartHeight = height - padding.top - padding.bottom;
    const max = Math.max(...entries.map(([, value]) => value), 1);
    const color = getComputedStyle(document.body).getPropertyValue("--teal").trim();
    const muted = getComputedStyle(document.body).getPropertyValue("--muted").trim();
    const slot = chartWidth / entries.length;
    const barWidth = Math.max(12, Math.min(52, slot * .56));
    entries.forEach(([label, value], index) => {
      const x = padding.left + slot * index + (slot - barWidth) / 2;
      const barHeight = (value / max) * chartHeight;
      const y = padding.top + chartHeight - barHeight;
      context.fillStyle = color;
      context.fillRect(x, y, barWidth, barHeight);
      context.fillStyle = muted;
      context.font = "9px system-ui";
      context.textAlign = "center";
      context.fillText(String(value), x + barWidth / 2, y - 5);
      context.fillText(label.slice(0, 9), x + barWidth / 2, height - 10);
    });
    const legend = document.querySelector("#delivery-chart-legend");
    clear(legend);
    entries.slice(0, 4).forEach(([label]) => {
      const item = document.createElement("span");
      item.className = "legend-item";
      const swatch = document.createElement("span");
      swatch.className = "legend-swatch";
      swatch.style.background = color;
      item.append(swatch, document.createTextNode(label));
      legend.append(item);
    });
  }

  function renderPipelineRuns(rows) {
    state.pipelineRuns = rows;
    const tableRows = rows.map((run) => [
      run.pipeline_name,
      run.source_system,
      run.status,
      formatDate(run.started_at),
      numberFormat.format(Number(run.rows_extracted || 0)),
      numberFormat.format(Number(run.rows_loaded || 0)),
      numberFormat.format(Number(run.quality_error_count || 0)),
      numberFormat.format(Number(run.quarantined_row_count || 0)),
      run.error_code || "—",
    ]);
    setTable(
      "pipeline-runs",
      document.querySelector("#pipeline-runs-table"),
      ["Pipeline", "Source", "Status", "Started", "Extracted", "Loaded", "DQ errors", "Quarantined", "Error"],
      tableRows,
      "No pipeline runs are available.",
    );
    const latest = rows[0];
    setText("#latest-run-status", latest?.status || "—");
    setText(
      "#latest-run-time",
      latest ? `Started ${formatDate(latest.started_at)}` : "No run loaded",
    );
    setText(
      "#quality-error-total",
      numberFormat.format(rows.reduce((sum, run) => sum + Number(run.quality_error_count || 0), 0)),
    );
    setText(
      "#quarantined-total",
      numberFormat.format(rows.reduce((sum, run) => sum + Number(run.quarantined_row_count || 0), 0)),
    );
    setText(
      "#loaded-row-total",
      numberFormat.format(rows.reduce((sum, run) => sum + Number(run.rows_loaded || 0), 0)),
    );
  }

  function setSession(session) {
    state.session = session;
    const profile = document.querySelector("#session-profile");
    const loginButton = document.querySelector("#login-button");
    const logoutButton = document.querySelector("#logout-button");
    if (session.authenticated) {
      profile.hidden = false;
      loginButton.hidden = true;
      logoutButton.hidden = false;
      setText("#session-user", session.user);
      setText("#session-role", session.role);
    } else {
      profile.hidden = true;
      loginButton.hidden = false;
      logoutButton.hidden = true;
    }
  }

  function showLogin() {
    loginOverlay.hidden = false;
    document.querySelector("#login-username").focus();
  }

  function hideLogin() {
    loginOverlay.hidden = true;
    document.querySelector("#login-error").hidden = true;
  }

  async function loadSession() {
    try {
      const session = await getJson("/api/auth/me");
      setSession(session);
      if (session.auth_enabled && !session.authenticated) showLogin();
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Unable to check session.");
    }
  }

  async function login(event) {
    event.preventDefault();
    const errorElement = document.querySelector("#login-error");
    const username = document.querySelector("#login-username").value.trim();
    const password = document.querySelector("#login-password").value;
    errorElement.hidden = true;
    try {
      const session = await postJson("/api/auth/login", { username, password });
      setSession(session);
      hideLogin();
      document.querySelector("#login-password").value = "";
    } catch (error) {
      errorElement.textContent =
        error instanceof Error ? error.message : "Unable to sign in.";
      errorElement.hidden = false;
    }
  }

  async function logout() {
    try {
      await postJson("/api/auth/logout");
      setSession({ authenticated: false, auth_enabled: true });
      showLogin();
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Unable to log out.");
    }
  }

  async function refresh() {
    setNotice("");
    if (startInput.value && endInput.value && startInput.value > endInput.value) {
      setNotice("The start date must be on or before the end date.");
      return;
    }
    const query = queryString();
    try {
      const [metrics, pipelines, runs, sales, deliveries, customers] =
        await Promise.all([
          getJson(`/api/metrics?${query}`),
          getJson("/api/health/pipelines"),
          getJson("/api/health/runs?limit=20"),
          getJson(`/api/sales/summary?${query}&limit=100`),
          getJson(`/api/deliveries/summary?${query}&limit=100`),
          getJson("/api/analytics/customers?limit=100"),
        ]);
      renderMetrics(metrics);
      renderPipelines(pipelines.items);
      renderPipelineRuns(runs.items);
      renderSales(sales);
      renderDeliveries(deliveries);
      renderCustomers(customers.items);
      setText("#last-refreshed", `Refreshed ${new Date().toLocaleTimeString()}`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Unable to load dashboard data.");
    }
  }

  function activateSection(sectionId) {
    document.querySelectorAll(".view-section").forEach((section) => {
      section.hidden = section.id !== sectionId;
    });
    document.querySelectorAll(".nav-link").forEach((link) => {
      link.classList.toggle("active", link.dataset.section === sectionId);
    });
    const labels = {
      overview: "Overview",
      "sales-deliveries": "Sales & Deliveries",
      customers: "Customers",
      "etl-quality": "ETL & Quality",
    };
    setText("#view-title", labels[sectionId] || "Overview");
    document.querySelector("#sidebar").classList.remove("open");
  }

  function initializeTheme() {
    const saved = localStorage.getItem("ccs-theme");
    const theme =
      saved || (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    document.documentElement.dataset.theme = theme;
  }

  function toggleTheme() {
    const next =
      document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("ccs-theme", next);
    if (state.salesChart) renderSalesChart(state.salesChart);
    if (state.deliveryChart) renderDeliveryChart(state.deliveryChart);
  }

  dateForm.addEventListener("submit", (event) => {
    event.preventDefault();
    refresh();
  });
  document.querySelectorAll("[data-preset]").forEach((button) => {
    button.addEventListener("click", () => applyPreset(button.dataset.preset));
  });
  document.querySelector("#refresh-button").addEventListener("click", refresh);
  document.querySelector("#theme-toggle").addEventListener("click", toggleTheme);
  document.querySelector("#sidebar-toggle").addEventListener("click", () => {
    document.querySelector("#sidebar").classList.toggle("open");
  });
  document.querySelectorAll(".nav-link").forEach((link) => {
    link.addEventListener("click", (event) => {
      event.preventDefault();
      activateSection(link.dataset.section);
    });
  });
  document.querySelector("#login-form").addEventListener("submit", login);
  document.querySelector("#login-button").addEventListener("click", showLogin);
  document.querySelector("#logout-button").addEventListener("click", logout);
  document.querySelector("#login-cancel").addEventListener("click", hideLogin);
  document.querySelectorAll("[data-export]").forEach((button) => {
    button.addEventListener("click", () => {
      exportCsv(button.dataset.export, `ccs-${button.dataset.export}.csv`);
    });
  });
  [
    ["sales", "#sales-search"],
    ["deliveries", "#delivery-search"],
    ["customers", "#customer-search"],
  ].forEach(([key, selector]) => {
    document.querySelector(selector).addEventListener("input", (event) => {
      if (tableState[key]) tableState[key].query = event.target.value;
      renderStoredTable(key);
    });
  });
  window.addEventListener("resize", () => {
    if (state.salesChart) renderSalesChart(state.salesChart);
    if (state.deliveryChart) renderDeliveryChart(state.deliveryChart);
  });

  initializeTheme();
  initializeDates();
  activateSection("overview");
  loadSession();
  refresh();
})();
