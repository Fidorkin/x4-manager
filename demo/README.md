# Public X4 Manager preview

The demo is a separate static Cloudflare Worker. It is generated from the same
templates, stylesheet and translations as the LAN application. A dedicated
preview adapter renders missing data and disables printer controls. The build
only copies explicitly allowed public assets; no Python backend, printer API,
configuration directory, credentials, actual hardware data, Admin bindings,
telemetry, or package downloads are present.

Cloudflare Workers Builds configuration:
- Worker name: x4-manager
- Git repository: Fidorkin/x4-manager
- Production branch: main
- Root directory: demo
- Build command: npm run build
- Deploy command: npx wrangler deploy

Builds should run for changes in the entire repository (including templates,
static and app.py outside demo). Keep the workers.dev route public, without
Cloudflare Access. No R2 or D1 required. Local preview: cd demo, npm install,
npm run build, npx wrangler dev. The version is taken from app.py; new sections
must be added to the build route map and demo adapter. Real printer installs
still use the separately tested Python application.

Optional demo analytics: explicit browser consent, random browser/visit IDs, 30-minute navigation inactivity, no IP stored by application. Reports go to X4 API; collection is disabled server-side until Admin enables demo_visits. Withdrawal stops future reporting and clears local IDs; historical records remain. No D1 binding on demo.
