// BTB Scanner Dashboard JavaScript

// State
let currentFilters = {
    alert_type: 'ev',
    bookmakers: [],  // Changed from single bookmaker to array
    stat: 'all',
    sort_by: 'ev',
    player: '',
    limit: 50
};

let autoRefreshInterval = null;
let performanceChart = null;
let availableBookmakers = [];
let bookmakerNameMap = {};

// Initialize on page load
document.addEventListener('DOMContentLoaded', function() {
    loadBookmakerPreferences();
    initializeEventListeners();
    loadStats();
    loadFilterOptions();
    loadScannerStatus();
    loadAlerts();
    initPageAnimations();

    // Auto-refresh every 10 seconds
    startAutoRefresh(10000);
});

// Cookie Management
function setCookie(name, value, days = 365) {
    const expires = new Date(Date.now() + days * 864e5).toUTCString();
    document.cookie = name + '=' + encodeURIComponent(value) + '; expires=' + expires + '; path=/';
}

function getCookie(name) {
    return document.cookie.split('; ').reduce((r, v) => {
        const parts = v.split('=');
        return parts[0] === name ? decodeURIComponent(parts[1]) : r;
    }, '');
}

function saveBookmakerPreferences() {
    const checkboxes = document.querySelectorAll('#bookmaker-checkboxes input[type="checkbox"]:not(#bookmaker-all)');
    const selected = Array.from(checkboxes)
        .filter(cb => cb.checked)
        .map(cb => cb.value);
    setCookie('bookmaker_preferences', JSON.stringify(selected));
}

function loadBookmakerPreferences() {
    const saved = getCookie('bookmaker_preferences');
    if (saved) {
        try {
            const preferences = JSON.parse(saved);
            currentFilters.bookmakers = preferences;
        } catch (e) {
            console.error('Failed to load bookmaker preferences:', e);
        }
    }
}

// Event Listeners
function initializeEventListeners() {
    // CSV Upload
    document.getElementById('upload-btn').addEventListener('click', uploadCSV);

    // Scanner Controls
    document.getElementById('start-scanners-btn').addEventListener('click', startScanners);
    document.getElementById('stop-scanners-btn').addEventListener('click', stopScanners);

    // Filters
    document.getElementById('apply-filters-btn').addEventListener('click', applyFilters);
    document.getElementById('refresh-btn').addEventListener('click', function() {
        loadAlerts();
        loadStats();
        loadScannerStatus();
    });

    const filtersPanel = document.getElementById('filters-panel');
    const mobileFiltersBtn = document.getElementById('mobile-filters-toggle');
    if (filtersPanel && mobileFiltersBtn) {
        mobileFiltersBtn.addEventListener('click', () => {
            filtersPanel.classList.toggle('open');
            const expanded = filtersPanel.classList.contains('open');
            mobileFiltersBtn.setAttribute('aria-expanded', expanded);
        });
    }

    // Modal
    document.querySelector('.close').addEventListener('click', closeModal);
    window.addEventListener('click', function(event) {
        const modal = document.getElementById('alert-modal');
        if (event.target === modal) {
            closeModal();
        }
    });
}

// CSV Upload
async function uploadCSV() {
    const csvInput = document.getElementById('csv-input');
    const uploadBtn = document.getElementById('upload-btn');
    const statusDiv = document.getElementById('upload-status');

    const csvData = csvInput.value.trim();

    if (!csvData) {
        showStatus(statusDiv, 'Please paste CSV data first', 'error');
        return;
    }

    uploadBtn.disabled = true;
    uploadBtn.textContent = 'Uploading...';

    try {
        const response = await fetch('/api/upload-csv', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ csv_data: csvData })
        });

        const data = await response.json();

        if (data.success) {
            showStatus(statusDiv, data.message, 'success');
            csvInput.value = '';
            loadStats();
            loadAlerts();

            // Update last upload time
            document.getElementById('last-upload').textContent = new Date().toLocaleString();
        } else {
            showStatus(statusDiv, data.message || 'Upload failed', 'error');
        }
    } catch (error) {
        showStatus(statusDiv, 'Network error: ' + error.message, 'error');
    } finally {
        uploadBtn.disabled = false;
        uploadBtn.textContent = 'Upload CSV';
    }
}

