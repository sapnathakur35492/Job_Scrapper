// ═══════════════════════════════════════════════════════════
//  SOCIAX SYNC — Dashboard JS
// ═══════════════════════════════════════════════════════════

// ── Toast Notification ──
// ── Toast Notification (Subtle alerts) ──
function showToast(message, type = 'success') {
    const Toast = Swal.mixin({
        toast: true,
        position: 'top-end',
        showConfirmButton: false,
        timer: 3000,
        timerProgressBar: true,
        background: '#1a1f33',
        color: '#ffffff',
        didOpen: (toast) => {
            toast.addEventListener('mouseenter', Swal.stopTimer)
            toast.addEventListener('mouseleave', Swal.resumeTimer)
        }
    });

    Toast.fire({
        icon: type,
        title: message
    });
}

// ── Loading Overlay ──
function showLoading(text = 'Processing…') {
    const overlay = document.getElementById('loading-overlay');
    document.getElementById('loading-text').textContent = text;
    overlay.classList.add('active');
}

function hideLoading() {
    document.getElementById('loading-overlay').classList.remove('active');
}

// ── Trigger Sync ──
function triggerSync() {
    showLoading('Starting Auto-Sync Engine…');
    
    fetch('/api/trigger-sync/', {
        method: 'POST',
        headers: {
            'X-CSRFToken': getCookie('csrftoken'),
            'Content-Type': 'application/json'
        }
    })
    .then(res => res.json())
    .then(data => {
        hideLoading();
        if (data.status === 'ok') {
            document.getElementById('btn-trigger-sync').style.display = 'none';
            document.getElementById('btn-stop-sync').style.display = 'inline-block';
            Swal.fire({
                title: 'Auto-Sync Started!',
                text: 'The scraper is now running continuously. New jobs will appear automatically.',
                icon: 'success',
                background: '#111827',
                color: '#fff',
                confirmButtonColor: '#6366f1'
            });
            addLogEntry(`Auto-sync started: Engine running continuously.`, 'success');
        } else {
            showToast('⚠️ Sync already running', 'warning');
            document.getElementById('btn-trigger-sync').style.display = 'none';
            document.getElementById('btn-stop-sync').style.display = 'inline-block';
        }
    })
    .catch(err => {
        hideLoading();
        showToast('❌ Auto-sync failed: ' + err.message, 'error');
        addLogEntry('Auto-sync failed: ' + err.message, 'error');
    });
}

// ── Stop Sync ──
function stopSync() {
    fetch('/api/stop-sync/', {
        method: 'POST',
        headers: {
            'X-CSRFToken': getCookie('csrftoken'),
            'Content-Type': 'application/json'
        }
    })
    .then(res => res.json())
    .then(data => {
        document.getElementById('btn-stop-sync').style.display = 'none';
        document.getElementById('btn-trigger-sync').style.display = 'inline-block';
        showToast('🛑 Stop signal sent. Engine will halt shortly.', 'success');
        addLogEntry('Stop signal sent. Waiting for engine to halt.', 'warn');
    });
}

// ── Delete Job ──
function deleteJob(jobId) {
    Swal.fire({
        title: 'Delete Job?',
        text: "This job will be permanently removed from your dashboard.",
        icon: 'warning',
        showCancelButton: true,
        confirmButtonColor: '#ef4444',
        cancelButtonColor: '#6b7280',
        confirmButtonText: 'Yes, delete it!',
        background: '#111827',
        color: '#fff'
    }).then((result) => {
        if (result.isConfirmed) {
            fetch(`/jobs/${jobId}/delete/`, {
                method: 'POST',
                headers: { 'X-CSRFToken': getCookie('csrftoken') }
            })
            .then(res => res.json())
            .then(data => {
                if (data.status === 'ok') {
                    showToast('🗑️ Job deleted', 'success');
                    const row = document.querySelector(`tr[data-job-id="${jobId}"]`);
                    if (row) row.remove();
                    else setTimeout(() => location.reload(), 500);
                }
            });
        }
    });
}

