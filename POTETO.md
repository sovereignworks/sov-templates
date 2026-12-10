# SovWorks Poteto Principles (Canonical Standard P1–P11)

Adapted from Lauren Tan (`@poteto`) harness-engineering principles and extended with the SovereignWorks **AI-Operable by Design (P11)** architecture for **SovWorks Core** (`sov-control`, `sov-qa`, `sov-agent`, `sov-agile`, `sov-templates`) and **every product repository built by SovWorks**.

> **Core Thesis:** High autonomous throughput is a consequence of **trust**, and trust comes from pushing judgment up out of prompts into **deterministic code, role-separated state-machines-on-rails, static analysis, real tests, and live runtime evidence**.

## The 11 Principles & Required Enforcers

| ID | Principle | Non-Negotiable Standard | Highest Deterministic Enforcer |
|---|---|---|---|
| **P1** | **Determinism First (Trust Pyramid)** | Order every quality invariant from most reliable to least: `Architecture/Types → Static Lint/Boundaries → Automated Tests → Live Runtime Verification → Formal Statechart → Prose/Review (last)`. Any prose rule without a code enforcer is tracked as debt. | `AGENTS.md` Rule-to-Enforcer table enforced by CI |
| **P2** | **Shape the Codebase & Garden** | Make the nearest example the right example. Parse external inputs at boundaries into typed models, make illegal states unrepresentable, enforce module boundaries, enforce AST statement/complexity/clone shape (`sov_budget.toml`, `complexipy <= 15`), and delete dead code & legacy APIs in one wave (no compatibility shims). | Strict typing + `tach check` (`tach.toml` & `sov_budget.toml` protected) + `vulture` + `sov_qa.quality_gate` |
| **P3** | **Every Correction Becomes a Check** | Every confirmed live bug or repeated review finding (2+ occurrences) lands as a deterministic check — type, custom lint with actionable fix text, regression test, or Hypothesis property — never just another sentence in a prompt. | Regression/property test + lint rule in the same PR |
| **P4** | **Prose Is a Liability; Eval What Remains** | Treat `AGENTS.md`, `skills/*.md`, and comments as hypotheses that cost tokens and rot. Keep skills lean, remove unreferenced skills, and ablate surviving prose with blinded evals (`sov-eval --ablate`). | `sov-eval --ablate` + skill reference audit |
| **P5** | **Static Analysis as Zero-Token Universal Gate** | Strict typing (`pyright`/`tsc`), canonical formatting & linting (`ruff format --check`, `ruff check` with `C901 <= 15`), cognitive complexity (`complexipy <= 15`), import boundaries (`tach`), AST shape/clone/capability budget (`sov_qa.quality_gate`), and dead-code detection (`vulture`) run identically locally and in CI on every PR in seconds. | CI required check on `sovworks-private` runners |
| **P6** | **Testing Portfolio & Tests That Are Tested** | Prefer real-boundary integration/E2E tests (real PG17, real HTTP, real Playwright) over mocks; back invariants with `Hypothesis` property tests, AST test-integrity checks (`test_gate`), red-then-green (`red_green`), and targeted `mutmut` mutation testing. | Real DB/HTTP/Playwright + `test_gate` + `red_green` + `Hypothesis` + `mutmut` |
| **P7** | **Runtime Verification & Review by Artifact** | Never trust a diff alone. Boot the real app, exercise authenticated user flows (HTTP + Playwright Chromium), freeze flake-checked 0-token replay plans, and present visual **HTML5 Evidence Bundles** (screenshots, transcripts, gate scorecards) comparing **Expected vs. Actual**. | Pre-Sprint HTML5 Explainer + Live Authenticated Oracle + Post-Sprint HTML5 Evidence Bundle |
| **P8** | **Formal Methods & Statecharts (Tempered)** | Model core lifecycles explicitly in `specs/statechart.md` (and TLA+ for critical concurrent/pipeline state machines) and pair them with conformance tests so code never silently drifts from the model. | `specs/statechart.md` + state-machine conformance tests |
| **P9** | **Fix the Inner Loop Before Automating the Outer Loop** | Keep inner-loop checks fast, hermetic, and identical locally and on local `sov-ci` runners (0 hosted minutes), with short-lived branches, Merge Queue, deploy provenance receipts, and DORA metrics (`sov-metrics`) as signals (not targets). | `sov-ci` + `provenance.json` + `sov-metrics` |
| **P10** | **Spend Tokens on Verification, Not Abstract Review** | Reserve human review for intent, taste, and trust boundaries (approved via **Pre-Sprint HTML5 Explainers**). Require every blocking automated review finding to cite AC + a concrete failing run/repro; shift token budget from abstract diff debates to live runtime Oracle probing. | AC-grounded evidence-only review + Pre/Post HTML5 Approval & Evidence Bundles |
| **P11** | **AI-Operable by Design (Deterministic Core on Rails)** | Future apps are **operated** by interactive frontier AIs, never rewritten by them. Every app exposes a **deterministic MCP/REST Control Plane on hard rails** enforcing valid step order and **role-separated human trust gates** (the AI `cockpit` token can propose approvals, while only a separate `human` token — via out-of-band browser confirmation or `sov-control-approve` — can confirm sprint starts and Living Oracle resolutions), paired with a lean portable `SKILL.md` and visual HTML5/Web views. | `sov-control` state-machine-on-rails + role-separated `cockpit`/`human` MCP token guards |

