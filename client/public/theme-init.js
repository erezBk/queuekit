// Apply the saved theme before styles or Vue render, preventing a light flash.
try {
  document.documentElement.dataset.theme =
    localStorage.getItem('queuekit-theme') === 'light' ? 'light' : 'dark'
} catch {
  document.documentElement.dataset.theme = 'dark'
}
