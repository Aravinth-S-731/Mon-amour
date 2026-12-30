// ==========================================
// 1. COUNTDOWN LOGIC (Desk Calendar Page Flip)
// ==========================================
const vaultData = document.getElementById('vault-data');

if (vaultData && vaultData.dataset.isCountdown === 'true') {
    const targetDate = new Date(vaultData.dataset.target).getTime();

    // Helper function to flip the entire calendar page
    function updateFlip(textId, pageId, newValue) {
        const textEl = document.getElementById(textId);
        const pageEl = document.getElementById(pageId);
        
        if (textEl.innerText !== newValue) {
            // Add the flip animation class to the whole card
            pageEl.classList.add('flipping');
            
            // Swap the number exactly halfway through the animation (300ms)
            setTimeout(() => {
                textEl.innerText = newValue;
            }, 300);
            
            // Remove the class after the animation finishes (600ms)
            setTimeout(() => {
                pageEl.classList.remove('flipping');
            }, 600);
        }
    }

    function updateCountdown() {
        const now = new Date().getTime();
        const distance = targetDate - now;

        if (distance < 0) {
            location.reload(); 
            return;
        }

        const days = Math.floor(distance / (1000 * 60 * 60 * 24));
        const hours = Math.floor((distance % (1000 * 60 * 60 * 24)) / (1000 * 60 * 60));
        const minutes = Math.floor((distance % (1000 * 60 * 60)) / (1000 * 60));
        const seconds = Math.floor((distance % (1000 * 60)) / 1000);

        // Update each block, passing both the Text ID and the Page ID
        updateFlip("cd-days", "page-days", days.toString().padStart(2, '0'));
        updateFlip("cd-hours", "page-hours", hours.toString().padStart(2, '0'));
        updateFlip("cd-mins", "page-mins", minutes.toString().padStart(2, '0'));
        updateFlip("cd-secs", "page-secs", seconds.toString().padStart(2, '0'));
    }

    updateCountdown(); 
    setInterval(updateCountdown, 1000); 
}

// ... (Keep your Vault Grid & Penalty logic below here)

// ==========================================
// 2. VAULT GRID & PENALTY LOGIC
// ==========================================
const notePopup = document.getElementById('note-popup');
const penaltyPopup = document.getElementById('penalty-popup');
const noteTitle = document.getElementById('note-title');
const noteContent = document.getElementById('note-content');
const penaltyListElement = document.getElementById('penalty-list');
const penaltyStatus = document.getElementById('penalty-status');
const penaltyDescription = document.getElementById('penalty-description');
const penaltyPromise = document.getElementById('penalty-promise');
const csrfToken = document.querySelector('meta[name="csrf-token"]').content;

let currentPenaltyDay = null;

document.querySelectorAll('.day-card').forEach(card => {
    card.addEventListener('click', async () => {
        const day = card.getAttribute('data-day');
        
        // Prevent clicking future days
        if (card.classList.contains('future')) {
            card.style.transform = "translateX(-5px)";
            setTimeout(() => card.style.transform = "translateX(5px)", 100);
            setTimeout(() => card.style.transform = "none", 200);
            return;
        }

        // Call the backend API
        const response = await fetch('/api/open_note', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrfToken
            },
            body: JSON.stringify({ day: day })
        });
        
        let result;
        try {
            result = await response.json();
        } catch {
            showApiError(
                response.redirected || response.status === 401
                    ? "Your login session expired. Please log in again."
                    : "Unable to read the server response."
            );
            return;
        }

        if (result.status === "success") {
            showNote(day, result.note, result.date_label);
            // Visually update the card
            card.classList.remove('today', 'missed');
            card.classList.add('opened');
            card.querySelector('.icon').innerText = "📖";
        } 
        else if (result.status === "penalty") {
            triggerPenalty(day, result.penalties);
        } else {
            showApiError(result.message || "Unable to open this day.");
        }
    });
});

function showNote(day, text, dateLabel) {
    closePopups();
    noteTitle.innerText = dateLabel
        ? `Day ${day} · ${dateLabel} 💌`
        : `Day ${day} 💌`;
    noteContent.innerText = text;
    notePopup.classList.remove('hidden');
}

