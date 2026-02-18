let scanPollInterval = null;

// Universe stock counts (populated on load)
const UNIVERSE_COUNTS = { nifty50: 50, nifty200: 200, nifty500: 500 };

// ── Universe change handler ────────────────────────────────
function onUniverseChange() {
    const val = document.getElementById('universe-select').value;
    const label = document.querySelector('.select-wrap .select-label');
    if (label) label.title = `~${UNIVERSE_COUNTS[val] || '?'} stocks`;
}

// ── Tab switching ──────────────────────────────────────────
function switchTab(name, el) {
    document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
    el.classList.add('active');
    document.getElementById('tab-' + name).classList.add('active');
}

// ── Load results on page load ──────────────────────────────
async function loadResults() {
    try {
        const res = await fetch('/api/results');
        const data = await res.json();
        renderDashboard(data);
    } catch (e) {
        console.error('Failed to load results:', e);
    }
}

// ── Render all dashboard sections ─────────────────────────
function renderDashboard(data) {
    // Summary cards
    document.getElementById('c-scanned').textContent = data.scanned ?? '—';
    document.getElementById('c-breakouts').textContent = (data.breakouts ?? []).length;
    document.getElementById('c-golden').textContent = (data.golden_crosses ?? []).length;
    document.getElementById('c-death').textContent = (data.death_crosses ?? []).length;

    // Last updated
    if (data.scan_time) {
        const d = new Date(data.scan_time);
        document.getElementById('last-updated').textContent =
            'Updated: ' + d.toLocaleDateString('en-IN') + ' ' + d.toLocaleTimeString('en-IN');
    }

    renderBreakouts(data.breakouts ?? []);
    renderEMACross('tbody-golden', data.golden_crosses ?? [], 'gold');
    renderEMACross('tbody-death', data.death_crosses ?? [], 'red');
}

// ── Breakouts table ────────────────────────────────────────
function renderBreakouts(rows) {
    const tbody = document.getElementById('tbody-breakouts');
    if (!rows.length) {
        tbody.innerHTML = '<tr><td colspan="8" class="empty-row">No breakouts detected in this scan.</td></tr>';
        return;
    }
    tbody.innerHTML = rows.map(r => `
    <tr>
      <td><span class="ticker-cell" onclick="openChart('${r.ticker}')">${r.ticker.replace('.NS', '')}</span></td>
      <td>₹${fmt(r.close)}</td>
      <td>₹${fmt(r.high_52w)}</td>
      <td class="pct-positive">+${r.pct_above_52w}%</td>
      <td>${fmtVol(r.volume)}</td>
      <td><span class="badge badge-green">${r.volume_ratio}×</span></td>
      <td>${r.signal_date}</td>
      <td><button class="chart-btn" onclick="openChart('${r.ticker}')">📊 Chart</button></td>
    </tr>
  `).join('');
}

// ── EMA Cross table (golden / death) ──────────────────────
function renderEMACross(tbodyId, rows, type) {
    const tbody = document.getElementById(tbodyId);
    const badgeClass = type === 'gold' ? 'badge-gold' : 'badge-red';
    const label = type === 'gold' ? '🟡 Golden' : '💀 Death';
    if (!rows.length) {
        tbody.innerHTML = `<tr><td colspan="6" class="empty-row">No ${type === 'gold' ? 'golden' : 'death'} crosses detected.</td></tr>`;
        return;
    }
    tbody.innerHTML = rows.map(r => `
    <tr>
      <td><span class="ticker-cell" onclick="openChart('${r.ticker}')">${r.ticker.replace('.NS', '')}</span></td>
      <td>₹${fmt(r.close)}</td>
      <td>₹${fmt(r.ema50)}</td>
      <td>₹${fmt(r.ema200)}</td>
      <td>${r.signal_date}</td>
      <td><button class="chart-btn" onclick="openChart('${r.ticker}')">📊 Chart</button></td>
    </tr>
  `).join('');
}

// ── Trigger scan ───────────────────────────────────────────
async function triggerScan() {
    const btn = document.getElementById('scan-btn');
    const universe = document.getElementById('universe-select').value;
    const index = document.getElementById('index-select').value;

    btn.disabled = true;
    btn.innerHTML = '<span class="btn-icon">⏳</span> Scanning…';

    document.getElementById('progress-bar-wrap').classList.remove('hidden');
    document.getElementById('scan-msg').classList.remove('hidden');
    document.getElementById('scan-msg').textContent = 'Starting scan…';

    try {
        const res = await fetch('/api/scan', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ universe, index }),
        });
        const data = await res.json();
        if (res.status === 409) {
            document.getElementById('scan-msg').textContent = data.message;
        }
    } catch (e) {
        document.getElementById('scan-msg').textContent = 'Failed to start scan.';
        resetScanBtn();
        return;
    }

    // Poll for progress
    if (scanPollInterval) clearInterval(scanPollInterval);
    scanPollInterval = setInterval(pollScanStatus, 1500);
}

async function pollScanStatus() {
    try {
        const res = await fetch('/api/scan/status');
        const status = await res.json();

        const pct = status.total > 0 ? (status.progress / status.total * 100) : 0;
        document.getElementById('progress-bar').style.width = pct + '%';
        document.getElementById('scan-msg').textContent =
            status.total > 0
                ? `Scanning… ${status.progress} / ${status.total} stocks`
                : status.message;

        if (!status.running) {
            clearInterval(scanPollInterval);
            scanPollInterval = null;
            document.getElementById('scan-msg').textContent = status.message;
            document.getElementById('progress-bar').style.width = '100%';
            setTimeout(() => {
                document.getElementById('progress-bar-wrap').classList.add('hidden');
                document.getElementById('scan-msg').classList.add('hidden');
                document.getElementById('progress-bar').style.width = '0%';
            }, 2000);
            resetScanBtn();
            await loadResults();
        }
    } catch (e) {
        console.error('Poll error:', e);
    }
}

