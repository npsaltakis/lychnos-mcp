# HANDOFF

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
