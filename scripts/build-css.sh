#!/bin/sh
# Compiles the Tailwind classes used in web/index.html into web/tailwind.css (minified). Needs node; rerun after changing classes.
cd "$(dirname "$0")/.." && echo '@tailwind utilities;' > /tmp/jarvis-tw-in.css && npx --yes tailwindcss@3.4.17 -c tailwind.config.js -i /tmp/jarvis-tw-in.css -o web/tailwind.css --minify
