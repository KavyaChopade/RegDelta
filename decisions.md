# DECISIONS
- D-001 SQLite + FTS5 + NumPy instead of Postgres/pgvector for MVP. Reason: no Docker/Postgres installed, no measurable benefit at this scale. Revisit Phase 4.
- D-002 Never commit or publish SEBI text. Release IDs, labels, own questions, code, fetch script. Email SEBI for permission. Revisit before any public demo.
- D-003 Subject area: Research Analysts, provisional until the edge count in Step 3.