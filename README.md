# sov-templates

Product bootstrapper, enrollment helper, skill eval/ablation harness, and lightweight delivery metrics CLI for **SovWorks Gen 5.1**.

## Tools
- `sov_init_product.py` (`/usr/local/bin/sov-init-product`): scaffolds deterministic `python-service` and `ts-web-game` repos with strict types (`pyright`/`tsc`), import boundaries (`tach`/`eslint`), dead-code checks (`vulture`/`knip`), property tests (`Hypothesis`/`fast-check`), targeted mutation script (`scripts/mutate.sh`), low-token runtime driver CLI (`scripts/driver.{py,mjs}`), `AGENTS.md` Rule-to-Enforcer table, `specs/feature_map.md`, `specs/statechart.md`, and `ci.yml` wired to `runs-on: ${{ vars.SOV_RUNNER_LABEL || 'ubuntu-latest' }}`.
- `sov_enroll_product.sh` (`/usr/local/sbin/sov-enroll-product`): enrolls an external product repo into `/etc/sovworks/enrolled-repos.json` and mirror sync (hard-blocks internal SovWorks repos).
- `sov_eval.py` (`/usr/local/bin/sov-eval`): empirical skill eval & `--ablate` (full skill vs. minimal prompt) harness for `sov-qa/skills/*.md`.
- `sov_metrics.py` (`/usr/local/bin/sov-metrics`): lightweight DORA + broker metrics CLI querying PG17 `sov_agile`, `sov-agent` `ledger.sqlite`, and deploy `provenance.json` receipts.
- `sov_sprint_bundle.py` (`/usr/local/bin/sov-sprint-bundle`): generates self-contained HTML5 **Pre-Sprint Approval Explainers** (sandboxed UI wireframes + Oracle contracts) and **Post-Sprint After-Action Evidence Bundles** (embedded Playwright screenshots + deterministic gate scorecards + Living Oracle amendments diff).
- `sov_living_oracle.py` (`/usr/local/bin/sov-living-oracle`): standard Living Oracle Contract lifecycle CLI (`init` → `evaluate` / `amend` with anti-gaming `needs_human_review` flags → `after-action` HTML5 report).
- `POTETO.md`: canonical codified **Poteto Principles (P1–P10)** + Living Oracle workflow for SovWorks Core and every product built by SovWorks.