// Scanner Controls
async function startScanners() {
    const btn = document.getElementById('start-scanners-btn');
    btn.disabled = true;

    try {
        const response = await fetch('/api/start-scanners', {
            method: 'POST'
        });

        const data = await response.json();

        if (data.success) {
            alert(data.message);
            loadScannerStatus();
        } else {
            alert('Failed to start scanners: ' + data.message);
        }
    } catch (error) {
        alert('Network error: ' + error.message);
    } finally {
        btn.disabled = false;
    }
}

async function stopScanners() {
    const btn = document.getElementById('stop-scanners-btn');
    btn.disabled = true;

    try {
        const response = await fetch('/api/stop-scanners', {
            method: 'POST'
        });

        const data = await response.json();

        if (data.success) {
            alert(data.message);
            loadScannerStatus();
        } else {
            alert('Failed to stop scanners: ' + data.message);
        }
    } catch (error) {
        alert('Network error: ' + error.message);
    } finally {
        btn.disabled = false;
    }
}

// Load Stats
async function loadStats() {
    try {
        const response = await fetch('/api/stats');
        const data = await response.json();

        if (data.success) {
            const stats = data.stats;
            document.getElementById('total-alerts').textContent = stats.total_alerts;
            document.getElementById('ev-alerts').textContent = stats.ev_alerts;
            document.getElementById('total-projections').textContent = stats.total_projections;

            if (stats.latest_upload) {
                const uploadDate = new Date(stats.latest_upload);
                document.getElementById('last-upload').textContent = uploadDate.toLocaleString();
            }
        }
    } catch (error) {
        console.error('Failed to load stats:', error);
    }
}

// Load Scanner Status
async function loadScannerStatus() {
    try {
        const response = await fetch('/api/scanner-status');
        const data = await response.json();

        if (data.success) {
            const statusGrid = document.getElementById('scanner-status');
            statusGrid.innerHTML = '';

            data.scanners.forEach(scanner => {
                const card = createScannerCard(scanner);
                statusGrid.appendChild(card);
            });
        }
    } catch (error) {
        console.error('Failed to load scanner status:', error);
    }
}

function createScannerCard(scanner) {
    const card = document.createElement('div');
    card.className = 'scanner-card';

    const statusClass = scanner.is_running ? 'running' : 'stopped';
    const statusText = scanner.is_running ? 'Running' : 'Stopped';

    const lastScan = scanner.last_scan_at
        ? new Date(scanner.last_scan_at).toLocaleTimeString()
        : 'Never';

    card.innerHTML = `
        <h4>${formatScannerName(scanner.scanner_name)}</h4>
        <p>
            <span class="status-indicator ${statusClass}"></span>
            ${statusText}
        </p>
        <p><small>Last Scan: ${lastScan}</small></p>
        <p><small>Scans: ${scanner.scan_count}</small></p>
        ${scanner.last_error ? `<p style="color: #ff7b72;"><small>Error: ${scanner.last_error}</small></p>` : ''}
    `;

    return card;
}

function formatScannerName(name) {
    return name.split('_').map(word =>
        word.charAt(0).toUpperCase() + word.slice(1)
    ).join(' ');
}

// Load Filter Options
async function loadFilterOptions() {
    try {
        const response = await fetch('/api/filters');
        const data = await response.json();

        if (data.success) {
            const filters = data.filters;
            availableBookmakers = filters.bookmakers || [];
            bookmakerNameMap = availableBookmakers.reduce((map, bookmaker) => {
                map[bookmaker.id] = bookmaker.name;
                return map;
            }, {});

            // Populate bookmaker checkboxes
            populateBookmakerCheckboxes(availableBookmakers);

            // Populate stat filter
            const statSelect = document.getElementById('stat-filter');
            filters.stats.forEach(stat => {
                const option = document.createElement('option');
                option.value = stat;
                option.textContent = stat;
                statSelect.appendChild(option);
            });
        }
    } catch (error) {
        console.error('Failed to load filter options:', error);
    }
}

