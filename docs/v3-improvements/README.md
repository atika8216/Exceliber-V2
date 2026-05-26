# Exceliber v3 Improvements

Three-phase improvement plan inspired by LlamaIndex Spreadsheet Agent, Microsoft
SpreadsheetLLM, and BRTR research. Each phase builds on the previous. All new
features are behind UI toggles so existing behavior is unchanged when toggled off.

## Phases

| Phase | Name | Toggle | Depends On |
|-------|------|--------|------------|
| A | [Smarter Structure Parsing](phase-a-smarter-detection/SPEC.md) | Enhanced Detection v2 | — |
| B | [Spreadsheet Q&A Agent](phase-b-qa-agent/SPEC.md) | Spreadsheet Q&A | Phase A encoding |
| C | [Enterprise Scale-up](phase-c-enterprise/SPEC.md) | Enterprise Mode | Phase A detection |

## Architecture

```
                         ┌──────────────────────┐
                         │    UI Toggle Layer    │
                         │ Settings > AI Models  │
                         └──────┬───────────────┘
                                │
          ┌─────────────────────┼─────────────────────┐
          ▼                     ▼                     ▼
  ┌───────────────┐   ┌─────────────────┐   ┌────────────────┐
  │   Phase A     │   │    Phase B      │   │   Phase C      │
  │  Detection v2 │──▶│  Q&A Agent      │   │  Enterprise    │
  │               │   │                 │   │                │
  │ • Anchor Enc. │   │ • ReAct Loop    │   │ • Batch Proc.  │
  │ • Inv. Index  │   │ • Tools (6)     │   │ • Pattern Lib  │
  │ • 40+ Feats   │   │ • Provenance    │   │ • Benchmarks   │
  │ • Chunk Retr. │   │ • Chat Panel    │   │ • Corrections  │
  │ • Vision Aux. │   │                 │   │                │
  └───────────────┘   └─────────────────┘   └────────────────┘
```

## Toggle Implementation Pattern

All toggles use the existing `app_settings` table in Lakebase:

- **Backend**: `server/config.py` → `get_setting("feature_name", default=False)`
- **Frontend**: Settings page reads `/api/settings`, renders toggle switches
- **Fallback**: Toggle OFF = exact current code path, zero changes
- **Gate point**: Route/service entry, never in hot inner loops

## Research Sources

- SpreadsheetLLM (Microsoft, arXiv:2407.09025) — SheetCompressor encoding
- BRTR (PwC, arXiv:2603.06503) — Iterative agentic retrieval
- FRTR (PwC, arXiv:2601.08741) — Hybrid row/column/block retrieval
- TraceBack (arXiv:2602.13059) — Cell-level attribution
- ViTaB-A (arXiv:2602.15769) — Visual table attribution benchmark
- ROT (Row-of-Thought) — Training-free QA accuracy improvement
- TableSense (arXiv:2106.13500) — CNN cell feature channels
- VLMs for Spreadsheets (Microsoft, arXiv:2405.16234) — Vision detection
- SpreadsheetBench (NeurIPS 2024) — Agent benchmark suite
