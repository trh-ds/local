---
name: orvix-trainer
description: Project conventions for the orvix local trainer (engine/trainer, orvix_trainer) - the idle-time pipeline that builds SFT and DPO datasets from judged turns, mixes in replay data, runs LoRA training with mlx-lm-lora as a subprocess, fixes adapter_config.json for mlx-lm loading, runs the eval gate (personal + regression), and promotes or rolls back adapters. Use when editing the trainer, dataset building, training configs, evals, or adapter promotion. Load mlx-dev and orvix-judge alongside.
---

# orvix trainer

A separate process the shell starts only when the Mac is idle, on AC, and cool (see `orvix-shell`; contracts in `ARCHITECTURE.md` section 8). It must be safe to kill at any moment: SIGTERM means "stop within 20 s, leave the DB consistent, exit 12".

## Pipeline (one cycle)

```
1. preflight     schema version known, enough free disk, enough new eligible signals, no other trainer running (lock file)
2. judge batch   Tier-2 + ground truth + optional API on queued turns          -> judgments   (orvix-judge)
3. build data    eligible turns -> SFT / DPO rows, redacted, + replay sample    -> datasets/<run_id>/*.jsonl, dataset_items
4. train         mlx-lm-lora subprocess, LoRA on the BASE model                 -> adapters/<id>/ (status=training -> candidate)
5. eval gate     personal + regression suites vs the current active adapter    -> eval_runs
6. decide        pass: promote (one transaction), exit 0 | fail: status=rejected, exit 10
```

Exit codes: `0` promoted, `10` gate failed, `11` not enough data, `12` interrupted, anything else = error (logged with run id).

## Data rows

Rows are written exactly as mlx-lm-lora reads them, and the same JSON is stored in `dataset_items.row`.

- **SFT** (`train_mode: sft`), multi-turn allowed:
  `{"messages": [{"role": "system", ...}, {"role": "user", ...}, {"role": "assistant", "content": "<good or user-edited reply>"}]}`
  Sources: copied/kept replies that pass eligibility, user edits (the edited text), replies the user accepted after a correction.
- **DPO** (`train_mode: dpo`), single-turn only:
  `{"system": "...", "prompt": "<last user message>", "chosen": "...", "rejected": "..."}`
  mlx-lm-lora's DPO dataset builds `[system, user, assistant]` from these keys, so earlier turns are lost. Only make DPO pairs whose last user message stands on its own; turns that need earlier context go to SFT instead. Sources: edit (chosen = edited, rejected = original), regenerate where the judge preferred the new reply, correction followed by an accepted answer.
- Redact with `orvix_core.redact` before writing. Drop rows over `max_seq_length` rather than truncating replies. Dedupe by normalized prompt.
- Split 90/10 into `train.jsonl` / `valid.jsonl` by conversation, never by row (no leakage across the split).

## Replay and forgetting

Each cycle trains a **fresh adapter on the base model** from: all new eligible items + a replay sample of earlier items (default 1:1, capped), + a small fixed general-instruction replay set shipped with the app. Do not stack adapters on adapters. This keeps runs reproducible and makes base-model migration (P1) just "retrain on the stored dataset".

## Training with mlx-lm-lora

Run it as a subprocess, never in-process: isolation from crashes and memory, and a clean SIGTERM path.

```bash
<venv>/bin/python -m mlx_lm_lora.train --config <data>/datasets/<run_id>/config.yaml
```

```yaml
model: <data>/models/<base>          # base model dir, never a fused model
train: true
train_mode: sft                      # second run: dpo (see below)
train_type: lora                     # lora by default; dora only if evals justify it
data: <data>/datasets/<run_id>
adapter_path: <data>/adapters/<adapter_id>
fuse: false                          # backend default is TRUE: always set false
num_layers: 16
lora_parameters: {rank: 8, scale: 10.0, dropout: 0.0}
batch_size: 1
gradient_accumulation_steps: 8
grad_checkpoint: true
max_seq_length: 2048
learning_rate: 1.0e-5
iters: <computed: epochs * ceil(rows / batch_size)>
steps_per_report: 10
steps_per_eval: 50
save_every: 50
seed: 0
mask_prompt: true                    # SFT on chat rows: train on the assistant part only
# dpo run: beta: 0.1, dpo_cpo_loss_type: sigmoid
```

- If DPO pairs >= the minimum (default 50), run SFT first, then a DPO run that resumes the SFT adapter (`resume_adapter_file: <adapter>/adapters.safetensors`). Verify on a Mac that the resumed run loads the SFT weights (loss at step 0 matches the SFT run's final value). If it does not, ship SFT-only and log it.
- DPO keeps a second frozen reference model resident. Budget memory for it; on 16 GB machines skip DPO unless the model is 3-4B 4-bit.
- Memory knobs, in order: smaller `max_seq_length`, `batch_size: 1` + accumulation, `grad_checkpoint: true`, fewer `num_layers`, smaller rank. Quantized base models (4-bit) give QLoRA automatically.
- Parse progress from stdout (`Iter N: Train loss ...`, `Val loss ...`) into `eval_runs.detail` / the Learning screen. Do not treat exit code 0 alone as success: check that `adapters.safetensors` exists and the last reported iteration equals `iters`.
- On SIGTERM: forward it to the child, wait, mark the adapter row `rejected` with reason `interrupted`, delete partial files, exit 12.

**Adapter config fix (required).** mlx-lm-lora writes `adapter_config.json` as `{"lora_parameters": {...}, "num_layers": N}` without `fine_tune_type`, but the engine loads adapters with mlx-lm, which reads `fine_tune_type` (default `"lora"`). After training, add `"fine_tune_type": "lora"` or `"dora"` to match `train_type`. Then load the adapter with `mlx_lm.load(base, adapter_path=...)`, the engine's own load path, before evaluating. If that load fails, reject the adapter.

## Eval gate

Both suites run with the same mlx-lm load path and greedy decoding, comparing candidate vs current active adapter (or base if none).

- **Personal suite**: held-out prompts from this user's own eligible turns (never in train/valid), judged pairwise by the Tier-2 judge with order swap. Pass: candidate win rate >= 0.55 over decided pairs, and at least 20 decided pairs.
- **Regression suite**: a fixed, app-shipped set (instruction following, format, refusals, a little math and code with exact-match checks). Pass: score >= active score - 0.02 and no category drops more than 0.05.
- Both must pass. Store each run in `eval_runs` with per-item detail.

## Promote and roll back

- Promote in one SQLite transaction: candidate -> `active`, old active -> `retired`, `settings.active_adapter_id` updated. Then exit 0; the shell asks the engine to reload.
- Rollback (from the Learning screen, handled by the engine): set an older `retired` adapter back to `active` the same way. Never delete adapter files that a row still points to; prune `rejected` ones after 7 days.

## Tests

On Linux: dataset building (eligibility, split by conversation, dedupe, redaction, row schemas), config generation, exit-code handling, SIGTERM path with a fake training subprocess, promote/rollback transactions. On Mac (`@pytest.mark.mac`): a 3-iteration smoke run on a tiny model, the adapter-config fix, and an mlx-lm load of the result.
