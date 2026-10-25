// Tailwind only lays things out (grid, flex, breakpoints); preflight is off so it never touches the HUD styling in web/index.html.
module.exports = { content: ["web/index.html"], corePlugins: { preflight: false }, theme: { extend: {} }, plugins: [] };
