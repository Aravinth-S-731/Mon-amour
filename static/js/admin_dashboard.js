const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
const sectionTitles = {
    dashboard:['Good evening, Arvi','Everything is grouped here so you can act quickly.'],
    approvals:['Penalty approvals','Review completed obligations and release matching days.'],
    notes:['Vault notes editor','Search, filter, edit, and save all 365 notes.'],
    penalties:['Penalty library','Manage penalties and weekly schedule status.'],
    schedule:['Weekly schedule','View current-week scheduled days.'],
    usage:['Penalty usage tracker','Review assignments by penalty and by vault day.'],
    journey:['Journey progress','Review the proposal journey position.'],
    resets:['Danger zone','Reset vault progress or wipe all progress.'],
    deferred:['Penalties to do later','Review private penalties deferred for later completion.']
};

function showSection(section) {
    document.querySelectorAll('.admin-section').forEach(item =>
        item.classList.toggle('active', item.dataset.sectionView === section)
    );
    document.querySelectorAll('.nav-item[data-section]').forEach(item =>
        item.classList.toggle('active', item.dataset.section === section)
    );
    const mobileActive = ['dashboard', 'approvals', 'notes'].includes(section)
        ? section
        : 'more';
    document.querySelectorAll('.mobile-nav-button').forEach(item =>
        item.classList.toggle('active', item.dataset.mobileNav === mobileActive)
    );
    const title = sectionTitles[section] || sectionTitles.dashboard;
    document.getElementById('page-title').textContent = title[0];
    document.getElementById('page-subtitle').textContent = title[1];
    document.getElementById('mobile-more').classList.remove('active');
    if (section === 'notes') renderNotes();
}

document.querySelectorAll('.deferred-trigger').forEach(button =>
    button.addEventListener('click', () =>
        deferVaultPenalty(
            Number(button.dataset.day),
            button.dataset.type,
            button.dataset.text
        )
    )
);

document.querySelectorAll('[data-section]').forEach(item =>
    item.addEventListener('click', () => showSection(item.dataset.section))
);

document.querySelectorAll('.mobile-nav-button').forEach(item =>
    item.addEventListener('click', () => {
        const section = item.dataset.mobileNav;
        if (section === 'more') {
            document.querySelectorAll('.mobile-nav-button').forEach(nav =>
                nav.classList.toggle('active', nav === item)
            );
            document.getElementById('mobile-more').classList.toggle('active');
            return;
        }
        showSection(section);
    })
);

async function apiCall(endpoint,payload) {
    const response = await fetch(`/admin/api/${endpoint}`, {
        method:'POST',
        headers:{'Content-Type':'application/json','X-CSRFToken':csrfToken},
        body:JSON.stringify(payload)
    });
    const result = await response.json();
    if (!response.ok || result.status !== 'success') {
        alert(result.message || 'Action failed.');
        return false;
    }
    location.reload();
    return true;
}

function releaseVaultDay(day) {
    if (confirm(`Release Day ${day} now?`)) apiCall('update',{type:'release_vault_day',day});
}

function deferVaultPenalty(day, penaltyType, penaltyText) {
    const choice = prompt(
        "Type RELEASE to release the vault day now and do the penalty later,\n"
        + "or LOCK to keep the vault day locked until the penalty is completed."
    );
    if (!choice) return;
    const normalized = choice.trim().toLowerCase();
    if (!["release", "lock"].includes(normalized)) {
        alert("Type RELEASE or LOCK.");
        return;
    }
    apiCall('defer',{day,penalty_type:penaltyType,penalty:penaltyText,release_now:normalized === "release"});
}

function approveDeferred(day, penaltyType) {
    apiCall('deferred/approve',{day,penalty_type:penaltyType});
}

function rejectDeferred(day, penaltyType) {
    apiCall('deferred/reject',{day,penalty_type:penaltyType});
}

function userToldMeDeferred(day, penaltyType) {
    if (confirm("Did she tell you that she completed this deferred penalty?")) {
        apiCall('deferred/user-told-me',{day,penalty_type:penaltyType});
    }
}

function submitPastRelease() {
    const day = Number(document.getElementById('past-release-day').value);
    const penaltyType = document.getElementById('past-release-type').value;
    const penaltyText = document.getElementById('past-release-text').value.trim();
    const choice = document.getElementById('past-release-choice').value;
    if (!Number.isInteger(day) || day < 1 || day > 365) {
        alert("Enter a valid vault day.");
        return;
    }
    if (!penaltyText) {
        alert("Paste the exact penalty text.");
        return;
    }
    apiCall('deferred/fix-past-release',{
        day,
        penalty_type:penaltyType,
        penalty:penaltyText,
        release_now:choice === "release"
    });
}

function triggerReset(type) {
    const message = type === 'master'
        ? 'WIPE ALL PROGRESS?'
        : type === 'vault'
            ? 'Reset vault progress?'
            : 'Reset proposal progress?';
    if (confirm(message)) apiCall('reset',{type});
}

function setWeeklySchedulePaused(paused) {
    apiCall('update',{type:'weekly_schedule_paused',paused});
}

function savePenalties() {
    try {
        const data = JSON.parse(document.getElementById('penalties-input').value);
        if (!Array.isArray(data)) throw new Error();
        apiCall('update',{type:'penalties',data});
    } catch {
        alert('Penalties must be a JSON array.');
    }
}

let noteStatus = 'unopened';
let noteSearch = '';
const openedSet = new Set(openedDays.map(Number));

function renderNotes() {
    const list = document.getElementById('notes-list');
    if (!list) return;
    list.innerHTML = '';
    const days = [];
    for (let day=1; day<=365; day++) {
        if (openedSet.has(day) === (noteStatus === 'opened')) days.push(day);
    }
    const term = noteSearch.toLowerCase();
    const matching = days.filter(day => {
        const text = String(vaultNotes[day] || '').toLowerCase();
        return !term || String(day) === term || text.includes(term);
    }).slice(0,30);
    matching.forEach(day => {
        const card = document.createElement('div');
        card.className = 'note-card';
        card.innerHTML = `<h3>Day ${day}</h3><textarea data-day="${day}">${String(vaultNotes[day] || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')}</textarea>`;
        const textarea = card.querySelector('textarea');
        textarea.addEventListener('input', event => {
            vaultNotes[day] = event.target.value;
            autoGrowTextarea(event.target);
        });
        list.appendChild(card);
        autoGrowTextarea(textarea);
    });
    if (!matching.length) list.innerHTML = '<p>No notes match.</p>';
}

function autoGrowTextarea(textarea) {
    textarea.style.height = '0px';
    textarea.style.height = `${textarea.scrollHeight}px`;
}

document.getElementById('note-search').addEventListener('input', event => {
    noteSearch = event.target.value.trim();
    renderNotes();
});
document.querySelectorAll('.filter').forEach(item =>
    item.addEventListener('click', () => {
        noteStatus = item.dataset.noteStatus;
        document.querySelectorAll('.filter').forEach(filter =>
            filter.classList.toggle('active', filter === item)
        );
        renderNotes();
    })
);

function saveVaultNotes() {
    apiCall('update',{type:'vault_notes',data:vaultNotes});
}