function populateBookmakerCheckboxes(bookmakers = []) {
    const container = document.getElementById('bookmaker-checkboxes');
    const dropdown = document.getElementById('bookmaker-dropdown');
    const dropdownBtn = document.getElementById('bookmaker-dropdown-btn');
    const dropdownMenu = document.getElementById('bookmaker-dropdown-menu');
    const dropdownLabel = document.getElementById('bookmaker-dropdown-label');

    // Clear existing (except "All")
    const allCheckbox = document.getElementById('bookmaker-all');
    container.innerHTML = '';
    container.appendChild(allCheckbox.parentElement);

    // Add bookmaker checkboxes
    // bookmakers is now an array of {id, name} objects
    bookmakers.forEach(bookmaker => {
        const label = document.createElement('label');
        label.className = 'checkbox-label';

        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.value = bookmaker.id;  // Use the API ID
        checkbox.checked = currentFilters.bookmakers.length === 0 || currentFilters.bookmakers.includes(bookmaker.id);

        const span = document.createElement('span');
        span.textContent = bookmaker.name;  // Use the display name

        label.appendChild(checkbox);
        label.appendChild(span);
        container.appendChild(label);

        // Event listener
        checkbox.addEventListener('change', handleBookmakerCheckboxChange);
    });

    // "All" checkbox event listener
    allCheckbox.addEventListener('change', handleAllCheckboxChange);

    // Initialize "All" checkbox state
    updateAllCheckboxState();

    if (dropdown && dropdownBtn && dropdownMenu) {
        dropdownBtn.addEventListener('click', () => {
            dropdown.classList.toggle('open');
        });

        document.addEventListener('click', (event) => {
            if (!dropdown.contains(event.target)) {
                dropdown.classList.remove('open');
            }
        });
    }

    updateBookmakerDropdownLabel();
}

function handleAllCheckboxChange() {
    const allCheckbox = document.getElementById('bookmaker-all');
    const checkboxes = document.querySelectorAll('#bookmaker-checkboxes input[type="checkbox"]:not(#bookmaker-all)');

    // When "All" is checked, check all bookmakers
    // When "All" is unchecked, uncheck all bookmakers
    checkboxes.forEach(cb => cb.checked = allCheckbox.checked);

    saveBookmakerPreferences();
}

function handleBookmakerCheckboxChange() {
    updateAllCheckboxState();
    saveBookmakerPreferences();
    updateBookmakerDropdownLabel();
}

function updateAllCheckboxState() {
    const allCheckbox = document.getElementById('bookmaker-all');
    const checkboxes = document.querySelectorAll('#bookmaker-checkboxes input[type="checkbox"]:not(#bookmaker-all)');

    const allChecked = Array.from(checkboxes).every(cb => cb.checked);

    // "All" is checked when all bookmakers are checked
    allCheckbox.checked = allChecked;
    updateBookmakerDropdownLabel();
}

function updateBookmakerDropdownLabel() {
    const dropdownLabel = document.getElementById('bookmaker-dropdown-label');
    if (!dropdownLabel) return;

    const allCheckbox = document.getElementById('bookmaker-all');
    const checkboxes = Array.from(document.querySelectorAll('#bookmaker-checkboxes input[type="checkbox"]:not(#bookmaker-all)'));
    const checked = checkboxes.filter(cb => cb.checked).map(cb => bookmakerNameMap[cb.value] || cb.value);

    if (allCheckbox.checked || checked.length === checkboxes.length || checked.length === 0) {
        dropdownLabel.textContent = 'All Bookmakers';
    } else if (checked.length === 1) {
        dropdownLabel.textContent = checked[0];
    } else {
        dropdownLabel.textContent = `${checked.length} selected`;
    }
}

