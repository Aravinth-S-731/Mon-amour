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
const penaltyTextElement = document.getElementById('penalty-text');
const penaltyStatus = document.getElementById('penalty-status');
const penaltyDescription = document.getElementById('penalty-description');
const confirmPenaltyBtn = document.getElementById('confirm-penalty-btn');

let currentPenaltyDay = null;
let currentPenaltyText = "";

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
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ day: day })
        });
        
        const result = await response.json();

        if (result.status === "success") {
            showNote(day, result.note);
            // Visually update the card
            card.classList.remove('today', 'missed');
            card.classList.add('opened');
            card.querySelector('.icon').innerText = "📖";
        } 
        else if (result.status === "penalty") {
            triggerPenalty(
                day,
                result.penalty_text,
                result.penalty_completed,
                result.penalty_type
            );
        }
    });
});

function showNote(day, text) {
    closePopups();
    noteTitle.innerText = `Day ${day} 💌`;
    noteContent.innerText = text;
    notePopup.classList.remove('hidden');
}

// Accepts the dynamic text from the server
function triggerPenalty(day, serverPenaltyText, penaltyCompleted, penaltyType) {
    currentPenaltyDay = day;
    currentPenaltyText = serverPenaltyText;
    penaltyDescription.innerText = penaltyType === "scheduled"
        ? "Scheduled weekly penalty: Complete it to unlock this day:"
        : "Missed-day penalty: Complete it to unlock this day:";
    penaltyTextElement.innerText = currentPenaltyText;
    penaltyStatus.innerText = penaltyCompleted
        ? "Penalty confirmed. Waiting for Arvi to release this day."
        : "";
    confirmPenaltyBtn.disabled = penaltyCompleted;
    confirmPenaltyBtn.innerText = penaltyCompleted
        ? "Waiting for release..."
        : "I completed this penalty";
    penaltyPopup.classList.remove('hidden');
}

confirmPenaltyBtn.addEventListener('click', async () => {
    confirmPenaltyBtn.disabled = true;
    confirmPenaltyBtn.innerText = "Recording... ⏳";
    
    const response = await fetch('/api/pay_penalty', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ day: currentPenaltyDay, penalty: currentPenaltyText })
    });
    
    const result = await response.json();
    
    if (result.status === "pending_approval") {
        penaltyStatus.innerText = result.message;
        confirmPenaltyBtn.innerText = "Waiting for release...";
    } else {
        penaltyStatus.innerText = result.message || "Unable to record the penalty.";
        confirmPenaltyBtn.disabled = false;
        confirmPenaltyBtn.innerText = "I completed this penalty";
    }
});

function closePopups() {
    if(notePopup) notePopup.classList.add('hidden');
    if(penaltyPopup) penaltyPopup.classList.add('hidden');
}