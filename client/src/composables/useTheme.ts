import { ref } from 'vue'

const theme = ref(document.documentElement.dataset.theme === 'light' ? 'light' : 'dark')

export function useTheme() {
  function toggleTheme() {
    theme.value = theme.value === 'dark' ? 'light' : 'dark'
    document.documentElement.dataset.theme = theme.value
    try {
      localStorage.setItem('queuekit-theme', theme.value)
    } catch {
      // Theme switching still works when browser storage is unavailable.
    }
  }
  return { theme, toggleTheme }
}