function formatBookmakerName(bookmaker) {
    if (!bookmaker) {
        return 'Unknown';
    }

    const normalized = bookmaker.toLowerCase();
    if (bookmakerNameMap[normalized]) {
        return bookmakerNameMap[normalized];
    }

    return normalized.split('_').map(word =>
        word.charAt(0).toUpperCase() + word.slice(1)
    ).join(' ');
}

// Apply Filters
function applyFilters() {
    const checkboxes = document.querySelectorAll('#bookmaker-checkboxes input[type="checkbox"]:not(#bookmaker-all)');
    const allCheckbox = document.getElementById('bookmaker-all');

    let selectedBookmakers = [];

    // Get selected bookmakers (only if not all are selected)
    const checkedBoxes = Array.from(checkboxes).filter(cb => cb.checked);
    const totalBoxes = Array.from(checkboxes).length;

    // If all bookmakers are checked OR "All" is checked, send empty array (means all)
    // Otherwise, send only the selected bookmakers
    if (!allCheckbox.checked && checkedBoxes.length < totalBoxes) {
        selectedBookmakers = checkedBoxes.map(cb => cb.value);
    }

    currentFilters = {
        alert_type: document.getElementById('alert-type-filter').value,
        bookmakers: selectedBookmakers,
        stat: document.getElementById('stat-filter').value,
        sort_by: document.getElementById('sort-filter').value,
        player: document.getElementById('player-search').value,
        limit: 50
    };

    console.log('Applying filters:', currentFilters); // Debug log
    loadAlerts();
}

// Load Alerts
async function loadAlerts() {
    try {
        const params = new URLSearchParams();
        params.append('alert_type', currentFilters.alert_type);
        params.append('stat', currentFilters.stat);
        params.append('sort_by', currentFilters.sort_by);
        params.append('player', currentFilters.player);
        params.append('limit', currentFilters.limit);

        // Handle bookmakers
        if (currentFilters.bookmakers.length > 0) {
            params.append('bookmakers', currentFilters.bookmakers.join(','));
            console.log('Filtering by bookmakers:', currentFilters.bookmakers); // Debug
        } else {
            params.append('bookmakers', 'all');
            console.log('Showing all bookmakers'); // Debug
        }

        console.log('API request:', `/api/alerts?${params}`); // Debug

        const response = await fetch(`/api/alerts?${params}`);
        const data = await response.json();

        if (data.success) {
            console.log('Received alerts:', data.alerts.length); // Debug
            displayAlerts(data.alerts);
        } else {
            console.error('Failed to load alerts:', data.message);
        }
    } catch (error) {
        console.error('Network error:', error);
    }
}

function displayAlerts(alerts) {
    const tbody = document.getElementById('alerts-tbody');
    tbody.innerHTML = '';

    if (alerts.length === 0) {
        tbody.innerHTML = '<tr><td colspan="10" class="no-data">No alerts found with current filters</td></tr>';
        return;
    }

    alerts.forEach(alert => {
        const row = createAlertRow(alert);
        tbody.appendChild(row);
    });
}

