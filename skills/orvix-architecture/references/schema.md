# Starting SQLite schema

This was the starting point for `engine/src/orvix_engine/store/migrations/0001_init.sql`, which is now the source of truth; update this file when migrations change. The schema version is `PRAGMA user_version` (no table), and connection pragmas (WAL, foreign keys, busy timeout) are set per connection, not in migrations.

Conventions: ids are TEXT ULIDs (sortable, generated in Python); times are INTEGER unix milliseconds; JSON columns are TEXT checked with `json_valid`; every table is `STRICT`.

```sql
CREATE TABLE settings (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL CHECK (json_valid(value))   -- e.g. consent, active_model, active_adapter_id
) STRICT;

CREATE TABLE projects (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at INTEGER NOT NULL
) STRICT;

CREATE TABLE conversations (
  id TEXT PRIMARY KEY,
  project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
  title TEXT,
  learn INTEGER NOT NULL DEFAULT 1 CHECK (learn IN (0,1)),   -- per-chat "never learn from this"
  created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
) STRICT;

CREATE TABLE turns (
  id TEXT PRIMARY KEY,
  conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  parent_turn_id TEXT REFERENCES turns(id),        -- regenerations are siblings with the same parent
  role TEXT NOT NULL CHECK (role IN ('system','user','assistant','tool')),
  content TEXT NOT NULL,
  tool_calls TEXT CHECK (tool_calls IS NULL OR json_valid(tool_calls)),
  model_id TEXT, adapter_id TEXT REFERENCES adapters(id),
  gen_params TEXT CHECK (gen_params IS NULL OR json_valid(gen_params)),
  prompt_tokens INTEGER, completion_tokens INTEGER, finish_reason TEXT,
  created_at INTEGER NOT NULL
) STRICT;
CREATE INDEX turns_conv ON turns(conversation_id, created_at);

CREATE TABLE signals (
  id TEXT PRIMARY KEY,
  turn_id TEXT NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('regenerate','edit','copy','correction','tool_error','tool_success','thumbs_up','thumbs_down')),
  polarity INTEGER NOT NULL CHECK (polarity IN (-1,0,1)),
  payload TEXT CHECK (payload IS NULL OR json_valid(payload)),   -- edit: {"edited_text": ...}; correction: {"user_text": ...}
  created_at INTEGER NOT NULL
) STRICT;
CREATE INDEX signals_turn ON signals(turn_id);

CREATE TABLE judgments (
  id TEXT PRIMARY KEY,
  turn_id TEXT NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
  judge TEXT NOT NULL CHECK (judge IN ('laya','llm_local','llm_api','ground_truth')),
  judge_version TEXT NOT NULL,                   -- checkpoint / model id + rubric version
  verdict TEXT NOT NULL CHECK (verdict IN ('good','bad','unsure')),
  confidence REAL,                               -- calibrated where the judge supports it
  detail TEXT CHECK (detail IS NULL OR json_valid(detail)),   -- per-question answers, rationale
  created_at INTEGER NOT NULL
) STRICT;
CREATE INDEX judgments_turn ON judgments(turn_id, judge);

CREATE TABLE dataset_items (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('sft','dpo','eval_personal','eval_regression','replay')),
  source_turn_id TEXT REFERENCES turns(id) ON DELETE SET NULL,
  row TEXT NOT NULL CHECK (json_valid(row)),      -- the exact JSONL row written for training (already redacted)
  redaction_version TEXT NOT NULL,
  used_in_run TEXT,                               -- run id that first consumed it
  created_at INTEGER NOT NULL
) STRICT;

CREATE TABLE adapters (
  id TEXT PRIMARY KEY,
  version INTEGER NOT NULL,                      -- shown in UI as "v7"
  base_model TEXT NOT NULL,
  parent_adapter_id TEXT REFERENCES adapters(id),
  path TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('training','candidate','active','retired','rejected')),
  train_config TEXT NOT NULL CHECK (json_valid(train_config)),
  created_at INTEGER NOT NULL
) STRICT;
CREATE UNIQUE INDEX one_active_adapter ON adapters(base_model) WHERE status = 'active';

CREATE TABLE eval_runs (
  id TEXT PRIMARY KEY,
  adapter_id TEXT NOT NULL REFERENCES adapters(id) ON DELETE CASCADE,
  baseline_adapter_id TEXT REFERENCES adapters(id),
  suite TEXT NOT NULL CHECK (suite IN ('personal','regression')),
  win_rate REAL, regression_score REAL, passed INTEGER NOT NULL CHECK (passed IN (0,1)),
  detail TEXT CHECK (detail IS NULL OR json_valid(detail)),
  created_at INTEGER NOT NULL
) STRICT;

CREATE TABLE connectors (
  id TEXT PRIMARY KEY, name TEXT NOT NULL,
  transport TEXT NOT NULL CHECK (transport IN ('stdio','http')),
  config TEXT NOT NULL CHECK (json_valid(config)),   -- command/args/env names or url; never secret values
  enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0,1)),
  created_at INTEGER NOT NULL
) STRICT;
```

Write ownership: the engine writes `settings`, `projects`, `conversations`, `turns`, `signals`, Laya rows in `judgments`, `connectors`. The trainer writes LLM/ground-truth rows in `judgments`, `dataset_items`, `adapters`, `eval_runs`. Promotion (`candidate` -> `active`, old `active` -> `retired`) happens in one transaction.
