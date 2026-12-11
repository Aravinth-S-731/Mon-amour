const popupOverlay = document.getElementById('popup-overlay');
const codePopupOverlay = document.getElementById('code-popup-overlay');
const continueBtn = document.getElementById('continue-btn');
const skipAnimationBtn = document.getElementById('skip-animation-btn');
const startBtn = document.getElementById('start-btn');
const typewriterElement = document.getElementById('typewriter');
const loginMethodInput = document.getElementById('login-method');
const loginInput = document.getElementById('code-input');
const backupCodeInput = document.getElementById('backup-code-input');
const pinEntryContainer = document.getElementById('pin-entry-container');
const pinSlots = Array.from(document.querySelectorAll('.pin-slot'));
const pinLoginContainer = document.getElementById('pin-login-container');
const backupLoginContainer = document.getElementById('backup-login-container');
const toggleLoginModeBtn = document.getElementById('toggle-login-mode');
const loginError = document.getElementById('login-error');
const text = `Hi! 😊
So today's a special day for you.

But before we begin, I need you to be fully here.

This journey will take around 15 minutes.
Can you stay with me for a while?

If yes... let’s begin.`;

let i = 0;
let typewriterTimeout = null;

function setLoginMode(mode) {
  const isPin = mode === 'pin';
  loginMethodInput.value = mode;
  pinLoginContainer.classList.toggle('hidden', !isPin);
  backupLoginContainer.classList.toggle('hidden', isPin);
  loginInput.disabled = !isPin;
  backupCodeInput.disabled = isPin;
  backupCodeInput.required = !isPin;
  loginInput.value = '';
  backupCodeInput.value = '';
  toggleLoginModeBtn.textContent = isPin ? 'Use backup code' : 'Use PIN instead';
  updatePinSlots();
}

function updatePinSlots() {
  const enteredDigits = loginInput.value.length;
  pinSlots.forEach((slot, index) => {
    slot.classList.toggle('is-filled', index < enteredDigits);
    slot.classList.toggle('is-current', index === enteredDigits && enteredDigits < pinSlots.length);
  });
}

function typeWriter() {
  if (i < text.length) {
    typewriterElement.textContent += text.charAt(i);
    i++;
    typewriterTimeout = setTimeout(typeWriter, 60);
  } else {
    continueBtn.classList.remove('hidden');
    skipAnimationBtn.classList.add('hidden');
  }
}

function skipAnimation() {
  if (typewriterTimeout) {
    clearTimeout(typewriterTimeout);
  }

  i = text.length;
  typewriterElement.textContent = text;
  continueBtn.classList.remove('hidden');
  skipAnimationBtn.classList.add('hidden');
}

startBtn.addEventListener('click', () => {
  popupOverlay.style.display = 'none';
  typeWriter();
});

skipAnimationBtn.addEventListener('click', skipAnimation);

setLoginMode(loginMethodInput.value);
loginInput.addEventListener('input', () => {
  loginInput.value = loginInput.value.replace(/\D/g, '').slice(0, pinSlots.length);
  updatePinSlots();
  if (loginError.textContent.trim() === 'Incorrect PIN.') {
    loginError.classList.add('hidden');
    pinEntryContainer.classList.remove('is-error');
  }
});
pinEntryContainer.addEventListener('click', () => loginInput.focus());
backupCodeInput.addEventListener('input', () => loginError.classList.add('hidden'));
toggleLoginModeBtn.addEventListener('click', () => {
  setLoginMode(loginMethodInput.value === 'pin' ? 'backup' : 'pin');
  loginError.classList.add('hidden');
  pinEntryContainer.classList.remove('is-error');
});

continueBtn.addEventListener('click', () => {
  // Hide intro container and continue button
  document.querySelector('.intro-container').style.display = 'none';

  // Show second popup form for code entry
  codePopupOverlay.classList.remove('hidden');
});
