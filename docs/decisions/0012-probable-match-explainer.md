# 0012 — LLM explainer for probable matches

**Status:** design decision. Code: `app/recon/explain.py`. LLM calls go through `app/core/llm.py`.

1. **Only `probable_match` pairs** are sent, one call per pair, in book-id order. No other status is ever explained or sent.
2. **A suggestion, never a decision.** The answer is `{likely_same, reason, reason_hi}`, stored apart from the engine's results. It doesn't change a status, partner or amount; only a user's review does. Test: evaluation numbers are identical with the LLM off and with a fake LLM that says "same" to everything.
3. **LLM off or failing → `needs_review`.** This covers: switched off, a provider error, or invalid JSON after one retry. The pair then gets a fixed reason in English and Hindi. The engine works the same with the LLM switched off.
4. **What leaves the server:**
   - Sent: both invoice numbers as written, their parsed parts, the document type, days apart, "same supplier: true", "amounts within tolerance: true", and the engine's reason.
   - Not sent: GSTINs, PAN, supplier or client names, rupee amounts or dates. A test checks this.
   - The invoice numbers are the question itself, so they can't be masked. **The Phase 11 privacy notice must say invoice numbers may be sent to the LLM provider.**
5. **Strict output:** JSON schema with `extra="forbid"` and reasons of at most 300 characters. Every call is logged with what was sent and received, plus model, tokens and latency (`ask_json`).
6. **Storage is deferred to Phase 4.2.** Engine results aren't written to the database yet: the reconciliation background job that writes them arrives in 4.2. That job adds the suggestion columns to `match_results` (state, likely_same, reason, reason_hi) in its own migration, following "create tables in the phase that uses them".

**Open:** no LLM provider is wired up yet (`get_llm()` returns None). Choosing the provider and region is a Phase 5 / Phase 11 decision.
