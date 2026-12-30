const csrfToken = document.querySelector('meta[name="csrf-token"]').content;

async function reportDeferredCompleted(day, penaltyType, penaltyText) {
    const response = await fetch('/api/defer_penalty_completed', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
        },
        body: JSON.stringify({
            day,
            penalty_type: penaltyType,
            penalty: penaltyText
        })
    });
    const result = await response.json();
    alert(result.message || (result.status === 'pending_admin'
        ? 'Completion reported.'
        : 'Unable to report completion.'));
    if (result.status === 'pending_admin') location.reload();
}

document.querySelectorAll('.deferred-report').forEach(button =>
    button.addEventListener('click', () =>
        reportDeferredCompleted(
            Number(button.dataset.day),
            button.dataset.type,
            button.dataset.text
        )
    )
);
