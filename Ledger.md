# Ledger

Open loops: every request that is waiting on someone (you, another person, or the assistant). Write it only through `python scripts/ledger.py add / close / update`, then run `python scripts/make_hot.py`. Sessions load the short summary in `logs/hot.md`, not this file.

Format: `- [ ] what | waiting on: who | since YYYY-MM-DD | next: what happens next (date if any)`.
Closed lines become `- [x] ✅ YYYY-MM-DD <outcome>. Was: <original line>`. Words like HOLD, HELD, PAUSED or "Do not" at the start of a line make it a standing hold.

## Open
- [ ] Example: reply to the landlord about the lease renewal, draft is in Gmail | waiting on: Me ("send") | since 2030-01-01 | next: 1/3
- [ ] Example: register the nightly reset job (run jobs/windows/Register-Jobs.ps1 once) | waiting on: Me | since 2030-01-01
- [ ] Example: quote for the kitchen repair | waiting on: the contractor | since 2030-01-01 | next: follow up 1/8
