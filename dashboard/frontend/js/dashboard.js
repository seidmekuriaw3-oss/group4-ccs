(() => {
  "use strict";

  const state = {
    sales: [],
    deliveries: [],
    customers: [],
    pipelineRuns: [],
    salesChart: null,
    deliveryChart: null,
    unitsChart: null,
    deliveryDonutChart: null,
    salesChartPoints: [],
    deliveryChartPoints: [],
    chartFilter: null,
    session: { authenticated: false, auth_enabled: false },
  };

  const tableState = {};
  let refreshInFlight = false;
  const tableContainerSelectors = {
    sales: "#sales-table",
    deliveries: "#deliveries-table",
    "delivery-breakdown": "#delivery-breakdown",
    customers: "#customer-table",
    "customer-history": "#customer-history-table",
    "pipeline-runs": "#pipeline-runs-table",
    "quality-breakdown": "#quality-breakdown-table",
  };
  const numberFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });
  const decimalFormat = new Intl.NumberFormat(undefined, {
    maximumFractionDigits: 2,
  });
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
    return Number.isNaN(date.getTime()) ? value : dateFormat.format(date);
  }

  function formatDateTime(value) {
    if (!value) return "—";
    const date = new Date(value);
    return Number.isNaN(date.getTime())
      ? value
      : new Intl.DateTimeFormat(undefined, {
          year: "numeric",
          month: "short",
          day: "numeric",
          hour: "2-digit",
          minute: "2-digit",
        }).format(date);
  }

  function isOpenEffectiveTo(value) {
    return (
      value === "infinity" ||
      (typeof value === "string" && value.startsWith("9999-12-31"))
    );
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
    const previousSale = selectCurrency(metrics.previous?.sales);
    const previousDelivery = selectCurrency(metrics.previous?.deliveries);
    const currentRate = attempts ? (delivered / attempts) * 100 : null;
    const previousAttempts = Number(previousDelivery?.delivery_attempts || 0);
    const previousDelivered = Number(previousDelivery?.delivered_attempts || 0);
    const previousRate = previousAttempts
      ? (previousDelivered / previousAttempts) * 100
      : null;
    setDelta("#sales-delta", Number(sale?.net_sales), Number(previousSale?.net_sales));
    setDelta(
      "#orders-delta",
      Number(sale?.order_line_count),
      Number(previousSale?.order_line_count),
    );
    setDelta(
      "#deliveries-delta",
      attempts,
      Number(previousDelivery?.delivery_attempts),
    );
    setDelta("#delivery-rate-delta", currentRate, previousRate, true);
  }

  function setDelta(selector, current, previous, percentagePoints = false) {
    const element = document.querySelector(selector);
    if (!element) return;
    if (
      !Number.isFinite(current) ||
      !Number.isFinite(previous) ||
      previous === 0
    ) {
      element.hidden = true;
      return;
    }
    const delta = percentagePoints
      ? current - previous
      : ((current - previous) / previous) * 100;
    element.hidden = false;
    element.className = `delta-badge ${
      delta > 0 ? "delta-positive" : delta < 0 ? "delta-negative" : "delta-neutral"
    }`;
    const direction = delta > 0 ? "↑" : delta < 0 ? "↓" : "→";
    const value = Math.abs(delta).toFixed(1);
    element.textContent = `${direction} ${value}${percentagePoints ? " pts" : "%"}`;
    element.title = "Period-over-period change";
  }

  function setChartFilter(message, kind, value, previousRange = null) {
    state.chartFilter = { kind, value, previousRange };
    setText("#chart-filter-text", message);
    document.querySelector("#chart-filter-status").hidden = false;
  }

  function focusSalesDate(point) {
    const previousRange = state.chartFilter?.previousRange || {
      start: startInput.value,
      end: endInput.value,
    };
    startInput.value = point.filterValue;
    endInput.value = point.filterValue;
    document.querySelectorAll("[data-preset]").forEach((button) => {
      button.classList.remove("active");
    });
    setChartFilter(
      `Sales focused on ${point.label}.`,
      "date",
      point.filterValue,
      previousRange,
    );
    refresh();
  }

  function filterDeliveryWarehouse(label) {
    const search = document.querySelector("#delivery-search");
    search.value = label;
    if (tableState.deliveries) tableState.deliveries.query = label;
    renderStoredTable("deliveries");
    setChartFilter(
      `Delivery table filtered to ${label}.`,
      "warehouse",
      label,
    );
    activateSection("sales-deliveries");
    document.querySelector("#deliveries-table").scrollIntoView({
      behavior: "smooth",
      block: "start",
    });
  }

  function clearChartFilter() {
    const filter = state.chartFilter;
    if (!filter) return;
    state.chartFilter = null;
    document.querySelector("#chart-filter-status").hidden = true;
    if (filter.kind === "date" && filter.previousRange) {
      startInput.value = filter.previousRange.start;
      endInput.value = filter.previousRange.end;
      refresh();
    } else if (filter.kind === "warehouse") {
      const search = document.querySelector("#delivery-search");
      search.value = "";
      if (tableState.deliveries) tableState.deliveries.query = "";
      renderStoredTable("deliveries");
    }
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

  function renderState(container, type, message) {
    clear(container);
    const stateCard = document.createElement("div");
    stateCard.className = `state-card state-${type}`;
    const icon = document.createElement("span");
    icon.className = "state-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = type === "error" ? "!" : "—";
    const title = document.createElement("strong");
    title.textContent =
      type === "error" ? "Data unavailable" : "No rows to display";
    const description = document.createElement("p");
    description.textContent = message;
    stateCard.append(icon, title, description);
    container.append(stateCard);
  }

  function renderTable(container, headers, rows, emptyMessage, options = {}) {
    clear(container);
    if (!rows.length) {
      renderState(container, "empty", emptyMessage);
      return;
    }
    const table = document.createElement("table");
    const head = document.createElement("thead");
    const headerRow = document.createElement("tr");
    headers.forEach((label, index) => {
      const cell = document.createElement("th");
      if (options.sortable) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "sort-button";
        button.textContent = label;
        button.addEventListener("click", () => options.onSort(index));
        const active = options.sortColumn === index;
        cell.setAttribute(
          "aria-sort",
          active
            ? options.sortDirection === "asc"
              ? "ascending"
              : "descending"
            : "none",
        );
        const indicator = document.createElement("span");
        indicator.className = "sort-indicator";
        indicator.textContent = active
          ? options.sortDirection === "asc"
            ? " ↑"
            : " ↓"
          : " ↕";
        button.append(indicator);
        cell.append(button);
      } else {
        cell.textContent = label;
      }
      headerRow.append(cell);
    });
    if (options.actionColumn) {
      const cell = document.createElement("th");
      cell.textContent = options.actionColumn.label;
      headerRow.append(cell);
    }
    head.append(headerRow);
    const body = document.createElement("tbody");
    rows.forEach((values) => {
      const row = document.createElement("tr");
      values.forEach((value, index) => {
        makeCell(row, value, index > 1 ? "numeric" : "");
      });
      if (options.actionColumn) {
        const cell = document.createElement("td");
        const action = options.actionColumn.render(values);
        if (action) cell.append(action);
        row.append(cell);
      }
      body.append(row);
    });
    table.append(head, body);
    container.append(table);
    if (options.pagination) {
      const footer = document.createElement("div");
      footer.className = "table-footer";
      const count = document.createElement("span");
      count.className = "table-count";
      const first = options.pagination.start + 1;
      const last = options.pagination.end;
      count.textContent =
        options.pagination.total === 0
          ? "0 rows"
          : `${first}-${last} of ${options.pagination.total} rows`;
      const controls = document.createElement("div");
      controls.className = "table-pagination";
      const previous = document.createElement("button");
      previous.type = "button";
      previous.className = "button button-quiet";
      previous.textContent = "Previous";
      previous.disabled = options.pagination.page <= 1;
      previous.addEventListener("click", () =>
        options.pagination.onPage(options.pagination.page - 1),
      );
      const page = document.createElement("span");
      page.textContent = `Page ${options.pagination.page} of ${options.pagination.pageCount}`;
      const next = document.createElement("button");
      next.type = "button";
      next.className = "button button-quiet";
      next.textContent = "Next";
      next.disabled =
        options.pagination.page >= options.pagination.pageCount;
      next.addEventListener("click", () =>
        options.pagination.onPage(options.pagination.page + 1),
      );
      controls.append(previous, page, next);
      footer.append(count, controls);
      container.append(footer);
    }
  }

  function comparableValue(value) {
    const text = value == null ? "" : String(value).trim();
    if (!text || text === "—") return null;
    const dateLike =
      /^\d{4}-\d{2}-\d{2}/.test(text) ||
      /^[A-Za-z]{3}\s+\d{1,2},?\s+\d{4}/.test(text) ||
      /^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}/.test(text);
    if (dateLike) {
      const timestamp = Date.parse(text);
      if (!Number.isNaN(timestamp)) return { type: "number", value: timestamp };
    }
    const numericText = text.replaceAll(",", "").replace(/[^\d.+-]/g, "");
    if (
      numericText &&
      /^[-+]?(?:\d+\.?\d*|\.\d+)$/.test(numericText) &&
      !/[A-Za-z]/.test(text)
    ) {
      return { type: "number", value: Number(numericText) };
    }
    return { type: "text", value: text.toLowerCase() };
  }

  function compareRows(left, right) {
    const leftValue = comparableValue(left);
    const rightValue = comparableValue(right);
    if (!leftValue && !rightValue) return 0;
    if (!leftValue) return 1;
    if (!rightValue) return -1;
    if (leftValue.type === "number" && rightValue.type === "number") {
      return leftValue.value - rightValue.value;
    }
    return String(leftValue.value).localeCompare(String(rightValue.value));
  }

  function tableRows(key) {
    const table = tableState[key];
    if (!table) return [];
    const query = (table.query || "").trim().toLowerCase();
    const rows = query
      ? table.rows.filter((row) =>
          row.some((value) =>
            String(value ?? "").toLowerCase().includes(query),
          ),
        )
      : [...table.rows];
    if (table.sortColumn == null) return rows;
    rows.sort((left, right) => {
      const comparison = compareRows(
        left[table.sortColumn],
        right[table.sortColumn],
      );
      return table.sortDirection === "desc" ? -comparison : comparison;
    });
    return rows;
  }

  function renderStoredTable(key) {
    const table = tableState[key];
    if (!table) return;
    if (table.error) {
      renderState(table.container, "error", table.error);
      return;
    }
    const rows = tableRows(key);
    const pageSize = table.pageSize || 10;
    const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
    table.page = Math.min(Math.max(1, table.page || 1), pageCount);
    const start = (table.page - 1) * pageSize;
    const pageRows = rows.slice(start, start + pageSize);
    const emptyMessage = table.query
      ? "No rows match your search."
      : table.emptyMessage;
    renderTable(
      table.container,
      table.headers,
      pageRows,
      emptyMessage,
      {
        actionColumn: table.actionColumn,
        sortable: true,
        sortColumn: table.sortColumn,
        sortDirection: table.sortDirection,
        onSort: (column) => {
          if (table.sortColumn === column) {
            table.sortDirection =
              table.sortDirection === "asc" ? "desc" : "asc";
          } else {
            table.sortColumn = column;
            table.sortDirection = "asc";
          }
          table.page = 1;
          renderStoredTable(key);
        },
        pagination: {
          start,
          end: Math.min(start + pageSize, rows.length),
          total: rows.length,
          page: table.page,
          pageCount,
          onPage: (page) => {
            table.page = page;
            renderStoredTable(key);
          },
        },
      },
    );
  }

  function setTable(key, container, headers, rows, emptyMessage, options = {}) {
    const previous = tableState[key];
    tableState[key] = {
      container,
      headers,
      rows,
      emptyMessage,
      actionColumn: options.actionColumn,
      query: previous?.query || "",
      sortColumn: previous?.sortColumn ?? null,
      sortDirection: previous?.sortDirection || "asc",
      page: previous?.page || 1,
      pageSize: previous?.pageSize || 10,
      error: null,
    };
    renderStoredTable(key);
  }

  function setTableError(key, message) {
    const table = tableState[key];
    if (table) {
      table.error = message;
      renderStoredTable(key);
      return;
    }
    const selector = tableContainerSelectors[key];
    const container = selector ? document.querySelector(selector) : null;
    if (container) renderState(container, "error", message);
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
    renderUnitsChart(summary.items);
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
    renderDeliveryDonut(summary.items);
    const preview = summary.items.slice(0, 8).map((item) => [
      formatDate(item.delivery_date),
      item.warehouse_name,
      item.delivery_status,
      numberFormat.format(Number(item.delivered_attempts || 0)),
      formatMoney(item.total_delivery_fees, item.currency_code),
    ]);
    setTable(
      "delivery-breakdown",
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
      {
        actionColumn: {
          label: "History",
          render: (row) => {
            const customer = state.customers.find(
              (item) => item.customer_label === row[0],
            );
            if (!customer) return null;
            const button = document.createElement("button");
            button.type = "button";
            button.className = "button button-quiet table-action";
            button.textContent = "View";
            button.addEventListener("click", () =>
              loadCustomerHistory(customer.customer_key, customer.customer_label),
            );
            return button;
          },
        },
      },
    );
  }

  async function loadCustomerHistory(customerKey, customerLabel) {
    const panel = document.querySelector("#customer-history-panel");
    const container = document.querySelector("#customer-history-table");
    setText("#customer-history-title", `${customerLabel} · version history`);
    panel.hidden = false;
    container.replaceChildren();
    const loading = document.createElement("p");
    loading.className = "empty-state";
    loading.textContent = "Loading SCD2 version history…";
    container.append(loading);
    try {
      const history = await getJson(
        `/api/analytics/customers/${customerKey}/history`,
      );
      const rows = history.items.map((item) => [
        formatDateTime(item.effective_from),
        isOpenEffectiveTo(item.effective_to)
          ? "Open"
          : formatDateTime(item.effective_to),
        item.is_current ? "Current" : "Historical",
      ]);
      setTable(
        "customer-history",
        container,
        ["Effective from", "Effective to", "Status"],
        rows,
        "No SCD2 history is available for this customer.",
      );
      panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (error) {
      const message = document.createElement("p");
      message.className = "empty-state";
      message.textContent =
        error instanceof Error ? error.message : "Unable to load customer history.";
      container.replaceChildren(message);
    }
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

  function bindChartTooltip(canvas, tooltip, points, onClick) {
    const nearestPoint = (event) => {
      const rect = canvas.getBoundingClientRect();
      const x = event.clientX - rect.left;
      const y = event.clientY - rect.top;
      let nearest = null;
      let nearestDistance = Infinity;
      points.forEach((point) => {
        const distance = Math.hypot(x - point.x, y - point.y);
        const isHit = point.hitTest
          ? point.hitTest(x, y)
          : distance <= (point.radius || 20);
        if (isHit && distance < nearestDistance) {
          nearest = point;
          nearestDistance = distance;
        }
      });
      return nearest
        ? { point: nearest, x, y }
        : null;
    };
    canvas.onmousemove = (event) => {
      const rect = canvas.getBoundingClientRect();
      const result = nearestPoint(event);
      if (!result) {
        tooltip.hidden = true;
        return;
      }
      const { point, x, y } = result;
      tooltip.replaceChildren();
      const label = document.createElement("strong");
      label.textContent = point.label;
      const value = document.createElement("span");
      value.textContent = point.value;
      tooltip.append(label, value);
      if (point.hint) {
        const hint = document.createElement("small");
        hint.textContent = point.hint;
        tooltip.append(hint);
      }
      tooltip.hidden = false;
      tooltip.style.left = `${Math.max(
        8,
        Math.min(rect.width - 178, x + 12),
      )}px`;
      tooltip.style.top = `${Math.max(8, y - 44)}px`;
    };
    canvas.onclick = (event) => {
      const result = nearestPoint(event);
      if (result && onClick) onClick(result.point);
    };
    canvas.onmouseleave = () => {
      tooltip.hidden = true;
    };
    canvas.style.cursor = points.length && onClick ? "pointer" : "default";
  }

  function renderSalesChart(items) {
    const canvas = document.querySelector("#sales-chart");
    const tooltip = document.querySelector("#sales-chart-tooltip");
    state.salesChart = items;
    state.salesChartPoints = [];
    const grouped = new Map();
    items.forEach((item) => {
      const key = item.sale_date;
      grouped.set(key, (grouped.get(key) || 0) + Number(item.net_sales || 0));
    });
    const entries = [...grouped.entries()].sort(([a], [b]) => a.localeCompare(b));
    if (!entries.length) {
      drawEmpty(canvas, "No sales trend in this period");
      bindChartTooltip(canvas, tooltip, [], null);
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
    const points = [];
    const currencyCode = items.every(
      (item) => item.currency_code === items[0]?.currency_code,
    )
      ? items[0]?.currency_code
      : null;
    entries.forEach(([date, value], index) => {
      const x = padding.left + (chartWidth * index) / Math.max(entries.length - 1, 1);
      const y = padding.top + chartHeight - (value / max) * chartHeight;
      context.beginPath();
      context.arc(x, y, 3.2, 0, Math.PI * 2);
      context.fill();
      points.push({
        x,
        y,
        radius: 18,
        label: formatDate(date),
        value: currencyCode
          ? formatMoney(value, currencyCode)
          : `${decimalFormat.format(value)} (mixed currencies)`,
        filterValue: date,
        hint: "Click to focus this date",
      });
    });
    state.salesChartPoints = points;
    bindChartTooltip(canvas, tooltip, points, focusSalesDate);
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

  function renderUnitsChart(items) {
    const canvas = document.querySelector("#units-chart");
    const tooltip = document.querySelector("#units-chart-tooltip");
    state.unitsChart = items;
    const grouped = new Map();
    items.forEach((item) => {
      const key = item.sale_date;
      grouped.set(key, (grouped.get(key) || 0) + Number(item.units_sold || 0));
    });
    const entries = [...grouped.entries()].sort(([a], [b]) => a.localeCompare(b));
    if (!entries.length) {
      drawEmpty(canvas, "No units trend in this period");
      bindChartTooltip(canvas, tooltip, [], null);
      return;
    }
    const { context, width, height } = canvasContext(canvas);
    context.clearRect(0, 0, width, height);
    const padding = { top: 16, right: 16, bottom: 34, left: 52 };
    const chartWidth = width - padding.left - padding.right;
    const chartHeight = height - padding.top - padding.bottom;
    const values = entries.map(([, value]) => value);
    const max = Math.max(...values, 1);
    const color = getComputedStyle(document.body).getPropertyValue("--teal-2").trim();
    const muted = getComputedStyle(document.body).getPropertyValue("--muted").trim();
    const line = getComputedStyle(document.body).getPropertyValue("--line").trim();
    context.strokeStyle = line;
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
    const points = [];
    entries.forEach(([date, value], index) => {
      const x = padding.left + (chartWidth * index) / Math.max(entries.length - 1, 1);
      const y = padding.top + chartHeight - (value / max) * chartHeight;
      if (index === 0) context.moveTo(x, y);
      else context.lineTo(x, y);
      points.push({
        x,
        y,
        radius: 18,
        label: formatDate(date),
        value: `${numberFormat.format(value)} units`,
        filterValue: date,
        hint: "Click to focus this date",
      });
    });
    context.stroke();
    context.fillStyle = color;
    points.forEach((point) => {
      context.beginPath();
      context.arc(point.x, point.y, 3.2, 0, Math.PI * 2);
      context.fill();
    });
    bindChartTooltip(canvas, tooltip, points, focusSalesDate);
    context.fillStyle = muted;
    context.font = "10px system-ui";
    context.textAlign = "center";
    const labelStep = Math.max(1, Math.ceil(entries.length / 6));
    entries.forEach(([date], index) => {
      if (index % labelStep !== 0 && index !== entries.length - 1) return;
      const x = padding.left + (chartWidth * index) / Math.max(entries.length - 1, 1);
      context.fillText(date.slice(5), x, height - 10);
    });
    setText(
      "#units-trend-caption",
      `${entries.length} active day${entries.length === 1 ? "" : "s"}`,
    );
  }

  function compactWarehouseLabel(label) {
    const warehouse = label.match(/^Warehouse\s*(\d+)$/i);
    if (warehouse) return `WH ${warehouse[1]}`;
    return label.length > 10 ? `${label.slice(0, 9)}…` : label;
  }

  function renderDeliveryChart(items) {
    const canvas = document.querySelector("#delivery-chart");
    const tooltip = document.querySelector("#delivery-chart-tooltip");
    state.deliveryChart = items;
    state.deliveryChartPoints = [];
    const grouped = new Map();
    items.forEach((item) => {
      const key = item.warehouse_name || "Unknown";
      grouped.set(key, (grouped.get(key) || 0) + Number(item.delivery_attempts || 0));
    });
    const entries = [...grouped.entries()].sort((a, b) => b[1] - a[1]).slice(0, 8);
    if (!entries.length) {
      drawEmpty(canvas, "No delivery breakdown in this period");
      bindChartTooltip(canvas, tooltip, [], null);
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
    const points = [];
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
      context.fillText(
        compactWarehouseLabel(label),
        x + barWidth / 2,
        height - 10,
      );
      points.push({
        x: x + barWidth / 2,
        y: y + barHeight / 2,
        radius: Math.max(22, slot / 2),
        label,
        value: `${numberFormat.format(value)} delivery attempts`,
        filterValue: label,
        hint: "Click to filter delivery table",
      });
    });
    state.deliveryChartPoints = points;
    bindChartTooltip(canvas, tooltip, points, (point) =>
      filterDeliveryWarehouse(point.filterValue),
    );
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

  function renderDeliveryDonut(items) {
    const canvas = document.querySelector("#delivery-donut-chart");
    const tooltip = document.querySelector("#delivery-donut-tooltip");
    state.deliveryDonutChart = items;
    const grouped = new Map();
    items.forEach((item) => {
      const key = item.warehouse_name || "Unknown";
      grouped.set(key, (grouped.get(key) || 0) + Number(item.delivery_attempts || 0));
    });
    const entries = [...grouped.entries()]
      .sort((a, b) => b[1] - a[1])
      .slice(0, 8);
    if (!entries.length) {
      drawEmpty(canvas, "No delivery share in this period");
      bindChartTooltip(canvas, tooltip, [], null);
      return;
    }
    const { context, width, height } = canvasContext(canvas);
    context.clearRect(0, 0, width, height);
    const cx = width / 2;
    const cy = height / 2 - 5;
    const outerRadius = Math.min(width, height) * .34;
    const innerRadius = outerRadius * .58;
    const total = entries.reduce((sum, [, value]) => sum + value, 0);
    const palette = [
      getComputedStyle(document.body).getPropertyValue("--teal").trim(),
      getComputedStyle(document.body).getPropertyValue("--teal-2").trim(),
      getComputedStyle(document.body).getPropertyValue("--green").trim(),
      getComputedStyle(document.body).getPropertyValue("--amber").trim(),
      getComputedStyle(document.body).getPropertyValue("--red").trim(),
      "#4d63bd",
      "#8757a5",
      "#cc6b2c",
    ];
    const points = [];
    let start = -Math.PI / 2;
    entries.forEach(([label, value], index) => {
      const angle = total ? (value / total) * Math.PI * 2 : 0;
      const end = start + angle;
      context.beginPath();
      context.arc(cx, cy, outerRadius, start, end);
      context.arc(cx, cy, innerRadius, end, start, true);
      context.closePath();
      context.fillStyle = palette[index % palette.length];
      context.fill();
      const startNormalized =
        ((start + Math.PI / 2) % (Math.PI * 2) + Math.PI * 2) %
        (Math.PI * 2);
      const endNormalized =
        ((end + Math.PI / 2) % (Math.PI * 2) + Math.PI * 2) %
        (Math.PI * 2);
      points.push({
        x: cx,
        y: cy,
        radius: outerRadius,
        label,
        value: `${numberFormat.format(value)} attempts · ${total ? ((value / total) * 100).toFixed(1) : "0.0"}%`,
        filterValue: label,
        hint: "Click to filter delivery table",
        hitTest: (x, y) => {
          const dx = x - cx;
          const dy = y - cy;
          const distance = Math.hypot(dx, dy);
          if (distance < innerRadius || distance > outerRadius) return false;
          let angleValue = Math.atan2(dy, dx) + Math.PI / 2;
          if (angleValue < 0) angleValue += Math.PI * 2;
          if (angleValue >= Math.PI * 2) angleValue -= Math.PI * 2;
          return endNormalized > startNormalized
            ? angleValue >= startNormalized && angleValue <= endNormalized
            : angleValue >= startNormalized || angleValue <= endNormalized;
        },
      });
      start = end;
    });
    context.fillStyle = getComputedStyle(document.body).getPropertyValue("--ink").trim();
    context.textAlign = "center";
    context.font = "700 22px system-ui";
    context.fillText(numberFormat.format(total), cx, cy - 2);
    context.fillStyle = getComputedStyle(document.body).getPropertyValue("--muted").trim();
    context.font = "10px system-ui";
    context.fillText("attempts", cx, cy + 15);
    bindChartTooltip(canvas, tooltip, points, (point) =>
      filterDeliveryWarehouse(point.filterValue),
    );
    const legend = document.querySelector("#delivery-donut-legend");
    clear(legend);
    entries.forEach(([label], index) => {
      const item = document.createElement("span");
      item.className = "legend-item";
      const swatch = document.createElement("span");
      swatch.className = "legend-swatch";
      swatch.style.background = palette[index % palette.length];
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
    renderQualityBreakdown(rows);
  }

  function renderQualityBreakdown(rows) {
    const grouped = new Map();
    rows.forEach((run) => {
      const name = run.pipeline_name || "Unknown pipeline";
      const current = grouped.get(name) || {
        runs: 0,
        errors: 0,
        quarantined: 0,
        extracted: 0,
      };
      current.runs += 1;
      current.errors += Number(run.quality_error_count || 0);
      current.quarantined += Number(run.quarantined_row_count || 0);
      current.extracted += Number(run.rows_extracted || 0);
      grouped.set(name, current);
    });
    const breakdown = [...grouped.entries()]
      .map(([pipeline, values]) => [
        pipeline,
        numberFormat.format(values.runs),
        numberFormat.format(values.errors),
        numberFormat.format(values.quarantined),
        numberFormat.format(values.extracted),
        values.extracted
          ? `${((values.quarantined / values.extracted) * 100).toFixed(1)}%`
          : "—",
      ])
      .sort((a, b) => Number(b[3].replaceAll(",", "")) - Number(a[3].replaceAll(",", "")));
    setTable(
      "quality-breakdown",
      document.querySelector("#quality-breakdown-table"),
      ["Pipeline", "Runs", "DQ errors", "Quarantined", "Extracted", "Quarantine rate"],
      breakdown,
      "No quality findings are available.",
    );
  }

  function setSession(session) {
    state.session = session;
    const profile = document.querySelector("#session-profile");
    const loginButton = document.querySelector("#login-button");
    const logoutButton = document.querySelector("#logout-button");
    profile.hidden = false;
    profile.classList.toggle("session-authenticated", session.authenticated);
    if (session.authenticated) {
      loginButton.hidden = true;
      logoutButton.hidden = false;
      setText("#session-user", session.user);
      setText("#session-role", session.role);
    } else {
      loginButton.hidden = false;
      logoutButton.hidden = true;
      setText("#session-user", "Guest");
      setText("#session-role", "Guest");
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

  function renderDataError(error) {
    const message =
      error instanceof Error
        ? error.message
        : "Unable to load dashboard data.";
    [
      "sales",
      "deliveries",
      "delivery-breakdown",
      "customers",
      "customer-history",
      "pipeline-runs",
      "quality-breakdown",
    ].forEach((key) => setTableError(key, message));
    renderState(
      document.querySelector("#pipeline-list"),
      "error",
      "Pipeline status is temporarily unavailable.",
    );
    renderState(
      document.querySelector("#quality-pipeline-list"),
      "error",
      "Pipeline status is temporarily unavailable.",
    );
    drawEmpty(document.querySelector("#sales-chart"), "Unable to load chart");
    drawEmpty(document.querySelector("#units-chart"), "Unable to load chart");
    drawEmpty(
      document.querySelector("#delivery-chart"),
      "Unable to load chart",
    );
    drawEmpty(
      document.querySelector("#delivery-donut-chart"),
      "Unable to load chart",
    );
    state.salesChart = null;
    state.deliveryChart = null;
    state.unitsChart = null;
    state.deliveryDonutChart = null;
    setText("#latest-run-status", "Unavailable");
    setText("#quality-error-total", "—");
    setText("#quarantined-total", "—");
    setText("#loaded-row-total", "—");
    setText("#last-refreshed", "Refresh failed");
  }

  async function refresh() {
    setNotice("");
    if (startInput.value && endInput.value && startInput.value > endInput.value) {
      setNotice("The start date must be on or before the end date.");
      return;
    }
    if (refreshInFlight) return;
    refreshInFlight = true;
    const refreshButton = document.querySelector("#refresh-button");
    const main = document.querySelector(".main-content");
    refreshButton.disabled = true;
    refreshButton.textContent = "Refreshing...";
    main.setAttribute("aria-busy", "true");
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
      renderDataError(error);
    } finally {
      refreshInFlight = false;
      refreshButton.disabled = false;
      refreshButton.textContent = "Refresh";
      main.removeAttribute("aria-busy");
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
    if (state.unitsChart) renderUnitsChart(state.unitsChart);
    if (state.deliveryDonutChart) {
      renderDeliveryDonut(state.deliveryDonutChart);
    }
  }

  dateForm.addEventListener("submit", (event) => {
    event.preventDefault();
    refresh();
  });
  document.querySelectorAll("[data-preset]").forEach((button) => {
    button.addEventListener("click", () => applyPreset(button.dataset.preset));
  });
  document.querySelector("#refresh-button").addEventListener("click", refresh);
  document.querySelector("#print-report").addEventListener("click", () => window.print());
  document.querySelector("#chart-filter-clear").addEventListener("click", clearChartFilter);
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
  document.querySelector("#customer-history-close").addEventListener("click", () => {
    document.querySelector("#customer-history-panel").hidden = true;
  });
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
    if (state.unitsChart) renderUnitsChart(state.unitsChart);
    if (state.deliveryDonutChart) {
      renderDeliveryDonut(state.deliveryDonutChart);
    }
  });
  document.addEventListener("keydown", (event) => {
    const target = event.target;
    if (
      event.key !== "/" ||
      event.ctrlKey ||
      event.metaKey ||
      event.altKey ||
      target instanceof HTMLInputElement ||
      target instanceof HTMLTextAreaElement ||
      target?.isContentEditable
    ) {
      return;
    }
    const visibleSection = document.querySelector(".view-section:not([hidden])");
    const search = visibleSection?.querySelector(".table-search");
    if (!search) return;
    event.preventDefault();
    search.focus();
    search.select();
  });
  window.addEventListener("beforeprint", () => {
    Object.values(tableState).forEach((table) => {
      table.printPageSize = table.pageSize;
      table.pageSize = Math.max(table.rows.length, 1);
      table.page = 1;
      renderStoredTable(
        Object.keys(tableState).find((key) => tableState[key] === table),
      );
    });
  });
  window.addEventListener("afterprint", () => {
    Object.values(tableState).forEach((table) => {
      table.pageSize = table.printPageSize || 10;
      table.page = 1;
      renderStoredTable(
        Object.keys(tableState).find((key) => tableState[key] === table),
      );
    });
  });

  initializeTheme();
  initializeDates();
  activateSection("overview");
  setSession({ authenticated: false, auth_enabled: false });
  loadSession();
  refresh();
})();