## Living Product Vision Deck (Big-Picture Sign-Off Artifact)

Every SovereignWorks product maintains a repeatable **Living Product Vision Slide Deck (`v1 → vN`)** alongside its sprint artifacts (all served read-only in the `sov-control` HTML5 Gallery):

- `sov-product-deck init --seed <deck_seed.json> --deck-out /var/lib/sovworks/qa/decks/<prog>.json --html-out /var/lib/sovworks/qa/bundles/<prog>-vision-deck.html`
- Generated right after Big Chungus so the human can sign off on the **entire final product vision** (MVP roadmap, architecture diagram, and sandboxed UI mockups of every major screen of the finished app) before Sprint 1.
- After every sprint negotiation or pipeline Stage 8 backlog re-evaluation, `sov-product-deck revise` increments `vN → vN+1`, tags slides with real diffs as `UPDATED IN vN`, and appends a diff entry to the **Living Evolution Log** slide so big-picture changes are always transparent.

## Living Oracle Approval-by-Artifact Workflow (4-Phase Standard Process on Rails)

Every sprint in every SovWorks product is enforced on hard rails by `sov-control` across 4 phases:

1. **Phase 1 — Pre-Sprint Approval HTML5 + Living Oracle Contract `v1`:**
   `sov-living-oracle init --seed <sprint_seed.json> --contract-out /var/lib/sovworks/qa/oracles/<prog>-<sprint>.json --html-out /var/lib/sovworks/qa/bundles/<prog>-<sprint>-pre.html` (or `sov-control.generate_pre_sprint_preview`).
   Generates plain-English story cards, sandboxed SVG user-flow/data diagrams, interactive HTML5 UI mockups, and version `v1` of the **Living Oracle Contract** (`ORC-01`, `ORC-02`, ...). `sov-control` refuses to start the sprint until the Pre-Sprint HTML5 Explainer exists, `lint_story` passes with 0 failures, and a **`human`-scoped confirmation** approves the pending sprint-start request.
2. **Phase 2 — During Build — Live Evaluation & Pending Oracle Proposals:**
   As each story deploys live, `sov-qa` evaluates the active pre-amendment Living Oracles against the live app (`--oracle-contract` + `--uat-auth-file`).
   - If the **app code** is wrong → file a Lunduke feedback story, fix the code, re-verify.
   - If an **Oracle assumption itself** was wrong or an edge case was discovered → record a structured **Living Oracle Amendment** (`add` | `amend` | `deprecate`) with `before`, `after`, `reason`, and `evidence`.
   - **Anti-Gaming Rule:** Agents can never silently delete or weaken a pre-sprint Oracle. `add` appends strictly additive checks (`needs_human_review: false`, `status: "applied"`). Any `amend` or `deprecate` on an existing oracle **never mutates the live oracle** — it is recorded with `needs_human_review: true` and `status: "pending_human_review"` (`NEEDS SIGN-OFF`), where `needs_human_review: true` (without `reviewed_at`) is the authoritative gate blocking auto-`verified` across runs until a **`human`-scoped resolution** either approves (applying `after` and bumping version) or rejects (leaving the original oracle active and unchanged).
3. **Phase 3 — Post-Sprint HTML5 After-Action Report:**
   `sov-living-oracle evaluate` + `sov-living-oracle after-action --contract <contract.json> --evidence-json <evidence.json> --evidence-root <dir> --html-out /var/lib/sovworks/qa/bundles/<prog>-<sprint>-after-action.html` (or `sov-control.build_after_action`).
   Renders Expected vs. Actual live Playwright screenshots, deterministic gate & Living Oracle evaluation results, Lunduke defects caught/fixed, and the full **Living Oracle Amendments Diff Table** (`Before v1 → After vN`) highlighting any check requiring human sign-off.
4. **Phase 4 — Post-Sprint Negotiation & Pipeline Stage 8 Backlog/Spec Re-Evaluation:**
   The interactive AI negotiates real-world feedback and Oracle sign-offs with the human. Every `NEEDS SIGN-OFF` amendment must be resolved by a **`human`-scoped confirmation** (via out-of-band confirmation link or `sov-control-approve`), after which `submit_sprint_review` runs pipeline Stage 8 (`sov_qa.plan sprint-review`) to update specs/backlog, propose Sprint `N+1`, and loop cleanly back to Phase 1.
