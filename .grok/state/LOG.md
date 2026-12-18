# Integration log

- P1: keep the public walkthrough independent. Never copy fixture assignments into the live office or erase the previous workspace.
- Vision: tower-bound uploads, 3 MiB batches and CLI publishing. Verified by P1 and QA through HTTP, including repeated photos, review, restart and no automatic assignment.
- Field: require registered resources and accepted dispatch. Verified by independent QA through a full recorded repair, safety checks, restart and PDF. No live call or paid request.
- Independent QA: SQLite cutover preserves legacy approvals, photos and events without importing them. Local supplier cache discrepancy corrected and covered by a regression test.
- Office and design: independent browser verification caught form ID shadowing, fixed before a second empty PostgreSQL run. Registered tower → manual photo review → approval, technicians, outages, stock, zoom, panning, pin details and mobile navigation passed. Verified both recorded stock counts, approval and stored photo from a separate PostgreSQL connection.
- P1: 65 tests, Ruff, JS syntax and whitespace checks passed. No production changes.