// ── Clear All Jobs ──
function clearAllJobs() {
    Swal.fire({
        title: 'Clear All Jobs?',
        text: "You are about to delete EVERY job from the database. This action is permanent!",
        icon: 'warning',
        showCancelButton: true,
        confirmButtonColor: '#dc2626',
        cancelButtonColor: '#6b7280',
        confirmButtonText: '🧹 Yes, clear everything!',
        background: '#111827',
        color: '#fff'
    }).then((result) => {
        if (result.isConfirmed) {
            showLoading('Clearing all jobs…');
            fetch('/api/clear-all/', {
                method: 'POST',
                headers: { 'X-CSRFToken': getCookie('csrftoken') }
            })
            .then(res => res.json())
            .then(data => {
                hideLoading();
                if (data.status === 'ok') {
                    Swal.fire({
                        title: 'Database Wiped!',
                        text: 'All jobs have been removed successfully.',
                        icon: 'success',
                        background: '#111827',
                        color: '#fff'
                    }).then(() => location.reload());
                }
            });
        }
    });
}

// ── Search ──
function handleNavbarSearch(event) {
    if (event) event.preventDefault();
    const query = document.getElementById('navbar-search-input').value;
    const params = new URLSearchParams(window.location.search);
    
    if (query) {
        params.set('q', query);
    } else {
        params.delete('q');
    }
    params.delete('page');
    
    window.location.href = '/jobs/?' + params.toString();
}



// ── Filters ──
function applyFilters() {
    const source = document.getElementById('filter-source')?.value || '';
    const visa = document.getElementById('filter-visa')?.value || '';
    const status = document.getElementById('filter-status')?.value || '';
    const search = document.getElementById('navbar-search-input')?.value || '';
    
    const params = new URLSearchParams();
    if (search) params.set('q', search);
    if (source) params.set('source', source);
    if (visa) params.set('visa', visa);
    if (status) params.set('status', status);
    
    window.location.href = window.location.pathname + '?' + params.toString();
}

function filterDashboardJobs() {
    const filter = document.getElementById('dashboard-source-filter').value;
    const rows = document.querySelectorAll('.table-container table tbody tr');
    
    rows.forEach(row => {
        // The source is inside a badge, let's just check the text content of the row
        if (filter === 'all') {
            row.style.display = '';
        } else {
            // Find the source badge text
            const sourceBadge = row.querySelector('.badge-source');
            if (sourceBadge && sourceBadge.textContent.includes(filter)) {
                row.style.display = '';
            } else {
                row.style.display = 'none';
            }
        }
    });
}

// ── Log Entry ──
function addLogEntry(message, type = 'info') {
    const log = document.getElementById('sync-log');
    if (!log) return;
    
    const time = new Date().toLocaleTimeString();
    const colorClass = type === 'success' ? 'log-success' : type === 'error' ? 'log-error' : 'log-warn';
    
    const entry = document.createElement('div');
    entry.className = 'log-entry';
    entry.innerHTML = `<span class="log-time">[${time}]</span> <span class="${colorClass}">${message}</span>`;
    log.appendChild(entry);
    log.scrollTop = log.scrollHeight;
}

// ── CSRF Cookie ──
function getCookie(name) {
    let cookieValue = null;
    if (document.cookie && document.cookie !== '') {
        const cookies = document.cookie.split(';');
        for (let i = 0; i < cookies.length; i++) {
            const cookie = cookies[i].trim();
            if (cookie.substring(0, name.length + 1) === (name + '=')) {
                cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                break;
            }
        }
    }
    return cookieValue;
}

