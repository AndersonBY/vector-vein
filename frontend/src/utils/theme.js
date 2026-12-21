/**
 * Theme synchronization for document root, portaled overlays, and Markdown styles.
 */

function syncDocumentTheme(theme) {
  if (typeof document === 'undefined' || !document.documentElement) {
    return
  }
  const normalized = theme === 'dark' ? 'dark' : 'default'
  const root = document.documentElement
  root.dataset.theme = normalized
  root.classList.toggle('theme-dark', normalized === 'dark')
  root.classList.toggle('theme-default', normalized !== 'dark')
  root.style.colorScheme = normalized === 'dark' ? 'dark' : 'light'
}

export function setTheme(theme) {
  syncDocumentTheme(theme)
  loadMarkdownThemeCSS(theme)
}

async function loadMarkdownThemeCSS(theme) {
  if (typeof document === 'undefined' || !document.head) {
    return
  }
  const existingStyles = document.querySelectorAll('style[data-theme-markdown-style]')
  existingStyles.forEach((style) => style.remove())

  try {
    if (theme === 'dark') {
      const darkCSS = await import('github-markdown-css/github-markdown-dark.css?inline')
      injectCSS(darkCSS.default, 'dark')
    } else {
      const lightCSS = await import('github-markdown-css/github-markdown-light.css?inline')
      injectCSS(lightCSS.default, 'light')
    }
  } catch (error) {
    console.error('Failed to load theme CSS:', error)
  }
}

function injectCSS(cssContent, theme) {
  const style = document.createElement('style')
  style.textContent = `${cssContent}\n.markdown-body {\n  background-color: transparent;\n  color: var(--vv-text-primary, inherit);\n}\n`
  style.setAttribute('data-theme-markdown-style', theme)
  document.head.appendChild(style)
}

export function initTheme(theme) {
  syncDocumentTheme(theme)
  loadMarkdownThemeCSS(theme)
}
