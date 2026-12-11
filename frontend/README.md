# JobApplier frontend

Next.js 16 (App Router) + TypeScript + Tailwind CSS 4. UI only: all data and business
logic come from the FastAPI backend (`NEXT_PUBLIC_API_URL`).

```powershell
npm install
copy .env.example .env.local
npm run dev        # http://localhost:3000
npm run lint; npm run typecheck; npm run build
```

See the root `README.md` and `docs/` for architecture.