function createAlertRow(alert) {
    const row = document.createElement('tr');
    row.classList.add('fade-row');

    const hasDelta = typeof alert.delta === 'number';
    const deltaValue = hasDelta ? alert.delta.toFixed(1) : 'N/A';
    const deltaClass = hasDelta ? (alert.delta > 0 ? 'delta-positive' : 'delta-negative') : '';

    const sideClass = alert.side === 'over' ? 'over' : 'under';

    row.innerHTML = `
        <td data-label="Player"><strong>${alert.player}</strong></td>
        <td data-label="Book">${formatBookmakerName(alert.bookmaker)}</td>
        <td data-label="Prop">${alert.stat}</td>
        <td data-label="Side"><span class="badge ${sideClass}">${alert.side.toUpperCase()}</span></td>
        <td data-label="Line">${alert.line ?? 'N/A'}</td>
        <td data-label="Odds">${alert.odds ?? 'N/A'}</td>
        <td data-label="Projection">${alert.projection !== null ? alert.projection.toFixed(1) : 'N/A'}</td>
        <td data-label="Delta" class="${deltaClass}">${hasDelta ? (alert.delta > 0 ? '+' : '') + deltaValue : 'N/A'}</td>
        <td data-label="EV%" class="ev-positive">+${alert.ev_percentage.toFixed(1)}%</td>
        <td data-label="Action"><button class="view-btn" onclick="viewAlertDetail(${alert.id})">View</button></td>
    `;

    return row;
}

// View Alert Detail
async function viewAlertDetail(alertId) {
    const modal = document.getElementById('alert-modal');
    const modalBody = document.getElementById('modal-body');
    const modalLoading = document.getElementById('modal-loading');
    const modalData = document.getElementById('modal-data');

    // Show modal and loading state
    modal.style.display = 'block';
    modalLoading.style.display = 'block';
    modalData.style.display = 'none';

    try {
        const response = await fetch(`/api/alert/${alertId}`);
        const data = await response.json();

        if (data.success) {
            displayAlertDetail(data);
            modalLoading.style.display = 'none';
            modalData.style.display = 'block';
        } else {
            modalLoading.innerHTML = '<p style="color: #ff7b72;">Failed to load alert details</p>';
        }
    } catch (error) {
        modalLoading.innerHTML = '<p style="color: #ff7b72;">Network error: ' + error.message + '</p>';
    }
}

function displayAlertDetail(data) {
    const alert = data.alert;

    // Update modal title
    document.getElementById('modal-title').textContent =
        `${alert.player} - ${alert.side.toUpperCase()} ${alert.line} ${alert.stat}`;

    // Populate alert info
    document.getElementById('modal-player').textContent = alert.player;
    document.getElementById('modal-team').textContent = alert.player_team || 'N/A';
    document.getElementById('modal-opponent').textContent = alert.player_opponent || 'N/A';
    document.getElementById('modal-stat').textContent = alert.stat;
    document.getElementById('modal-side').textContent = alert.side.toUpperCase();
    document.getElementById('modal-line').textContent = alert.line;
    document.getElementById('modal-bookmaker').textContent = formatBookmakerName(alert.bookmaker);
    document.getElementById('modal-odds').textContent = alert.odds;
    document.getElementById('modal-projection').textContent =
        alert.projection !== null ? alert.projection.toFixed(1) : 'N/A';
    document.getElementById('modal-delta').textContent =
        alert.delta !== null ? (alert.delta > 0 ? '+' : '') + alert.delta.toFixed(1) : 'N/A';
    document.getElementById('modal-ev').textContent = '+' + alert.ev_percentage.toFixed(1) + '%';
    document.getElementById('modal-minutes').textContent =
        alert.player_minutes !== null ? alert.player_minutes.toFixed(1) : 'N/A';

    // Injury status
    if (data.injury_status) {
        document.getElementById('modal-injury-status').textContent = data.injury_status.status;
        document.getElementById('modal-injury-details').textContent = data.injury_status.details;
    }

    // Render performance chart
    if (data.recent_stats && data.recent_stats.length > 0) {
        renderPerformanceChart(data.recent_stats, alert.stat, data.bookmaker_lines || {});
    }

    // Recent stats table
    const recentStatsDiv = document.getElementById('modal-recent-stats');
    if (data.recent_stats && data.recent_stats.length > 0) {
        recentStatsDiv.innerHTML = createRecentStatsTable(data.recent_stats, alert.stat);
    } else {
        recentStatsDiv.innerHTML = '<p>No recent stats available</p>';
    }
}