// Accepts the dynamic text from the server
function triggerPenalty(day, penalties) {
    currentPenaltyDay = day;
    penaltyDescription.innerText = penalties.length > 1
        ? "This day has both a missed-day penalty and a scheduled weekly penalty:"
        : "Complete this penalty to unlock this day:";
    penaltyPromise.innerText = penalties.length > 1
        ? "Complete both penalties, then confirm each one. The note stays locked until Arvi releases it."
        : "Complete the penalty, then confirm it. The note stays locked until Arvi releases it.";
    penaltyPromise.classList.remove('hidden');
    penaltyListElement.innerHTML = "";
    penalties.forEach(obligation => {
        const row = document.createElement('div');
        row.className = 'penalty-row';
        const label = obligation.type === "scheduled"
            ? "Scheduled weekly penalty"
            : "Missed-day penalty";
        row.innerHTML = `
            <p><strong>${label}</strong></p>
            <div class="penalty-text">${escapeHtml(obligation.penalty)}</div>
            <button class="accept-btn" data-type="${obligation.type}" data-text="${escapeHtml(obligation.penalty)}">
                ${obligation.completed ? "Waiting for release..." : "I completed this penalty"}
            </button>
            <p class="promise-text penalty-row-status" aria-live="polite"></p>
        `;
        const button = row.querySelector('button');
        button.disabled = obligation.completed;
        const rowStatus = row.querySelector('.penalty-row-status');
        rowStatus.innerText = obligation.completed
            ? "Penalty confirmed. Waiting for Arvi to release this day."
            : "";
        button.addEventListener('click', () => payPenalty(
            obligation.type,
            obligation.penalty,
            button,
            row.querySelector('.penalty-row-status')
        ));
        penaltyListElement.appendChild(row);
    });
    penaltyStatus.innerText = "";
    penaltyPopup.classList.remove('hidden');
}

function escapeHtml(text) {
    const element = document.createElement('div');
    element.innerText = text;
    return element.innerHTML;
}

function showApiError(message) {
    currentPenaltyDay = null;
    penaltyDescription.innerText = "Unable to open this day";
    penaltyListElement.innerHTML = "";
    penaltyPromise.classList.add('hidden');
    penaltyStatus.innerText = message;
    penaltyPopup.classList.remove('hidden');
}

async function payPenalty(penaltyType, penaltyText, button, statusElement) {
    button.disabled = true;
    button.innerText = "Recording... ⏳";
    
    let response;
    let result;
    try {
        response = await fetch('/api/pay_penalty', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrfToken
            },
            body: JSON.stringify({
                day: currentPenaltyDay,
                penalty: penaltyText,
                penalty_type: penaltyType
            })
        });
        result = await response.json();
    } catch {
        statusElement.innerText = "Unable to contact the server. Please try again.";
        button.disabled = false;
        button.innerText = "I completed this penalty";
        return;
    }
    
    if (result.status === "pending_approval") {
        penaltyStatus.innerText = result.message || "";
        const openResponse = await fetch('/api/open_note', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrfToken
            },
            body: JSON.stringify({ day: currentPenaltyDay })
        });
        let openResult;
        try {
            openResult = await openResponse.json();
        } catch {
            statusElement.innerText = "Penalty confirmed, but the updated status could not be loaded.";
            button.innerText = "Waiting for release...";
            return;
        }
        if (openResult.status === "penalty") {
            triggerPenalty(currentPenaltyDay, openResult.penalties);
            penaltyStatus.innerText = result.message || "";
        } else {
            statusElement.innerText = "Penalty confirmed, but the updated status could not be loaded.";
            button.innerText = "Waiting for release...";
        }
    } else {
        statusElement.innerText = result.message || "Unable to record the penalty.";
        button.disabled = false;
        button.innerText = "I completed this penalty";
    }
}

function closePopups() {
    if(notePopup) notePopup.classList.add('hidden');
    if(penaltyPopup) penaltyPopup.classList.add('hidden');
}