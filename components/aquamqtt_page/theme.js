// The page of ESPHome forgets the choice between light and dark. It is only stored if it is not the one of the system.
customElements.whenDefined("esp-app").then(async () => {
  const root = document.documentElement, app = document.querySelector("esp-app");
  // The first update sets the scheme of the system
  await app.updateComplete;
  try {
    const stored = localStorage.getItem("scheme");
    if (stored) app.scheme = stored;
    new MutationObserver(() => {
      const scheme = root.style.colorScheme;
      const system = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
      if (scheme === system) localStorage.removeItem("scheme");
      else localStorage.setItem("scheme", scheme);
    }).observe(root, {attributes: true, attributeFilter: ["style"]});
  } catch (error) {}
});
