# GoTrust Facturatie Frontend

Modern, snel, Nederlandstalig frontend portaal voor Central Invoicing & Peppol Hub.

## Tech Stack

- React 18 + TypeScript
- Vite (build tool)
- React Router (routing)
- TanStack Query (data fetching & caching)
- Axios (HTTP client)
- React Hook Form + Zod (forms & validation)
- Tailwind CSS (styling)
- Radix UI (accessible components)
- Recharts (charts)
- date-fns (date formatting)

## Setup

```bash
cd frontend
npm install
npm run dev
```

De app draait op http://localhost:3000

## Build

```bash
npm run build
```

Output in `dist/` directory.

## Environment Variables

Maak een `.env` bestand:

```bash
VITE_API_BASE_URL=/api/v1
VITE_APP_NAME=GoTrust Facturatie
```

## Backend Integratie

Het frontend verwacht dat de backend beschikbaar is op `/api/v1`.

Voor development: Vite proxy configureert automatisch `/api` naar `http://localhost:3005`.

## TODO: Backend Auth Endpoint

Het frontend heeft een session-based auth flow nodig. De backend moet deze endpoints implementeren:

- `POST /api/v1/auth/session` - Maak session token van API key
- `GET /api/v1/auth/me` - Haal huidige gebruiker op

Zie `docs/BACKEND_TODO.md` voor details.

Voor nu gebruikt het frontend een fallback "dev mode" waarbij de API key direct wordt gebruikt (alleen voor development).

## Deployment

1. Build: `npm run build`
2. Serve `dist/` directory via Nginx
3. Configureer Nginx om `/api` te proxy'en naar backend

Zie `DEPLOYMENT.md` voor volledige deployment instructies.



