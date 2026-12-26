# HANDOFF

## 2026-12-25 (βράδυ): διορθώσεις στην αρχική σελίδα

**Τι έγινε** (`Dashboard.tsx`, `RoomSection.tsx`, `DeviceCard.tsx`):
- Κινητό: οι κάρτες δεν βγαίνουν πια έξω από τη δεξιά άκρη (το grid ήθελε `grid-cols-1`), και τα μεγάλα ονόματα γράφονται σε δύο γραμμές.
- Υπολογιστής: η πρόσφατη δραστηριότητα πήγε κάτω από τα φώτα, και καιρός και βάρος έχουν ίδιο ύψος.

**Έλεγχοι:** build εντάξει, backend 128 passed / 1 skipped, MCP 16 passed. Η σελίδα ελέγχθηκε τοπικά με δοκιμαστικά δεδομένα σε κινητό και υπολογιστή. Μετά ανέβηκε στην πλακέτα και ελέγχθηκε και εκεί (κινητό και υπολογιστής).

**Πλακέτα:** τρέχει το νέο build. Η προηγούμενη έκδοση είναι στο `~/lychnos-dist-2026-12-25`. Άλλαξε μόνο το `frontend/dist`, όχι ο κώδικας του repo εκεί.

**Commit:** στο `main`.

## 2026-12-24 (βράδυ): το Lychnos μεταφέρθηκε στο UNO Q

**Πού τρέχει:** μόνο στο UNO Q (Debian 13, Python 3.13.5, ARM64, 2 GB RAM), στο `~/lychnos-mcp`, ως systemd user service `smarthome-control` με linger. Στο PC το backend έκλεισε και το task `SmartHomeControl` αφαιρέθηκε (ήθελε δικαιώματα διαχειριστή, και μέχρι τότε το ξαναξεκινούσε μόνο του). Τα δεδομένα του PC μένουν στη θέση τους.

**Τι έγινε:** SSH με κλειδί, δέσμευση IP στο router, `backend/.env` με `SHC_SECRET_STORE=file`, αντιγραφή βάσης, κωδικού και token, νέο κλειδί Sonoff από τον χρήστη. Το MCP (`.mcp.json` και Claude Desktop) δείχνει στην πλακέτα με `SHC_API_URL`.

**Έλεγχοι:** Στην πλακέτα 129 backend tests passed. Sonoff και Govee επιβεβαίωσαν εντολή. Το Claude ανάβει φώτα μέσω της πλακέτας. Το `lychnos.local` αργεί περίπου 6 s από το PC, οπότε χρησιμοποιούμε την IP.
Η ζυγαριά (Bluetooth) κατέγραψε ζύγισμα στην πλακέτα.

**Επόμενο βήμα:** σταθερή IP και για το Govee, κλειδί Govee για music mode (προαιρετικό), θερμοκρασία με το καπάκι. Τα logs του Linux έχουν ήδη όριο 50 MB. Αυτοματισμός δοκιμάστηκε στην πλακέτα στις 25/12 (`all_confirmed`).
**Νέα αρχική σελίδα (25/12):** φώτα πρώτα σε μικρές κάρτες, χρώμα/εφέ σε πτυσσόμενο τμήμα, καιρός/βάρος/πρόγραμμα σε δεξιά στήλη (κάτω στο κινητό). Τρέχει στην πλακέτα. Η παλιά έκδοση: `~/lychnos-dist-old` στην πλακέτα.
**Κάρτα πλακέτας (26/12):** `host_service.py` και `GET /api/system/host` (μόνο Linux: θερμοκρασία, CPU, RAM, δίσκοι, Wi-Fi, uptime, ιστορικό μίας ώρας στη μνήμη), κάρτα `HostCard.tsx` στην αρχική. Οι μετρήσεις δοκιμάστηκαν πάνω στην πλακέτα. Τρέχει στην πλακέτα από 26/12.
**Αντίγραφα:** το task `LychnosBackup` του PC φέρνει κάθε μέρα στις 21:00 τα `lychnos-*.db` της πλακέτας στο `%USERPROFILE%\LychnosBackups`. Δοκιμάστηκε, το αντίγραφο ανοίγει σωστά.
**Οθόνη LED:** παίζει το σήμα του Arduino, εφαρμογή App Lab `~/ArduinoApps/arduino-logo` στην πλακέτα (όχι στο repo), ορισμένη ως default app. Υπάρχει και η `lychnos-lamp`, σταματημένη. Ξεκίνησε μόνο του μετά από πλήρη αναβάθμιση (`apt upgrade`) και reboot, μαζί με το Lychnos. Μένει: θερμοκρασία όταν μπει στο κουτί (Σάββατο 26/12).
**Ανοιχτό:** το `ewelink_setup` αδειάζει το `ewelink_devices.json` όταν ο λογαριασμός δεν έχει συσκευές. Καλύτερα να μην το αγγίζει.
**Reboot:** η πλακέτα ανοίγει μόνη της με την ίδια IP, αλλά το backend ξεκινούσε 8 s πριν από το Wi-Fi και το Sonoff έμενε offline. Το `scripts/install-autostart.sh` βάζει πλέον `ExecStartPre` που περιμένει δίκτυο έως 5 λεπτά, και το ίδιο μπήκε στο unit της πλακέτας. Στο δεύτερο reboot περίμενε 46 s για το Wi-Fi. Το Sonoff βρέθηκε περίπου 45 s μετά την εκκίνηση του backend (έτρεχε και χειροκίνητη αναζήτηση mDNS, που ίσως βοήθησε)· αλλιώς το ξαναψάχνει μόνο του το `_watch_missing`.
**Dashboard:** το μήνυμα στις ειδοποιήσεις browser δεν στέλνει πια στο `127.0.0.1` (`frontend/src/lib/i18n.ts`)· το νέο build είναι στην πλακέτα.
**Commits:** όλα τα παραπάνω είναι στο `main`.