function resetScanBtn() {
    const btn = document.getElementById('scan-btn');
    btn.disabled = false;
    btn.innerHTML = '<span class="btn-icon">⚡</span> Run Scan';
}

// ── Index Chart ────────────────────────────────────────────
async function openIndexChart() {
    const indexKey = document.getElementById('index-select').value;
    const label = indexKey === 'sensex' ? 'SENSEX (^BSESN)' : 'NIFTY 50 (^NSEI)';

    document.getElementById('chart-modal').classList.remove('hidden');
    document.getElementById('modal-title').textContent = label + ' — Index Chart';
    document.getElementById('chart-container').innerHTML = '';
    document.getElementById('chart-loading').classList.remove('hidden');
    document.getElementById('chart-loading').textContent = 'Loading index data…';

    try {
        const res = await fetch(`/api/index/${indexKey}`);
        if (!res.ok) throw new Error('Not found');
        const d = await res.json();
        renderChart(d);
    } catch (e) {
        document.getElementById('chart-loading').textContent = 'Failed to load index data.';
    }
}

// ── Chart Modal ────────────────────────────────────────────
async function openChart(ticker) {
    document.getElementById('chart-modal').classList.remove('hidden');
    document.getElementById('modal-title').textContent = ticker.replace('.NS', '') + ' — Candlestick + EMA';
    document.getElementById('chart-container').innerHTML = '';
    document.getElementById('chart-loading').classList.remove('hidden');

    try {
        const clean = ticker.endsWith('.NS') ? ticker.replace('.NS', '') : ticker;
        const res = await fetch(`/api/chart/${clean}`);
        if (!res.ok) throw new Error('Not found');
        const d = await res.json();
        renderChart(d);
    } catch (e) {
        document.getElementById('chart-loading').textContent = 'Failed to load chart data.';
    }
}

function renderChart(d) {
    document.getElementById('chart-loading').classList.add('hidden');

    const candlestick = {
        type: 'candlestick',
        x: d.dates,
        open: d.open,
        high: d.high,
        low: d.low,
        close: d.close,
        name: d.ticker.replace('.NS', ''),
        increasing: { line: { color: '#00e676' }, fillcolor: 'rgba(0,230,118,0.8)' },
        decreasing: { line: { color: '#ff5252' }, fillcolor: 'rgba(255,82,82,0.8)' },
    };

    const ema50Line = {
        type: 'scatter',
        mode: 'lines',
        x: d.dates,
        y: d.ema50,
        name: 'EMA 50',
        line: { color: '#ffd740', width: 1.5, dash: 'solid' },
    };

    const ema200Line = {
        type: 'scatter',
        mode: 'lines',
        x: d.dates,
        y: d.ema200,
        name: 'EMA 200',
        line: { color: '#40c4ff', width: 1.5, dash: 'solid' },
    };

    const volumeBar = {
        type: 'bar',
        x: d.dates,
        y: d.volume,
        name: 'Volume',
        marker: {
            color: d.close.map((c, i) => i === 0 ? '#6c63ff' : (c >= d.open[i] ? 'rgba(0,230,118,0.5)' : 'rgba(255,82,82,0.5)')),
        },
        yaxis: 'y2',
    };

    const layout = {
        paper_bgcolor: '#111827',
        plot_bgcolor: '#111827',
        font: { family: 'Inter, sans-serif', color: '#e8eaf6', size: 12 },
        xaxis: {
            type: 'category',
            rangeslider: { visible: false },
            gridcolor: 'rgba(255,255,255,0.05)',
            tickfont: { size: 10 },
            nticks: 10,
        },
        yaxis: {
            gridcolor: 'rgba(255,255,255,0.05)',
            tickprefix: '₹',
            domain: [0.25, 1],
        },
        yaxis2: {
            domain: [0, 0.2],
            gridcolor: 'rgba(255,255,255,0.05)',
            showticklabels: true,
            tickfont: { size: 9 },
        },
        legend: {
            orientation: 'h',
            y: 1.05,
            bgcolor: 'transparent',
        },
        margin: { l: 60, r: 20, t: 20, b: 40 },
        hovermode: 'x unified',
        hoverlabel: {
            bgcolor: '#1e2a3a',
            bordercolor: 'rgba(255,255,255,0.15)',
            font: { family: 'JetBrains Mono, monospace', size: 11 },
        },
    };

    Plotly.newPlot('chart-container', [candlestick, ema50Line, ema200Line, volumeBar], layout, {
        responsive: true,
        displayModeBar: true,
        modeBarButtonsToRemove: ['lasso2d', 'select2d'],
        displaylogo: false,
    });
}

function closeModal() {
    document.getElementById('chart-modal').classList.add('hidden');
    document.getElementById('chart-container').innerHTML = '';
}

function closeModalOnBackdrop(e) {
    if (e.target === document.getElementById('chart-modal')) closeModal();
}

// ── Keyboard shortcut ──────────────────────────────────────
document.addEventListener('keydown', e => {
    if (e.key === 'Escape') closeModal();
});

// ── Formatting helpers ─────────────────────────────────────
function fmt(n) {
    if (n == null) return '—';
    return Number(n).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function fmtVol(n) {
    if (n == null) return '—';
    if (n >= 1e7) return (n / 1e7).toFixed(2) + ' Cr';
    if (n >= 1e5) return (n / 1e5).toFixed(2) + ' L';
    return n.toLocaleString('en-IN');
}

// ── Init ───────────────────────────────────────────────────
loadResults();
