# Evaluation (Phase 8)

Planned scoring scripts that evaluate InvoiceGuard against the synthetic answer key generated in `data_generator/output/answer_key/`:
- Tune on `tune.jsonl` (150 invoices)
- Final untouched score on `test.jsonl` (50 held-out invoices from unseen vendors)

Planned metrics:
- Field extraction accuracy
- Recall (planted errors caught)
- Precision (flags that were real)
- Processing time (seconds per invoice)

No evaluation numbers are recorded until the full pipeline is implemented and measured.