// Chart Rendering
const BOOKMAKER_COLORS = {
    'hardrockbet': '#e91e63',
    'underdog': '#00bcd4',
    'draftkings': '#53d337',
    'fanduel': '#0072ce',
    'betmgm': '#f2a900',
    'caesars': '#daa520',
    'pinnacle': '#9c27b0'
};

function getBookmakerColor(bookmaker) {
    return BOOKMAKER_COLORS[bookmaker] || '#' + Math.floor(Math.random()*16777215).toString(16);
}

function renderPerformanceChart(recentStats, stat, bookmakerLines) {
    // Destroy existing chart
    if (performanceChart) {
        performanceChart.destroy();
    }

    // Extract stat values
    const statValues = extractStatValues(recentStats, stat);

    // Prepare chart data (oldest to newest, left to right)
    const labels = statValues.map((item, idx) => {
        // Use date if available, otherwise "Game N"
        if (item.date) {
            const date = new Date(item.date);
            return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
        }
        return `Game ${idx + 1}`;
    });
    const values = statValues.map(item => item.value);

    // Build datasets
    const datasets = [{
        label: 'Player Performance',
        data: values,
        backgroundColor: 'rgba(88, 166, 255, 0.6)',
        borderColor: '#58a6ff',
        borderWidth: 2,
        type: 'bar'
    }];

    // Add bookmaker line datasets (as line overlays)
    const toggles = [];
    Object.entries(bookmakerLines).forEach(([bookmaker, line]) => {
        const color = getBookmakerColor(bookmaker);
        datasets.push({
            label: formatBookmakerName(bookmaker),
            data: Array(values.length).fill(line),
            borderColor: color,
            borderWidth: 2,
            borderDash: [5, 5],
            fill: false,
            pointRadius: 0,
            type: 'line'
        });

        toggles.push({ bookmaker, color, line });
    });

    // Create chart toggles
    createChartToggles(toggles);

    // Render chart
    const ctx = document.getElementById('performance-chart').getContext('2d');
    performanceChart = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: labels,
            datasets: datasets
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    display: true,
                    labels: {
                        color: '#c9d1d9'
                    }
                },
                tooltip: {
                    mode: 'index',
                    intersect: false
                }
            },
            scales: {
                y: {
                    beginAtZero: false,
                    ticks: {
                        color: '#8b949e'
                    },
                    grid: {
                        color: '#30363d'
                    }
                },
                x: {
                    ticks: {
                        color: '#8b949e'
                    },
                    grid: {
                        color: '#30363d'
                    }
                }
            }
        }
    });
}

function extractStatValues(recentStats, stat) {
    const values = [];

    // Stat field mappings (like CLI STAT_TO_FIELDS)
    const STAT_TO_FIELDS = {
        'PTS': ['pts'],
        'REB': ['reb'],
        'AST': ['ast'],
        'STL': ['stl'],
        'BLK': ['blk'],
        'TO': ['turnover'],
        'FGM': ['fgm'],
        'FGA': ['fga'],
        'FTM': ['ftm'],
        'FTA': ['fta'],
        '3PM': ['fg3m'],
        '3PA': ['fg3a'],
        'P-R': ['pts', 'reb'],
        'P-R-A': ['pts', 'reb', 'ast'],
        'P-A': ['pts', 'ast'],
        'R-A': ['reb', 'ast'],
        'B-S': ['blk', 'stl'],
        'PRA': ['pts', 'reb', 'ast'],
        'PR': ['pts', 'reb'],
        'PA': ['pts', 'ast'],
        'RA': ['reb', 'ast'],
        'BS': ['blk', 'stl']
    };

    // Field aliases (like CLI FIELD_ALIASES)
    const FIELD_ALIASES = {
        'pts': ['points'],
        'reb': ['rebounds', 'totalRebounds'],
        'ast': ['assists'],
        'stl': ['steals'],
        'blk': ['blocks'],
        'turnover': ['turnovers', 'to'],
        'fgm': ['fieldGoalsMade'],
        'fga': ['fieldGoalsAttempted'],
        'ftm': ['freeThrowsMade'],
        'fta': ['freeThrowsAttempted'],
        'fg3m': ['threePointersMade', '3pm'],
        'fg3a': ['threePointersAttempted', '3pa']
    };

    for (const game of recentStats) {
        const gameStats = game.stats || {};
        const fields = STAT_TO_FIELDS[stat.toUpperCase()] || [stat.toLowerCase()];

        let value = 0;
        for (const field of fields) {
            value += getStatValue(gameStats, field, FIELD_ALIASES);
        }

        values.push({
            value: value,
            date: game.date
        });
    }

    return values.reverse(); // Oldest to newest
}

