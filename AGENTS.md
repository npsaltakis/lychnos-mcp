# AGENTS.md: Lychnos (amart_home_dash)

Κανόνες για κάθε agent (Claude, Gemini, Codex) που δουλεύει σε αυτό το repo.

## Τι είναι

Τοπικό κέντρο ελέγχου για έξυπνα φώτα (Govee, eWeLink/Sonoff, Yeelight, WiZ, Shelly) και ζυγαριά Bluetooth: backend FastAPI, dashboard σε React και MCP server (`smart-home`) για το Claude. Δημόσιο repo: https://github.com/npsaltakis/lychnos-mcp.
Τρέχει στο http://127.0.0.1:3100 και ξεκινά με το login των Windows (Task Scheduler, task `SmartHomeControl`).
Πού σταμάτησε η τελευταία συνεδρία: [`docs/HANDOFF.md`](docs/HANDOFF.md).

## Stack

- **Python 3.11+** (venv στο `.venv`), FastAPI, uvicorn, aiosqlite, httpx, zeroconf, bleak (Bluetooth).
- **Frontend:** React, Vite, Tailwind, TypeScript (`frontend/`, build στο `frontend/dist`, που το σερβίρει το backend).
- **MCP server:** `mcp_server/` (stdio), μιλά στο REST API του backend.
- Δεδομένα και logs: `%USERPROFILE%\.smarthome-control\` (`smarthome.db`, `logs\backend.log`).

## Εντολές

| Τι | Εντολή (PowerShell, από τη ρίζα του repo) |
|---|---|
| Tests backend | `cd backend; ..\.venv\Scripts\python.exe -m pytest -q` |
| Tests MCP | `cd mcp_server; ..\.venv\Scripts\python.exe -m pytest -q` |
| Ένα test | `... -m pytest tests/test_scale.py -q` |
| Build dashboard | `cd frontend; npm run build` (dev: `npm run dev`, http://127.0.0.1:5173) |
| Backend (background) | `scripts\start-backend.ps1` / `stop-backend.ps1` / `status-backend.ps1` |
| Backend (foreground) | `scripts\run-backend.ps1` |
| Autostart | `scripts\install-autostart.ps1` / `uninstall-autostart.ps1` |

Το CI (`.github/workflows/ci.yml`) τρέχει τα tests σε Ubuntu και Windows και κάνει build το dashboard.
**1 test αποτυγχάνει ήδη:** `test_vacation.py::test_vacation_switches_lights_and_cleans_up`. Μια αλλαγή είναι εντάξει όταν δεν προσθέτει καινούργια αποτυχία.

## Δομή

- `backend/app/main.py`: factory της εφαρμογής, η σειρά εκκίνησης των services (lifespan).
- `backend/app/providers/`: ένας provider ανά κατασκευαστή (τοπικό πρωτόκολλο LAN).
- `backend/app/services/`: devices, scenes, automations, presence, vacation, scale, weather, notifications, telegram, backup.
- `backend/app/core/`: config (`SHC_*` env), logging, security, watchdog.
- `backend/app/persistence/`: SQLite και migrations (λίστα `MIGRATIONS`, μόνο προσθήκη στο τέλος).
- `backend/tests/`: pytest (ο fake provider υπάρχει μόνο εδώ).
- `scripts/`: εκκίνηση, autostart και εγγραφή του MCP.

## Συμβάσεις

- Κώδικας, σχόλια, README και commits στα **αγγλικά** (το repo είναι δημόσιο). Το UI έχει ελληνικά και αγγλικά (`frontend/src/lib/i18n.ts`).
- Μια εντολή λέγεται επιτυχής μόνο όταν τη επιβεβαιώσει η ίδια η συσκευή (`confirmed`/`unconfirmed`/`mismatch`/`failed`).
- Τίποτα που μπλοκάρει δεν τρέχει στο event loop: κλήσεις που μπορεί να κολλήσουν (π.χ. WinRT/Bluetooth) πάνε σε δικό τους thread.
- Κανένα όνομα, IP ή MAC του σπιτιού μέσα στον κώδικα· όλα από τις ρυθμίσεις.

## Κανόνες agents

- **Commit και push κάνει μόνο ο Claude**, και μόνο με ρητή εντολή του χρήστη.
- Ο Gemini και το Codex κάνουν edit μόνο στα αρχεία που τους ανέθεσε ο Claude και τελειώνουν με αναφορά. Ο Claude ελέγχει το diff και τρέχει τα tests.
- Ένα αρχείο ανήκει σε έναν agent τη φορά.
- **Ποτέ** δεν διαβάζεις, αντιγράφεις ή στέλνεις σε prompt το `backend/.env`, το token ή τα κλειδιά των συσκευών. Για ρυθμίσεις κοίτα το `.env.example`.
- Στο τέλος κάθε συνεδρίας ενημερώνεται το `docs/HANDOFF.md`.
