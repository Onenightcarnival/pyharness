const media = window.matchMedia("(prefers-color-scheme: dark)");
export function storedTheme() {
  try {
    return localStorage.getItem("pyh-theme");
  } catch {
    return null;
  }
}
function applyTheme() {
  const theme = storedTheme() || (media.matches ? "dark" : "light");
  document.documentElement.dataset.theme = theme;
}
export function setTheme(choice) {
  try {
    if (choice === "system") localStorage.removeItem("pyh-theme");
    else localStorage.setItem("pyh-theme", choice);
  } catch {
    /* no storage: theme per page load */
  }
  applyTheme();
}

export function wire() {
  media.addEventListener("change", applyTheme);
  applyTheme();
}