function getStatValue(stats, field, aliases) {
    if (!stats || typeof stats !== 'object') {
        return 0;
    }

    // Try direct access with variations
    const fieldVariants = [field, field.toLowerCase(), field.toUpperCase()];
    for (const variant of fieldVariants) {
        if (stats[variant] !== undefined && stats[variant] !== null) {
            const val = parseFloat(stats[variant]);
            if (!isNaN(val)) return val;
        }
    }

    // Try aliases
    const fieldAliases = aliases[field.toLowerCase()] || [];
    for (const alias of fieldAliases) {
        if (stats[alias] !== undefined && stats[alias] !== null) {
            const val = parseFloat(stats[alias]);
            if (!isNaN(val)) return val;
        }
    }

    // Try nested in 'totals'
    if (stats.totals && typeof stats.totals === 'object') {
        for (const variant of fieldVariants) {
            if (stats.totals[variant] !== undefined && stats.totals[variant] !== null) {
                const val = parseFloat(stats.totals[variant]);
                if (!isNaN(val)) return val;
            }
        }
        for (const alias of fieldAliases) {
            if (stats.totals[alias] !== undefined && stats.totals[alias] !== null) {
                const val = parseFloat(stats.totals[alias]);
                if (!isNaN(val)) return val;
            }
        }
    }

    // Try nested in 'stats'
    if (stats.stats && typeof stats.stats === 'object') {
        for (const variant of fieldVariants) {
            if (stats.stats[variant] !== undefined && stats.stats[variant] !== null) {
                const val = parseFloat(stats.stats[variant]);
                if (!isNaN(val)) return val;
            }
        }
        for (const alias of fieldAliases) {
            if (stats.stats[alias] !== undefined && stats.stats[alias] !== null) {
                const val = parseFloat(stats.stats[alias]);
                if (!isNaN(val)) return val;
            }
        }
    }

    return 0;
}

function calculateCombinedStat(stats, stat) {
    const STAT_TO_FIELDS = {
        'PRA': ['pts', 'reb', 'ast'],
        'P-R-A': ['pts', 'reb', 'ast'],
        'PR': ['pts', 'reb'],
        'P-R': ['pts', 'reb'],
        'PA': ['pts', 'ast'],
        'P-A': ['pts', 'ast'],
        'RA': ['reb', 'ast'],
        'R-A': ['reb', 'ast'],
        'BS': ['blk', 'stl'],
        'B-S': ['blk', 'stl']
    };

    const FIELD_ALIASES = {
        'pts': ['points'],
        'reb': ['rebounds', 'totalRebounds'],
        'ast': ['assists'],
        'stl': ['steals'],
        'blk': ['blocks']
    };

    const components = STAT_TO_FIELDS[stat.toUpperCase()];
    if (!components) return 0;

    let total = 0;
    components.forEach(component => {
        total += getStatValue(stats, component, FIELD_ALIASES);
    });

    return total;
}

