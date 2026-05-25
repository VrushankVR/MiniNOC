/**
 * main.js - Global JavaScript for Mini NOC Dashboard
 * Handles: clock, nav status bar, latency chart, alert history, device status grid
 */

// ── Clock ──────────────────────────────────────────────────────────────────
function updateClock() {
    const el = document.getElementById('topbar-clock');
    if (!el) return;
    const now = new Date();
    el.textContent = now.toLocaleString('en-US', {
        weekday: 'short', month: 'short', day: 'numeric',
        hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false
    });
}
setInterval(updateClock, 1000);
updateClock();

// ── Sidebar Stats Updater ──────────────────────────────────────────────────
async function updateNavStats() {
    try {
        const resp = await fetch('/api/stats/summary');
        const data = await resp.json();

        const setVal = (id, val) => {
            const el = document.getElementById(id);
            if (el) el.querySelector('.stat-mini-val').textContent = val;
        };
        setVal('nav-up-count', data.devices_up);
        setVal('nav-down-count', data.devices_down);
        setVal('nav-alert-count', data.active_alerts);

        const dot = document.getElementById('monitor-dot');
        const label = document.getElementById('monitor-label');
        if (dot && label) {
            if (data.monitor_running) {
                dot.className = 'status-dot';
                label.textContent = 'Monitor Active';
            } else {
                dot.className = 'status-dot offline';
                label.textContent = 'Monitor Offline';
            }
        }

        // Topbar alert badge
        const badge = document.getElementById('topbar-alert-badge');
        const badgeCount = document.getElementById('topbar-alert-count');
        if (badge && badgeCount) {
            if (data.active_alerts > 0) {
                badge.style.display = 'flex';
                badgeCount.textContent = data.active_alerts;
            } else {
                badge.style.display = 'none';
            }
        }
    } catch (e) { /* silently ignore */ }
}
setInterval(updateNavStats, 5000);
updateNavStats();