## 2026-12-24: έτοιμος ο κώδικας για το Arduino UNO Q

**Branch:** `feat/file-secret-store`, με merge στο `main`.

**Τι έγινε:**
- Νέα ρύθμιση `SHC_SECRET_STORE`: `keyring` (προεπιλογή, όπως πριν στα Windows) ή `file`, που κρατά τα κλειδιά στο `<data dir>/secrets.json` (μόνο για τον χρήστη, 0600, χωρίς κρυπτογράφηση). Στο UNO Q θέλει `file`, γιατί εκεί δεν υπάρχει ξεκλείδωτο keyring.
- Τη χρησιμοποιούν όλοι: Sonoff, Govee music mode, Telegram, email, ntfy, Web Push (`backend/app/core/secrets.py`). Νέα tests: `backend/tests/test_secrets.py`.

**Έλεγχοι:** Windows 128 passed, 1 skipped· MCP 16 passed· Linux (WSL Ubuntu, Python 3.12, x86) 129 passed. Στο WSL έγινε κανονική εγκατάσταση με τις ρυθμίσεις του οδηγού και το backend άνοιξε. Τα βασικά πακέτα έχουν έτοιμα wheels για ARM64/Python 3.13. Το `test_vacation_switches_lights_and_cleans_up` πέρασε αυτή τη φορά· η αιτία της παλιάς αποτυχίας δεν βρέθηκε.
**Δεν δοκιμάστηκαν:** πραγματικό UNO Q, Bluetooth, φώτα από Linux, systemd service.

**Commits:** έλεγχος παρουσίας για κινητά σε ύπνο, προεπιλεγμένη θύρα 3100, αποθήκευση κλειδιών σε αρχείο. Δεν μένει τίποτα χωρίς commit.

**Επόμενο βήμα:** στήσιμο της πλακέτας με τον οδηγό. Ο οδηγός (artifact «Στήσιμο UNO Q») ενημερώθηκε στις 24/12 με το `SHC_SECRET_STORE=file` και τις εντολές για τα κλειδιά. Το UNO Q έρχεται στις 24/12.

## 2026-12-07: το backend κόλλησε στην εκκίνηση μετά από αδρανοποίηση

**Τι έγινε:** Τα Windows ξύπνησαν από αδρανοποίηση στις 21:54 και το autostart ξεκίνησε το backend αμέσως, ενώ ο προσαρμογέας Bluetooth δεν ήταν έτοιμος (BTHUSB event 18). Η σάρωση της ζυγαριάς (bleak/WinRT) κόλλησε μέσα στο event loop. Το backend δεν άνοιξε ποτέ τη θύρα 3100 και κρατούσε κλειδωμένη τη βάση (`database is locked` σε κάθε νέα εκκίνηση). Το Task Scheduler δεν το ξαναξεκίνησε, γιατί η διεργασία δεν πέθανε.

**Διόρθωση (χωρίς commit):**
- `backend/app/services/scale_service.py`: το `bleak_scan` τρέχει σε δικό του thread με δικό του event loop. Αν δεν ακούει μέσα σε 30 s, βγάζει `TimeoutError` και η ζυγαριά ξαναδοκιμάζει σε 60 s. Όσο το κολλημένο thread ζει, δεν ξεκινά δεύτερο.
- `backend/app/core/watchdog.py` (νέο): ένα thread ρωτά κάθε 5 s το event loop. Αν δεν απαντήσει σε 60 s, ή αν η εκκίνηση δεν τελειώσει σε 180 s, ξεκινά νέα διεργασία με την ίδια εντολή και τερματίζει την τρέχουσα. Ενεργό μόνο από το `python -m app` (`create_app(..., watchdog=True)`).
- `backend/app/main.py`, `backend/app/__main__.py`: σύνδεση του watchdog.
- `backend/tests/test_watchdog.py` (νέο): 6 tests.
- Νέα `AGENTS.md`, `CLAUDE.md` και αυτό το αρχείο.

**Έλεγχοι:** 124/125 tests περνούν. Το `test_vacation_switches_lights_and_cleans_up` αποτυγχάνει και χωρίς τις αλλαγές. Πραγματική σάρωση BLE από το νέο thread: βρήκε 11 συσκευές σε 8 s. Η επανεκκίνηση του watchdog δοκιμάστηκε σε πραγματική διεργασία (pythonw). Το backend τρέχει με τον νέο κώδικα και η ζυγαριά είναι σε `listening`.

**Χωρίς commit:** εκτός από τα παραπάνω, υπήρχαν ήδη αλλαγές άλλης δουλειάς (config.py, presence_service.py, scripts, frontend, mcp client κ.ά.), που δεν τις άγγιξα.

**Επόμενο βήμα:** commit όταν το πει ο χρήστης. Ανοιχτό: γιατί αποτυγχάνει το `test_vacation_switches_lights_and_cleans_up`.