function createChartToggles(toggles) {
    const container = document.getElementById('chart-toggles');
    container.innerHTML = '';

    toggles.forEach(({ bookmaker, color, line }) => {
        const toggle = document.createElement('label');
        toggle.className = 'chart-toggle active';

        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.checked = true;
        checkbox.dataset.bookmaker = bookmaker;

        const span = document.createElement('span');
        span.textContent = `${formatBookmakerName(bookmaker)} (${line})`;
        span.style.color = color;

        toggle.appendChild(checkbox);
        toggle.appendChild(span);
        container.appendChild(toggle);

        // Toggle visibility
        checkbox.addEventListener('change', function() {
            if (performanceChart) {
                const datasetIndex = performanceChart.data.datasets.findIndex(
                    ds => ds.label === formatBookmakerName(bookmaker)
                );

                if (datasetIndex !== -1) {
                    const meta = performanceChart.getDatasetMeta(datasetIndex);
                    meta.hidden = !this.checked;
                    performanceChart.update();
                }

                toggle.classList.toggle('active', this.checked);
            }
        });
    });
}

function initPageAnimations() {
    const sections = document.querySelectorAll('section');
    sections.forEach((section, idx) => {
        section.style.animationDelay = `${idx * 80}ms`;
    });

    const statBoxes = document.querySelectorAll('.stat-box');
    statBoxes.forEach((box, idx) => {
        box.style.animationDelay = `${idx * 120}ms`;
    });
}

function createRecentStatsTable(stats, stat) {
    let html = '<table class="stats-table"><thead><tr>';
    html += '<th>Date</th><th>' + stat + '</th><th>Minutes</th>';
    html += '</tr></thead><tbody>';

    const STAT_TO_FIELDS = {
        'PTS': ['pts'], 'REB': ['reb'], 'AST': ['ast'], 'STL': ['stl'], 'BLK': ['blk'],
        'TO': ['turnover'], '3PM': ['fg3m'],
        'P-R': ['pts', 'reb'], 'P-R-A': ['pts', 'reb', 'ast'], 'P-A': ['pts', 'ast'],
        'R-A': ['reb', 'ast'], 'B-S': ['blk', 'stl'],
        'PRA': ['pts', 'reb', 'ast'], 'PR': ['pts', 'reb'], 'PA': ['pts', 'ast'],
        'RA': ['reb', 'ast'], 'BS': ['blk', 'stl']
    };

    const FIELD_ALIASES = {
        'pts': ['points'], 'reb': ['rebounds', 'totalRebounds'], 'ast': ['assists'],
        'stl': ['steals'], 'blk': ['blocks'], 'turnover': ['turnovers', 'to'],
        'fg3m': ['threePointersMade', '3pm']
    };

    stats.forEach(game => {
        const gameStats = game.stats || {};
        const date = game.date ? new Date(game.date).toLocaleDateString() : 'N/A';

        // Calculate stat value using same logic as chart
        const fields = STAT_TO_FIELDS[stat.toUpperCase()] || [stat.toLowerCase()];
        let statValue = 0;
        for (const field of fields) {
            statValue += getStatValue(gameStats, field, FIELD_ALIASES);
        }

        const minutes = gameStats.secondsPlayed
            ? (gameStats.secondsPlayed / 60).toFixed(1)
            : 'N/A';

        html += `<tr>
            <td>${date}</td>
            <td><strong>${statValue.toFixed(1)}</strong></td>
            <td>${minutes}</td>
        </tr>`;
    });

    html += '</tbody></table>';
    return html;
}

function closeModal() {
    document.getElementById('alert-modal').style.display = 'none';
    if (performanceChart) {
        performanceChart.destroy();
        performanceChart = null;
    }
}

// Auto Refresh
function startAutoRefresh(interval) {
    if (autoRefreshInterval) {
        clearInterval(autoRefreshInterval);
    }

    autoRefreshInterval = setInterval(() => {
        loadAlerts();
        loadStats();
        loadScannerStatus();
    }, interval);
}

// Utility Functions
function showStatus(element, message, type) {
    element.textContent = message;
    element.className = 'status-message ' + type;
    element.style.display = 'block';

    setTimeout(() => {
        element.style.display = 'none';
    }, 5000);
}