// ── Utility Helpers ────────────────────────────────────────────────────────
function formatUptime(seconds) {
    if (!seconds) return '—';
    const d = Math.floor(seconds / 86400);
    const h = Math.floor((seconds % 86400) / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = Math.floor(seconds % 60);
    if (d > 0) return `${d}d ${h}h`;
    if (h > 0) return `${h}h ${m}m`;
    return `${m}m ${s}s`;
}

function timeAgo(isoStr) {
    if (!isoStr) return '—';
    const diff = Math.floor((Date.now() - new Date(isoStr).getTime()) / 1000);
    if (diff < 60) return `${diff}s ago`;
    if (diff < 3600) return `${Math.floor(diff/60)}m ago`;
    if (diff < 86400) return `${Math.floor(diff/3600)}h ago`;
    return `${Math.floor(diff/86400)}d ago`;
}

function formatDuration(seconds) {
    if (!seconds) return '—';
    if (seconds < 60) return `${Math.round(seconds)}s`;
    if (seconds < 3600) return `${Math.floor(seconds/60)}m ${Math.floor(seconds%60)}s`;
    return `${Math.floor(seconds/3600)}h ${Math.floor((seconds%3600)/60)}m`;
}

// ── Dashboard Polling ──────────────────────────────────────────────────────
let latencyChartInstance = null;
let latencyDevices = [];

function initDashboardPolling() {
    refreshKPIs();
    refreshActiveAlerts();
    refreshDeviceStatusGrid();
    refreshAlertHistory();
    setInterval(refreshKPIs, 5000);
    setInterval(refreshActiveAlerts, 5000);
    setInterval(refreshDeviceStatusGrid, 5000);
    setInterval(refreshAlertHistory, 10000);
    // Populate device selector for latency chart
    fetch('/api/topology').then(r => r.json()).then(devs => {
        latencyDevices = devs;
        const sel = document.getElementById('latency-device-select');
        if (!sel) return;
        sel.innerHTML = devs.map(d => `<option value="${d.hostname}">${d.hostname}</option>`).join('');
        if (devs.length) refreshLatencyChart(devs[0].hostname);
        sel.addEventListener('change', e => refreshLatencyChart(e.target.value));
        setInterval(() => {
            const val = document.getElementById('latency-device-select')?.value;
            if (val) refreshLatencyChart(val);
        }, 6000);
    });
}

async function refreshKPIs() {
    const resp = await fetch('/api/stats/summary');
    const data = await resp.json();
    const set = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
    set('kpi-total-val', data.total_devices);
    set('kpi-up-val',    data.devices_up);
    set('kpi-down-val',  data.devices_down);
    set('kpi-degraded-val', data.devices_degraded);
    set('kpi-latency-val', data.avg_latency_ms ? data.avg_latency_ms.toFixed(1)+'ms' : '—');

    const alertEl = document.getElementById('kpi-alerts-val');
    if (alertEl) {
        alertEl.textContent = data.active_alerts;
        alertEl.className = 'kpi-value ' + (data.critical_alerts > 0 ? 'red' : data.warning_alerts > 0 ? 'yellow' : '');
    }
}

async function refreshActiveAlerts() {
    const resp = await fetch('/api/alerts/active');
    const alerts = await resp.json();
    const container = document.getElementById('active-alerts-list');
    const badge = document.getElementById('alert-badge-count');
    if (!container) return;
    if (badge) badge.textContent = alerts.length;

    if (alerts.length === 0) {
        container.innerHTML = `<div class="no-alerts">
            <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>
            </svg><p>All systems nominal</p></div>`;
        return;
    }

    container.innerHTML = alerts.map(a => {
        const sevClass = a.severity === 'CRITICAL' ? 'critical' : 'warning';
        return `<div class="alert-item ${sevClass}">
            <div class="alert-severity-dot ${sevClass}"></div>
            <div class="alert-body">
                <div class="alert-title">${a.message}</div>
                <div class="alert-meta">${a.hostname} &bull; ${timeAgo(a.triggered_at)}</div>
            </div>
        </div>`;
    }).join('');
}

async function refreshDeviceStatusGrid() {
    const resp = await fetch('/api/topology');
    const devices = await resp.json();
    const grid = document.getElementById('device-status-grid');
    if (!grid) return;

    grid.innerHTML = devices.map(dev => {
        const latStr = dev.latency_ms ? dev.latency_ms.toFixed(1)+'ms' : 'DOWN';
        const lossStr = (dev.packet_loss_pct || 0).toFixed(0) + '%';
        return `<div class="device-status-card ${dev.status}" onclick="window.location='/devices'">
            <div class="dsc-top">
                <span class="dsc-hostname">${dev.hostname}</span>
                <span class="dsc-status-dot ${dev.status}"></span>
            </div>
            <div class="dsc-metrics">
                <div class="dsc-metric">
                    <span class="dsc-metric-val ${dev.status === 'DOWN' ? 'red' : ''}">${latStr}</span>
                    <span class="dsc-metric-label">Latency</span>
                </div>
                <div class="dsc-metric">
                    <span class="dsc-metric-val ${parseFloat(lossStr) > 5 ? 'yellow' : ''}">${lossStr}</span>
                    <span class="dsc-metric-label">Loss</span>
                </div>
                <div class="dsc-metric">
                    <span class="dsc-metric-val ${dev.cpu_pct > 80 ? 'red' : ''}">${dev.cpu_pct ? dev.cpu_pct.toFixed(0)+'%' : '—'}</span>
                    <span class="dsc-metric-label">CPU</span>
                </div>
            </div>
        </div>`;
    }).join('');
}

async function refreshAlertHistory() {
    const resp = await fetch('/api/alerts/history?limit=20');
    const alerts = await resp.json();
    const tbody = document.getElementById('alert-history-body');
    if (!tbody) return;

    if (!alerts.length) {
        tbody.innerHTML = '<tr><td colspan="6" class="table-loading">No alert history yet</td></tr>';
        return;
    }

    tbody.innerHTML = alerts.map(a => {
        const stateClass = a.state === 'ACTIVE' ? 'red' : 'green';
        return `<tr>
            <td><span class="severity-badge ${a.severity}">${a.severity}</span></td>
            <td><span class="mono">${a.hostname}</span></td>
            <td>${a.alert_type}</td>
            <td><span class="status-pill ${stateClass}">${a.state}</span></td>
            <td>${timeAgo(a.triggered_at)}</td>
            <td>${a.outage_duration_seconds ? formatDuration(a.outage_duration_seconds) : (a.state === 'ACTIVE' ? '<span class="yellow">Ongoing</span>' : '—')}</td>
        </tr>`;
    }).join('');
}

// ── Latency Chart ──────────────────────────────────────────────────────────
function initLatencyChart() {
    const canvas = document.getElementById('latency-chart');
    if (!canvas) return;
    Chart.defaults.color = '#0A6B2A';
    Chart.defaults.borderColor = 'rgba(0,255,65,0.06)';

    latencyChartInstance = new Chart(canvas, {
        type: 'line',
        data: {
            labels: [],
            datasets: [{
                label: 'Latency (ms)',
                data: [],
                borderColor: '#00FF41',
                backgroundColor: 'rgba(0,255,65,0.05)',
                fill: true, tension: 0.4,
                borderWidth: 2,
                pointRadius: 0,
            }, {
                label: 'Packet Loss (%)',
                data: [],
                borderColor: '#FF0040',
                backgroundColor: 'rgba(255,0,64,0.04)',
                fill: true, tension: 0.4,
                borderWidth: 1.5,
                pointRadius: 0,
                yAxisID: 'y1',
            }]
        },
        options: {
            animation: { duration: 400 },
            responsive: true, maintainAspectRatio: false,
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: { labels: { color: '#00CC33', usePointStyle: true, pointStyleWidth: 10, font: { size: 11, family: 'JetBrains Mono, monospace' } } },
                tooltip: {
                    backgroundColor: 'rgba(0,4,0,0.95)',
                    borderColor: 'rgba(0,255,65,0.2)', borderWidth: 1,
                    titleColor: '#00FF41', bodyColor: '#00CC33',
                    titleFont: { family: 'JetBrains Mono, monospace' },
                    bodyFont: { family: 'JetBrains Mono, monospace' },
                }
            },
            scales: {
                x: { grid: { color: 'rgba(0,255,65,0.04)' }, ticks: { font: { size: 10, family: 'JetBrains Mono, monospace' }, color: '#0A6B2A', maxTicksLimit: 8 } },
                y: { grid: { color: 'rgba(0,255,65,0.04)' }, ticks: { font: { size: 10, family: 'JetBrains Mono, monospace' }, color: '#0A6B2A' }, title: { display: true, text: 'ms', color: '#0A6B2A', font: { size: 10 } } },
                y1: {
                    position: 'right', min: 0, max: 100,
                    grid: { display: false },
                    ticks: { font: { size: 10, family: 'JetBrains Mono, monospace' }, color: '#FF0040' },
                    title: { display: true, text: 'Loss %', color: '#FF0040', font: { size: 10 } }
                }
            }
        }
    });
}

async function refreshLatencyChart(hostname) {
    if (!latencyChartInstance) return;
    const resp = await fetch(`/api/device/${hostname}/latency?limit=40`);
    const data = await resp.json();
    latencyChartInstance.data.labels = data.map(r => r.timestamp.slice(11, 19));
    latencyChartInstance.data.datasets[0].data = data.map(r => r.latency_ms);
    latencyChartInstance.data.datasets[1].data = data.map(r => r.packet_loss_pct);
    latencyChartInstance.update('none');
}
