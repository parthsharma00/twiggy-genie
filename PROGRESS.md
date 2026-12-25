# Progress

**Now:** Step 1 (scaffolding) written; spec decisions A to F approved. No application code yet.
**Next:** M0. Exit command: `python -m pytest -q tests/spike`

## Machine
- RTX 5060 laptop GPU, 8 GB VRAM; 32 GB RAM. Ollama has `qwen3:8b` (5.2 GB), which fits. Use it for M4 and bulk evals.
- Python 3.13.17, uv, git, gh (logged in), node and docker are installed.
- Missing: `jq` (nothing here needs it) and `gitleaks` (needed for the freeze).

## Log
### Step 1: scaffolding (2026-12-25)
- Checked every number in the brief against the dataset. Corrections are in docs/SPEC.md Part 2.
- Hooks are small Python scripts instead of shell with `jq`, because Python is already required and `jq` is not installed.
- The Stop hook blocks once per turn, then lets Claude stop and report, so a failing test cannot cause an endless loop.
