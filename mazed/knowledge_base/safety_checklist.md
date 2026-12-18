# Safety checklist

Same text as P1 mock data (`checks` in `backend/mock.json`). Read one item at a time on the call. The spoken gate still uses get_safety_checklist and log_check.

| ID | Text |
| --- | --- |
| C1 | Authorized isolation verified |
| C2 | Site safety briefing completed |
| C3 | Weather cleared by site lead |

A failed item stops the job. The agent logs it and hands the call to the duty engineer.
