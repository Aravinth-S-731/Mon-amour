const popupOverlay = document.getElementById('popup-overlay');
const codePopupOverlay = document.getElementById('code-popup-overlay');
const continueBtn = document.getElementById('continue-btn');
const skipAnimationBtn = document.getElementById('skip-animation-btn');
const startBtn = document.getElementById('start-btn');
const typewriterElement = document.getElementById('typewriter');
const text = `Hi! 😊
So today's a special day for you.

But before we begin, I need you to be fully here.

This journey will take around 15 minutes.
Can you stay with me for a while?

If yes... let’s begin.`;

let i = 0;
let typewriterTimeout = null;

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

continueBtn.addEventListener('click', () => {
  // Hide intro container and continue button
  document.querySelector('.intro-container').style.display = 'none';

  // Show second popup form for code entry
  codePopupOverlay.classList.remove('hidden');
});
