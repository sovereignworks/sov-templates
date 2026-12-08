# SovWorks Poteto Principles (Canonical Standard P1–P11)

Adapted from Lauren Tan (`@poteto`) harness-engineering principles and extended with Mark's **AI-Operable by Design (P11)** thesis for **SovWorks Core** (`sov-control`, `sov-qa`, `sov-agent`, `sov-agile`, `sov-templates`) and **every product repository built by SovWorks**.

> **Core Thesis:** High autonomous throughput is a consequence of **trust**, and trust comes from pushing judgment up out of prompts into **deterministic code, state-machines-on-rails, static analysis, real tests, and live runtime evidence**.

## The 11 Principles & Required Enforcers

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
| **P11** | **AI-Operable by Design (Deterministic Core on Rails)** | Future apps are **operated** by interactive frontier AIs, never rewritten by them. Every app exposes three surfaces: (1) a **deterministic MCP/REST Control Plane on hard rails** enforcing valid step order (`A → B → C`) and guardrails so a fuzzy CLI cannot skip checks or bypass approvals, (2) a lean **portable `SKILL.md`** teaching any AI how to negotiate with the user and drive the API, and (3) **visual HTML5/Web views** for human intent, structure, and expected-vs-actual inspection. | `sov-control` state-machine-on-rails + MCP tool guards + `SKILL.md` + HTML5 gallery |

## Living Oracle Approval-by-Artifact Workflow (4-Stage Standard Process on Rails)

Every sprint in every SovWorks product is enforced on hard rails by `sov-control` across 4 stages:

1. **Before Sprint — Pre-Sprint Approval HTML5 + Living Oracle Contract `v1`:**
   `sov-living-oracle init` (or `sov-control.generate_pre_sprint_preview`) generates plain-English story cards, sandboxed SVG user-flow/data diagrams, interactive HTML5 UI mockups, and version `v1` of the **Living Oracle Contract** (`ORC-01`, `ORC-02`, ...). The app refuses `approve_and_start_sprint` until the Pre-Sprint HTML5 Explainer exists, `lint_story` passes with 0 failures, and the human explicitly approves.
2. **During Build — Live Evaluation & Pending Oracle Proposals:**
   As each story deploys live, `sov-qa` evaluates the active pre-amendment Living Oracles against the live app (`--oracle-contract` + `--uat-auth-file`).
   - If the **app code** is wrong → file a Lunduke feedback story, fix the code, re-verify.
   - If an **Oracle assumption itself** was wrong or an edge case was discovered → `add` appends new additive checks cleanly; any `amend` or `deprecate` on an approved oracle **never mutates the live oracle** and is recorded as `status: "pending_human_review"` (`NEEDS SIGN-OFF`) until resolved via `sov-control.resolve_oracle_amendment`.
3. **After Sprint — Post-Sprint HTML5 After-Action Report:**
   `sov-control.build_after_action` runs live 0-token HTTP/cookie evaluation + renders Expected vs. Actual screenshots, gate scorecards, and the **Living Oracle Amendments Diff Table** (`Before v1 → After vN`) highlighting any `NEEDS SIGN-OFF` items.
4. **Post-Sprint Negotiation & Spec/Backlog Re-Evaluation:**
   The interactive AI negotiates real-world feedback and Oracle sign-offs with the human, resolves every pending amendment via `resolve_oracle_amendment`, and calls `submit_sprint_review` (blocked by rails if any `NEEDS SIGN-OFF` item remains or After-Action wasn't built). SovWorks runs Stage 8 `sprint-review` to update specs/backlog, propose Sprint `N+1`, and loop cleanly back to Stage 1.
