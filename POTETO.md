# SovWorks Poteto Principles (Canonical Standard P1–P10)

Adapted from Lauren Tan (`@poteto`) harness-engineering principles for **SovWorks Core** (`sov-qa`, `sov-agent`, `sov-agile`, `sov-templates`) and **every product repository built by SovWorks**.

> **Core Thesis:** High autonomous throughput is a consequence of **trust**, and trust comes from pushing judgment up out of prompts into **deterministic code, static analysis, real tests, and live runtime evidence**.

## The 10 Principles & Required Enforcers

| ID | Principle | Non-Negotiable Standard | Highest Deterministic Enforcer |
|---|---|---|---|
| **P1** | **Determinism First (Trust Pyramid)** | Order every quality invariant from most reliable to least: `Architecture/Types → Static Lint/Boundaries → Automated Tests → Live Runtime Verification → Formal Statechart → Prose/Review (last)`. Any prose rule without a code enforcer is tracked as debt. | `AGENTS.md` Rule-to-Enforcer table enforced by CI |
| **P2** | **Shape the Codebase & Garden** | Make the nearest example the right example. Parse external inputs at boundaries into typed models, make illegal states unrepresentable, enforce module boundaries, delete dead code & legacy APIs in one wave (no compatibility shims). | Strict typing + `tach check` (`tach.toml` protected) + `vulture` |
| **P3** | **Every Correction Becomes a Check** | Every confirmed live bug or repeated review finding (2+ occurrences) lands as a deterministic check — type, custom lint with actionable fix text, regression test, or Hypothesis property — never just another sentence in a prompt. | Regression/property test + lint rule in the same PR |
| **P4** | **Prose Is a Liability; Eval What Remains** | Treat `AGENTS.md`, `skills/*.md`, and comments as hypotheses that cost tokens and rot. Keep skills lean, remove unreferenced skills, and ablate surviving prose with blinded evals (`sov-eval --ablate`). | `sov-eval --ablate` + skill reference audit |
| **P5** | **Static Analysis as Zero-Token Universal Gate** | Strict typing (`pyright`/`tsc`), linting (`ruff`), import boundaries (`tach`), and dead-code detection (`vulture`) run identically locally and in CI on every PR in seconds. | CI required check on `sovworks-private` runners |
| **P6** | **Testing Portfolio & Tests That Are Tested** | Prefer real-boundary integration/E2E tests (real PG17, real HTTP, real Playwright) over mocks; back invariants with `Hypothesis` property tests, AST test-integrity checks (`test_gate`), red-then-green (`red_green`), and targeted `mutmut` mutation testing. | Real DB/HTTP/Playwright + `test_gate` + `red_green` + `Hypothesis` + `mutmut` |
| **P7** | **Runtime Verification & Review by Artifact** | Never trust a diff alone. Boot the real app, exercise authenticated user flows (HTTP + Playwright Chromium), freeze flake-checked 0-token replay plans, and present visual **HTML5 Evidence Bundles** (screenshots, transcripts, gate scorecards) comparing **Expected vs. Actual**. | Pre-Sprint HTML5 Explainer + Live Authenticated Oracle + Post-Sprint HTML5 Evidence Bundle |
| **P8** | **Formal Methods & Statecharts (Tempered)** | Model core lifecycles explicitly in `specs/statechart.md` (and TLA+ for critical concurrent/pipeline state machines) and pair them with conformance tests so code never silently drifts from the model. | `specs/statechart.md` + state-machine conformance tests |
| **P9** | **Fix the Inner Loop Before Automating the Outer Loop** | Keep inner-loop checks fast, hermetic, and identical locally and on local `sov-ci` runners (0 hosted minutes), with short-lived branches, Merge Queue, deploy provenance receipts, and DORA metrics (`sov-metrics`) as signals (not targets). | `sov-ci` + `provenance.json` + `sov-metrics` |
| **P10** | **Spend Tokens on Verification, Not Abstract Review** | Reserve human review for intent, taste, and trust boundaries (approved via **Pre-Sprint HTML5 Explainers**). Require every blocking automated review finding to cite AC + a concrete failing run/repro; shift token budget from abstract diff debates to live runtime Oracle probing. | AC-grounded evidence-only review + Pre/Post HTML5 Approval & Evidence Bundles |

## Living Oracle Approval-by-Artifact Workflow (Standard Sprint Process)

Every sprint in every SovWorks product follows this repeatable 3-stage **Living Oracle** lifecycle:

1. **Before Sprint — Pre-Sprint Approval HTML5 + Living Oracle Contract `v1`:**
   `sov-living-oracle init --seed <sprint_seed.json> --contract-out /var/lib/sovworks/qa/oracles/<prog>-<sprint>.json --html-out /var/lib/sovworks/qa/bundles/<prog>-<sprint>-pre.html`
   Generates sandboxed HTML5 UI mockups of every screen to be built, the story/API/statechart scope, and version `v1` of the **Living Oracle Contract** (`ORC-01`, `ORC-02`, ...). The human approves intent and visual taste before starting the sprint.
2. **During Build — Live Evaluation & Auditable Oracle Amendments:**
   As each story deploys live, `sov-qa` evaluates the active Living Oracles against the live app (`--oracle-contract` + `--uat-auth-file`).
   - If the **app code** is wrong → file a Lunduke feedback story, fix the code, re-verify.
   - If an **Oracle assumption itself** was wrong or an edge case was discovered → record a structured **Living Oracle Amendment** (`add` | `amend` | `deprecate`) with `before`, `after`, `reason`, and `evidence` (incrementing `v1 → vN`).
   - **Anti-Gaming Rule:** Agents can never silently delete or weaken a pre-sprint Oracle. Any `relaxed` or `deprecated` amendment is mechanically flagged `needs_human_review: true` (`NEEDS SIGN-OFF`).
3. **After Sprint — Post-Sprint HTML5 After-Action Report:**
   `sov-living-oracle after-action --contract <contract.json> --evidence-json <evidence.json> --evidence-root <dir> --html-out /var/lib/sovworks/qa/bundles/<prog>-<sprint>-after-action.html`
   Renders Expected vs. Actual live Playwright screenshots, deterministic gate & Living Oracle evaluation results, Lunduke defects caught/fixed, and the full **Living Oracle Amendments Diff Table** (`Before v1 → After vN`) highlighting any check requiring human sign-off.
