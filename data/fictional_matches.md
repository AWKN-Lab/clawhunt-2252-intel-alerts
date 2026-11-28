# Fictional test data (S5-INTEL-030 sample)

All names, enterprises and links below are invented for tests only.

- Managers: `mgr-fict-001`, `mgr-fict-002` (employee accounts `emp-mgr-fict-001`, `emp-mgr-fict-002`).
- Member account used only as a negative case: `member-fict-001`
  (must never receive an alert; the stub refuses it).
- Items: `item-fict-001` / `item-fict-002` / `item-fict-003`.
- Enterprises: Fictional Enterprise Alpha / Beta / Gamma.
- Source links: `https://example.invalid/policy/<letter>` (`.invalid`
  never resolves).
- Approval times used in tests: 2026-11-28 10:30 (morning, sent at
  once) and 2026-11-28 18:30 (evening, sent 2026-11-29 09:00).
- Scores used: 84 (below threshold, no alert), 85 (boundary, alert),
  90 (high relevance).
