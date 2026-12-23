const CHUNK_SIZE = 100;

class NetdataGuiPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._model = null;
    this._selected = new Set();
    this._loading = false;
    this._requested = false;
    this._saving = false;
    this._error = "";
    this._notice = "";
    this._search = "";
    this._filter = "all";
    this._openSections = new Set();
    this._openCharts = new Set();
    this._observers = [];
  }

  set hass(value) {
    const changed = this._hass && this._hass.connection !== value.connection;
    this._hass = value;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) menu.hass = value;
    if ((!this._requested || changed) && !this._loading && !this._saving) this._load();
  }

  get hass() { return this._hass; }
  set narrow(value) {
    this._narrow = value;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) menu.narrow = value;
  }
  set panel(value) { this._panel = value; }
  set route(value) { this._route = value; }

  connectedCallback() {
    this._render();
    if (this._hass && !this._requested && !this._loading) this._load();
  }

  disconnectedCallback() {
    this._disconnectObservers();
  }

  _id(row) { return JSON.stringify([row.group, row.element]); }
  _escape(value) {
    return String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
  }
  _message(error) { return error?.message || error?.body?.message || String(error); }

  _dirty() {
    if (!this._model) return false;
    const original = new Set(this._model.metrics.filter(row => row.selected).map(row => this._id(row)));
    return original.size !== this._selected.size || [...original].some(id => !this._selected.has(id));
  }

  async _load() {
    if (!this._hass || this._loading || this._saving) return;
    if (this._dirty() && !window.confirm("Discard your unsaved changes and refresh?")) return;
    this._loading = true;
    this._requested = true;
    this._error = "";
    this._render();
    try {
      const model = await this._hass.callWS({ type: "netdata_gui/state" });
      this._model = model;
      this._selected = new Set(model.metrics.filter(row => row.selected).map(row => this._id(row)));
    } catch (error) {
      this._error = this._message(error);
    } finally {
      this._loading = false;
      this._render();
    }
  }

  async _save() {
    if (!this._dirty() || this._saving || this._loading || !this._model.included) return;
    this._saving = true;
    this._error = "";
    this._notice = "";
    this._render();
    try {
      const selected = [...this._selected].map(id => {
        const [group, element] = JSON.parse(id);
        return { group, element };
      });
      await this._hass.callWS({ type: "netdata_gui/save", selected, revision: this._model.revision });
      this._notice = "Saved. Check your Home Assistant configuration, then restart to apply these changes.";
      this._model.metrics.forEach(row => { row.selected = this._selected.has(this._id(row)); });
      try {
        const model = await this._hass.callWS({ type: "netdata_gui/state" });
        this._model = model;
        this._selected = new Set(model.metrics.filter(row => row.selected).map(row => this._id(row)));
      } catch (error) {
        this._error = `Saved, but refresh failed: ${this._message(error)}. Refresh before making further changes.`;
        this._model = null;
      }
    } catch (error) {
      this._error = `${this._message(error)} Your draft has not been discarded.`;
    } finally {
      this._saving = false;
      this._render();
    }
  }

  _disconnectObservers() {
    this._observers.forEach(observer => observer.disconnect());
    this._observers = [];
  }

  _render() {
    this._disconnectObservers();
    const model = this._model;
    const busy = this._loading || this._saving;
    this.shadowRoot.innerHTML = `
      <style>
        :host { display:block; height:100%; color:var(--primary-text-color); background:var(--primary-background-color); font-family:var(--paper-font-body1_-_font-family, Roboto, sans-serif); }
        * { box-sizing:border-box; }
        .layout { height:100%; overflow:auto; }
        header { display:flex; align-items:center; gap:16px; height:64px; padding:0 16px; background:var(--app-header-background-color, var(--card-background-color)); color:var(--app-header-text-color, var(--primary-text-color)); position:sticky; top:0; z-index:2; }
        header h1 { font-size:20px; font-weight:500; margin:0; }
        main { max-width:1100px; margin:auto; padding:24px 20px 80px; }
        .intro { display:flex; align-items:flex-start; justify-content:space-between; gap:16px; flex-wrap:wrap; margin-bottom:18px; }
        h2 { margin:0 0 6px; font-size:24px; font-weight:500; }
        .muted, .meta { color:var(--secondary-text-color); font-size:13px; }
        .actions, .filters { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
        button, select, input { font:inherit; }
        button { cursor:pointer; padding:9px 16px; border-radius:6px; border:1px solid var(--divider-color); background:var(--card-background-color); color:var(--primary-text-color); }
        button.primary { background:var(--primary-color); border-color:var(--primary-color); color:var(--text-primary-color, white); }
        button:disabled { opacity:.5; cursor:not-allowed; }
        .card { background:var(--card-background-color); border-radius:var(--ha-card-border-radius, 12px); border:1px solid var(--divider-color); box-shadow:var(--ha-card-box-shadow, none); padding:18px; }
        .filters { margin-bottom:16px; }
        input[type=search], select { min-width:0; border:1px solid var(--divider-color); border-radius:6px; padding:10px; color:var(--primary-text-color); background:var(--secondary-background-color); }
        input[type=search] { flex:1 1 240px; }
        .banner { margin-bottom:16px; border-radius:6px; padding:12px 14px; background:var(--secondary-background-color); line-height:1.5; overflow-wrap:anywhere; }
        .error { border-left:4px solid var(--error-color, #db4437); }
        .notice { border-left:4px solid var(--primary-color); }
        pre { white-space:pre-wrap; margin:8px 0 0; font-size:12px; }
        details { border:1px solid var(--divider-color); border-radius:7px; margin:8px 0; }
        summary { cursor:pointer; padding:11px 12px; font-weight:500; }
        .section > summary { background:var(--secondary-background-color); }
        .charts { padding:0 10px 8px; }
        .chart > summary { font-size:14px; }
        .rows { border-top:1px solid var(--divider-color); }
        .row { display:flex; align-items:center; justify-content:space-between; gap:12px; min-height:49px; padding:7px 12px; border-bottom:1px solid var(--divider-color); }
        .row:last-child { border-bottom:0; }
        .row-label { min-width:0; overflow-wrap:anywhere; font-size:14px; }
        .row-label strong { display:block; font-weight:500; }
        .tag { font-size:11px; color:var(--secondary-text-color); }
        .switch { display:flex; gap:7px; align-items:center; white-space:nowrap; font-size:12px; }
        .switch input { width:18px; height:18px; accent-color:var(--primary-color); }
        .empty { color:var(--secondary-text-color); padding:16px 0; }
        @media (max-width:600px) { main { padding:16px 12px 60px; } .card { padding:12px; } .actions { width:100%; } .actions button { flex:1; } }
      </style>
      <div class="layout">
        <header><ha-menu-button></ha-menu-button><h1>Netdata GUI</h1></header>
        <main>
          <div class="intro">
            <div><h2>Netdata metrics</h2><div class="muted">${model ? `${this._escape(model.name)} · ${this._escape(model.host)}:${this._escape(model.port)}` : "Choose the metrics to add to Home Assistant."}</div></div>
            <div class="actions"><button id="refresh" ${busy ? "disabled" : ""}>Refresh</button><button id="save" class="primary" ${busy || !model?.included || !this._dirty() ? "disabled" : ""}>Save selections</button></div>
          </div>
          ${this._error ? `<div class="banner error" role="alert">${this._escape(this._error)}</div>` : ""}
          ${this._notice ? `<div class="banner notice" role="status">${this._escape(this._notice)}</div>` : ""}
          ${model && !model.included ? `<div class="banner notice">To attach to your existing Netdata platform, first move its current resource entries into <code>netdata_gui.yaml</code> (keep its first comment line). Then replace that platform's <code>resources:</code> mapping with:<pre>resources: !include netdata_gui.yaml</pre>The include path is relative to the YAML file containing it. Check your configuration, then refresh. See the installation instructions for details.</div>` : ""}
          <div class="card">
            <div class="filters"><input id="search" type="search" placeholder="Search metrics or groups" value="${this._escape(this._search)}" aria-label="Search metrics or groups"><select id="filter" aria-label="Filter metrics"><option value="all">All metrics</option><option value="selected">Selected</option><option value="external">Configured elsewhere</option></select><span id="count" class="muted"></span></div>
            <div id="groups">${busy && !model ? '<div class="empty">Loading metrics…</div>' : ""}</div>
          </div>
        </main>
      </div>`;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    menu.hass = this._hass;
    menu.narrow = this._narrow;
    this.shadowRoot.querySelector("#refresh").addEventListener("click", () => this._load());
    this.shadowRoot.querySelector("#save").addEventListener("click", () => this._save());
    const filter = this.shadowRoot.querySelector("#filter");
    filter.value = this._filter;
    filter.addEventListener("change", event => { this._filter = event.target.value; this._renderGroups(); });
    this.shadowRoot.querySelector("#search").addEventListener("input", event => {
      this._search = event.target.value;
      this._renderGroups();
    });
    if (model) this._renderGroups();
  }

  _renderGroups() {
    this._disconnectObservers();
    const container = this.shadowRoot.querySelector("#groups");
    const query = this._search.trim().toLocaleLowerCase();
    const rows = this._model.metrics.filter(row => {
      const selected = this._selected.has(this._id(row));
      return (this._filter === "all" || (this._filter === "selected" && selected) ||
        (this._filter === "external" && row.external)) &&
        (!query || `${row.group} ${row.element} ${row.label}`.toLocaleLowerCase().includes(query));
    });
    this.shadowRoot.querySelector("#count").textContent = `${rows.length} metrics · ${this._selected.size} selected`;
    container.replaceChildren();
    if (!rows.length) {
      container.innerHTML = '<div class="empty">No metrics match this view.</div>';
      return;
    }
    const sections = new Map();
    for (const row of rows) {
      const section = row.group.split(".")[0];
      if (!sections.has(section)) sections.set(section, new Map());
      const charts = sections.get(section);
      if (!charts.has(row.group)) charts.set(row.group, []);
      charts.get(row.group).push(row);
    }
    for (const [section, charts] of sections) {
      const details = document.createElement("details");
      details.className = "section";
      details.open = Boolean(query) || this._openSections.has(section);
      details.innerHTML = `<summary>${this._escape(section)} <span class="meta">· ${charts.size} groups</span></summary><div class="charts"></div>`;
      const renderCharts = () => {
        const target = details.querySelector(".charts");
        if (target.childNodes.length) return;
        for (const [group, chartRows] of charts) {
          const chart = document.createElement("details");
          chart.className = "chart";
          chart.open = Boolean(query) || this._openCharts.has(group);
          chart.innerHTML = `<summary>${this._escape(group)} <span class="meta">· ${chartRows.length} metrics</span></summary><div class="rows"></div>`;
          const renderRows = () => {
            const targetRows = chart.querySelector(".rows");
            if (!targetRows.childNodes.length) this._appendRows(targetRows, chartRows);
          };
          chart.addEventListener("toggle", () => {
            if (chart.open) { this._openCharts.add(group); renderRows(); }
            else this._openCharts.delete(group);
          });
          target.append(chart);
          if (chart.open) renderRows();
        }
      };
      details.addEventListener("toggle", () => {
        if (details.open) { this._openSections.add(section); renderCharts(); }
        else this._openSections.delete(section);
      });
      container.append(details);
      if (details.open) renderCharts();
    }
  }

  _appendRows(target, rows) {
    let offset = 0;
    let observer;
    const appendChunk = () => {
      if (observer) observer.disconnect();
      target.querySelector(".sentinel")?.remove();
      const fragment = document.createDocumentFragment();
      const chunkSize = "IntersectionObserver" in window ? CHUNK_SIZE : rows.length;
      for (const row of rows.slice(offset, offset + chunkSize)) {
        const id = this._id(row);
        const selected = this._selected.has(id);
        const line = document.createElement("div");
        line.className = "row";
        const status = row.external ? (selected ? "Also configured elsewhere" : "Configured elsewhere") : (row.missing ? "Not currently reported by Netdata" : "");
        line.innerHTML = `<div class="row-label"><strong>${this._escape(row.label)}</strong><span class="meta">${this._escape(row.element)}</span>${status ? ` <span class="tag">· ${this._escape(status)}</span>` : ""}</div><label class="switch"><input type="checkbox" ${selected ? "checked" : ""} ${(row.external && !selected) || this._saving || this._loading ? "disabled" : ""}><span>Include</span></label>`;
        line.querySelector("input").addEventListener("change", event => {
          if (event.target.checked) this._selected.add(id);
          else this._selected.delete(id);
          this._notice = "";
          this.shadowRoot.querySelector("#save").disabled = !this._model.included || !this._dirty();
          const count = this.shadowRoot.querySelector("#count");
          count.textContent = `${count.textContent.split(" · ")[0]} · ${this._selected.size} selected`;
          if (this._filter !== "all" || row.external) this._renderGroups();
        });
        fragment.append(line);
      }
      offset += chunkSize;
      target.append(fragment);
      if (offset >= rows.length) return;
      const sentinel = document.createElement("div");
      sentinel.className = "sentinel";
      target.append(sentinel);
      observer = new IntersectionObserver(entries => {
        if (entries.some(entry => entry.isIntersecting)) appendChunk();
      }, { root: this.shadowRoot.querySelector(".layout"), rootMargin: "200px" });
      this._observers.push(observer);
      observer.observe(sentinel);
    };
    appendChunk();
  }
}

customElements.define("netdata-gui-panel", NetdataGuiPanel);
