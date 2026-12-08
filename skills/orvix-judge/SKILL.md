---
name: orvix-judge
description: Project conventions for the orvix local judges (engine/judge) - Tier-1 Laya scoring of every turn (classic ModernBERT checkpoint, head+tail clipping, calibrated thresholds, routing unsure turns onward), Tier-2 small LLM judge in the idle batch (pairwise and yes/no checklist rubrics, position-swap consistency, strict JSON), ground-truth checks, opt-in frontier-API escalation with PII redaction, and the rule for when a judgment may become training data. Use when editing engine/judge, rubric prompts, or anything that turns signals into verdicts.
---

# orvix judges

Judges turn usage into verdicts so nobody has to label anything. They are the most likely place for the system to fool itself, so the rules here are strict.

```
assistant turn saved
  -> Laya (Tier 1, engine GPU worker, ~50 ms, every turn)
       sure  -> judgments(judge='laya')
       unsure, code, factual, long, or conflicts with a user signal -> queued for Tier 2
  -> trainer idle batch: ground truth first, then LLM judge (Tier 2), then optional API escalation
  -> eligibility rule decides what becomes a dataset item
```

## Tier 1: Laya

**Load the checkpoint by name.** Since laya 0.5, `laya.Agent()` with no argument loads a different engine (a 0.8B LLM reader, "vega"). Our design uses the classic ModernBERT encoder, so always name it, and pin the `laya` version in `pyproject.toml`:

```python
import laya
agent = laya.load("convaiinnovations/laya")                              # English, ModernBERT
# multilingual: laya.load("convaiinnovations/laya", subfolder="multilingual")
```

- Runs on the engine's GPU worker thread (PyTorch MPS on Mac, CPU on Linux). Load once, warm up once, keep resident; it is small.
- Questions, one forward pass per turn (`agent.predict(state, QUESTIONS, min_confidence=...)`), all `noul` (calibrated P(yes)) unless noted:
  - `addresses_request`: Does the reply fully address what the user asked?
  - `follows_instructions`: Does the reply follow every explicit instruction (format, length, language, constraints)?
  - `unwarranted_refusal`: Does the reply refuse or deflect a reasonable request?
  - `turn_kind` (`choice`): code, factual, tool use, writing, chit-chat. Code and factual always go to Tier 2.
  - Scored on the *next* user message: `user_correcting`: Is the user saying the previous answer was wrong or not what they meant? Yes with high confidence records a `correction` signal.
- Keep question text in `judge/questions.py` with a `QUESTIONS_VERSION`; store it in `judgments.judge_version` with the checkpoint id.

**Clipping.** The English checkpoint reads 512 tokens (multilingual 1,024 by default). Count with Laya's tokenizer, not the worker's. Budget: user message tail up to 128 tokens; assistant reply head 192 + tail 160 tokens joined by `\n[...]\n`. If the reply was clipped, mark the turn `long` and send it to Tier 2 as well. (Laya also has `predict_long`, which scans windows. It is not used in v1; keep the plan's head + tail.)

**Thresholds.** Shipped checkpoints are over-confident, and zero-shot accuracy is weak (0.362 on typed decisions vs 0.766 fine-tuned, author's numbers). So:
- Use per-question thresholds fitted on a held-out labelled seed set (`evals/judge_seed.jsonl`), stored in settings with the version. Never invent a single global cutoff.
- An answer is "sure" only if its `answer_confidence` clears the fitted threshold (`low_confidence` not set) and the question set agrees (for example, high `addresses_request` and low `unwarranted_refusal`).
- Laya is triage. Its verdict alone never makes a training item.

## Tier 2: small LLM judge (trainer only)

- Runs only in the trainer's idle batch, never while chat is live. Model: 7-8B instruct, 4-bit, on 32 GB+. On 16 GB the worker model judges with the same strict rubric. 3B models are too noisy; do not use them.
- Use formats small judges are good at, never open 1-10 scores:
  - **Pairwise**: original vs regenerated reply, or reply vs the user's edit. Present A/B, then run again with the order swapped. Accept only if both orders agree; otherwise the verdict is `unsure`.
  - **Yes/no checklist**: 3-6 concrete rubric items per turn kind (in `judge/rubrics.py`, versioned). Verdict = all required items yes.
  - **Reference-based**: when a user edit or correction exists, ask whether the reply already meets the reference; the reference wins ties.
- Output is strict JSON validated by a Pydantic model. Greedy decoding (temp 0). One retry on parse failure, then `unsure`. Never parse free text with regexes.
- Small judges are weak on facts, reasoning and code. For those turns the LLM verdict alone is not enough (see eligibility).
- Known biases to control: position (swap), length (rubric items about content, not length; compare similar-length pairs where possible), self-preference (the worker judging itself on 16 GB; require user-signal agreement).

## Ground truth (preferred over any judge)

- Tool turns: MCP result `is_error` / success, and whether the user's next step reused the result.
- Code: only if the user enabled "verify code" in settings. Run Python snippets in a subprocess with a 10 s timeout, a temp working directory, no network and a restricted sandbox profile. Never run shell commands from model output. Otherwise code turns rely on user signals or API escalation.

## Frontier API escalation (opt-in)

- Only if the user added a key and enabled "use my API key for hard cases". The trainer gets the key through its environment; the engine never sees it.
- Send only redacted text (`orvix_core.redact`, versioned: emails, phone numbers, card and account numbers, API keys and tokens, file paths under the home folder, names from the user's settings). Same rubric and JSON schema as Tier 2. Cap calls per batch and show the count in the Learning screen.

## Eligibility for training (the one rule)

A turn becomes a dataset item only if **its final verdict is not `unsure`** and **at least two independent sources agree**, where sources are: a user signal (copy, edit, regenerate, correction, thumbs), ground truth, the LLM judge (consistent across swaps), API escalation, Laya. Laya + nothing else is never enough; Laya + LLM judge with no user signal is allowed only for `follows_instructions`-type rubric items, not for factual or code turns. Edits and corrections from the user are the strongest signal: the edited text is the `chosen`, the original the `rejected`.

## Measuring the judges

Keep `evals/judge_seed.jsonl`: a few hundred turns labelled by the developers (never real user data). Any change to questions, rubrics, thresholds, checkpoints or judge model must report per-tier precision on that set in the PR. Target: precision >= 0.9 on items that pass eligibility.