// ── Auto-refresh dashboard data every 10-30s ──
setInterval(() => {
    fetch('/api/status/')
        .then(r => r.json())
        .then(data => {
            // 1. Update Sync Status Indicator
            const statusEl = document.getElementById('sync-status');
            const labelEl = document.getElementById('sync-label');
            const triggerBtn = document.getElementById('btn-trigger-sync');
            
            if (data.syncing) {
                statusEl.className = 'sync-status running';
                labelEl.textContent = 'Auto-Syncing…';
                if (triggerBtn) {
                    triggerBtn.style.display = 'none';
                    const stopBtn = document.getElementById('btn-stop-sync');
                    if (stopBtn) stopBtn.style.display = 'inline-block';
                }
            } else {
                statusEl.className = 'sync-status idle';
                labelEl.textContent = 'Idle';
                if (triggerBtn) {
                    triggerBtn.style.display = 'inline-block';
                    const stopBtn = document.getElementById('btn-stop-sync');
                    if (stopBtn) stopBtn.style.display = 'none';
                }
            }

            // 2. Update Stats Cards (Only on Dashboard)
            const statsMap = {
                'total_jobs': '.stat-card.accent .stat-value',
                'published_jobs': '.stat-card.green .stat-value',
                'reviewing_jobs': '.stat-card.amber .stat-value',
                'visa_jobs': '.stat-card.cyan .stat-value',
                'today_jobs': '.stat-card.purple .stat-value',
                'archived_jobs': '.stat-card.red .stat-value'
            };

            for (const [key, selector] of Object.entries(statsMap)) {
                const el = document.querySelector(selector);
                if (el) el.textContent = data[key];
            }

            // 3. Update Sync Log Time
            const syncTimeEl = document.getElementById('last-sync-time');
            if (syncTimeEl && data.last_sync) {
                syncTimeEl.textContent = `Last sync: ${data.last_sync}`;
            }

            // Update Source Filter Dropdown counts
            const filterSelect = document.getElementById('dashboard-source-filter');
            if (filterSelect && data.source_counts) {
                // Map source counts for quick lookup
                const countMap = {};
                data.source_counts.forEach(item => {
                    countMap[item.source] = item.count;
                });
                
                // Update the options text
                Array.from(filterSelect.options).forEach(opt => {
                    if (opt.value !== 'all') {
                        const count = countMap[opt.value] || 0;
                        opt.textContent = `${opt.value} (${count})`;
                    }
                });
            }

            // 4. Update Recent Jobs Table (Only on Dashboard)
            const tableBody = document.querySelector('.table-container table tbody');
            if (tableBody && data.recent_jobs && data.recent_jobs.length > 0) {
                // If it's the dashboard's recent jobs table
                const rows = data.recent_jobs.map(job => `
                    <tr data-job-id="${job.id}">
                        <td>
                            <a href="${job.url}" style="text-decoration: none;">
                                <div class="job-title-cell">
                                    ${job.company_logo ? 
                                        `<img src="${job.company_logo}" class="job-logo" alt="${job.company}" onerror="this.style.display='none'; this.nextElementSibling.style.display='flex';">
                                         <div class="job-logo-placeholder" style="display:none;">${job.company.charAt(0)}</div>` : 
                                        `<div class="job-logo-placeholder">${job.company.charAt(0)}</div>`
                                    }
                                    <div class="job-info">
                                        <span class="job-title">${job.title}</span>
                                        <span class="job-company">${job.company}</span>
                                    </div>
                                </div>
                            </a>
                        </td>
                        <td><span class="badge badge-visa">${job.visa_type || '—'}</span></td>
                        <td class="truncate">${job.location}</td>
                        <td><span class="badge badge-source">${job.source}</span></td>
                        <td style="white-space: nowrap; font-size: 12px;">${job.posted_date}</td>
                        <td><a href="${job.external_apply_link}" target="_blank" class="apply-link">Apply →</a></td>
                        <td>
                            <button class="btn btn-sm btn-secondary" onclick="deleteJob(${job.id})" title="Delete Job">❌</button>
                        </td>
                    </tr>
                `).join('');
                
                // Only update if content changed to avoid annoying flickering
                if (tableBody.innerHTML !== rows) {
                    tableBody.innerHTML = rows;
                    // Re-apply filter if active
                    if (document.getElementById('dashboard-source-filter')) {
                        filterDashboardJobs();
                    }
                }
            }
        })
        .catch(() => {});
}, 10000); // 10 seconds for a more "live" feel
