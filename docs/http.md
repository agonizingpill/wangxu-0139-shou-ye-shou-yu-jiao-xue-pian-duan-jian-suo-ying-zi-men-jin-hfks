# JSON transport

A client posts a JSON object with `role` and `password` to `/session`. Send the returned token as `Authorization: Bearer <token>`. `GET /commands` lists operations permitted for this role. `POST /commands/{operation}` accepts a JSON object. All successful responses contain JSON.

Supply an `Idempotency-Key` for a mutation that may be retried. The same operation, role and body return the stored result. Reusing the key with a different body returns 409. An operation that fails rolls back its mutation and its reply record. Currently `submit-timing-result` is the only command that stores replay replies; other commands ignore the header because their authorization-sensitive reads must always see the latest committed state. A retried hand-in is additionally guarded by the ledger's natural key `(sheet, teacher, start_ms, stop_ms)`, so a resent receipt never adds a second row of timed work.

`GET /health` checks the database connection without requiring a session. Request bodies are limited to 256 KiB. Keep session responses out of logs.
