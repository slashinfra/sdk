# Live desktop

Watch an automation run in a VM and take over when it gets stuck. The backend drives the VM's Chromium with Playwright over CDP (`vm.browser.connect`): it opens DuckDuckGo, types a search and scrolls. The page embeds `vm.desktop.link()` in an iframe, so the user sees the screen live and can use the mouse and keyboard; noVNC, a browser farm and their plumbing stay out of your app.

The page holds only the desktop view link. It is full control of that one VM for 15 minutes, like handing someone the desktop, so mint it on your server for the person who should have it and keep it out of logs. The backend keeps the API key.

```sh
export SI_API_KEY=si_key_...
uv run 04-live-desktop/server.py       # Python; or: bun 04-live-desktop/server.ts
# open http://localhost:3000
```

```text
http://localhost:3000
```

The first page load wakes the VM, starts Chromium on its desktop and plays the search; the iframe follows it live.

See [embed the desktop](https://slashinfra.com/docs/build/embed-the-desktop) and [browser and desktop](https://slashinfra.com/docs/platform/browser-and-desktop).
