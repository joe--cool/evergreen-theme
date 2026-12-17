function bindDesignPair() {
  const checker = document.querySelector('[data-pair-checker]');
  const foreground = checker.querySelector('[data-pair-foreground]');
  const background = checker.querySelector('[data-pair-background]');
  const example = checker.querySelector('[data-pair-example]');
  const result = checker.querySelector('[data-pair-result]');

  function updatePair() {
    const ratio = contrast(foreground.value, background.value);
    const normalText = ratio >= 4.5
      ? 'Meets 4.5:1 for regular text.'
      : 'Below 4.5:1 for regular text. Try a different text color or color behind it.';
    const largeText = ratio >= 3
      ? 'Meets 3:1 for large text and important graphical details.'
      : 'Below 3:1 for large text and important graphical details.';
    const sameBrightness = ratio === 1 ? ' These colors have the same brightness.' : '';
    example.style.color = foreground.value;
    example.style.backgroundColor = background.value;
    result.textContent = `Contrast ${(Math.floor(ratio * 100) / 100).toFixed(2)}:1.${sameBrightness} ${normalText} ${largeText}`;
  }

  foreground.addEventListener('change', updatePair);
  background.addEventListener('change', updatePair);
  updatePair();
  checker.hidden = false;
}

bindDesignPair();
document.addEventListener('evergreen:appearance', bindDesignPair);
