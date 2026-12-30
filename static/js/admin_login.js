const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
const message = document.getElementById('login-message');

function setupPinGrid(gridId, onComplete) {
    const inputs = [...document.querySelectorAll(`#${gridId} input`)];
    inputs.forEach((input, index) => {
        input.addEventListener('input', () => {
            input.value = input.value.replace(/[^0-9]/g, '').slice(0, 1);
            if (input.value && index < inputs.length - 1) {
                inputs[index + 1].focus();
            }
            if (index === inputs.length - 1 &&
                inputs.every(item => /^[0-9]$/.test(item.value))) {
                onComplete(inputs.map(item => item.value).join(''));
            }
        });
        input.addEventListener('keydown', event => {
            if (event.key === 'Backspace' && !input.value && index > 0) {
                inputs[index - 1].focus();
            }
        });
    });
    return inputs;
}

function pinValue(inputs) {
    return inputs.map(input => input.value).join('');
}

const loginInputs = setupPinGrid('login-pin', async pin => {
    await login(pin);
});

async function login(pin) {
    message.textContent = '';
    const response = await fetch('/admin/login', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
        },
        body: JSON.stringify({ pin })
    });
    const result = await response.json();
    if (result.status === 'success') {
        location.href = result.redirect;
    } else {
        message.textContent = result.message || 'Unable to log in.';
        loginInputs.forEach(input => input.value = '');
        loginInputs[0].focus();
    }
}

document.getElementById('admin-login-form').addEventListener('submit', async event => {
    event.preventDefault();
    const pin = pinValue(loginInputs);
    if (!/^[0-9]{6}$/.test(pin)) {
        message.textContent = 'Enter all 6 PIN digits.';
        return;
    }
    await login(pin);
});

function showForgot() {
    document.getElementById('pin-view').classList.add('hidden');
    document.getElementById('forgot-view').classList.remove('hidden');
    document.getElementById('forgot-step-1').classList.remove('hidden');
    document.getElementById('forgot-step-2').classList.add('hidden');
    message.textContent = '';
}

function showPin() {
    document.getElementById('forgot-view').classList.add('hidden');
    document.getElementById('pin-view').classList.remove('hidden');
    message.textContent = '';
}

async function requestReset() {
    message.textContent = '';
    const response = await fetch('/admin/forgot', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
        },
        body: JSON.stringify({ confirm: 'yes' })
    });
    const result = await response.json();
    if (result.status === 'success') {
        document.getElementById('forgot-step-1').classList.add('hidden');
        document.getElementById('forgot-step-2').classList.remove('hidden');
        message.textContent = result.message;
    } else {
        message.textContent = result.message || 'Unable to request a reset.';
    }
}

const resetInputs = setupPinGrid('reset-code', () => {});
const newPinInput = document.getElementById('new-pin');
newPinInput.addEventListener('input', () => {
    newPinInput.value = newPinInput.value.replace(/[^0-9]/g, '').slice(0, 6);
});

document.getElementById('admin-reset-form').addEventListener('submit', async event => {
    event.preventDefault();
    const code = pinValue(resetInputs);
    const newPin = document.getElementById('new-pin').value.trim();
    if (!/^[0-9]{6}$/.test(code) || !/^[0-9]{6}$/.test(newPin)) {
        message.textContent = 'Enter a 6-digit code and a 6-digit new PIN.';
        return;
    }
    const response = await fetch('/admin/reset', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
        },
        body: JSON.stringify({ code, new_pin: newPin })
    });
    const result = await response.json();
    if (result.status === 'success') {
        message.textContent = result.message;
        setTimeout(showPin, 1200);
    } else {
        message.textContent = result.message || 'Unable to reset the PIN.';
    }
});
