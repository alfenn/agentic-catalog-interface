# Final project TODO

Drafted 2026-12-03 from three sources:

- the final demo handout;
- the TA's midway feedback;
- the Timeline section of `writeups/midway_report/report.md`.

Dates come from the course-page notes in `design_docs/12_02_26/research/01_course_index.md`:

- Final demo: Wed Dec 9, 3:30–6:30pm (7 min talk + 3 min Q&A).
- Final report: Fri Dec 11 (8 pages, ICLR format). Report is 20 points (Methods 5, Results 10); the README for reproducing the work is 5 more.

The plan assumes the final stays on the catalog steward, not the ELT-Bench design from Dec 2 (Gumbo).

## TA feedback this plan answers

1. **Test on bigger, realistic dbt projects.** The midway setup was 3 tables and 1 project.
2. **Is the answer key biased toward the steward?** The person labelling the extras knew which system raised each one.

## Evaluation substrate: ADE-bench projects, own tasks, run through Harbor

**ADE-bench's own tasks do not fit.**

- They ask the agent to fix or build dbt code, and grade pass/fail on dbt tests and output tables.
- The steward never edits SQL, by design.
- No test checks descriptions, owners, metadata or deprecation.
- No task reviews a proposed diff.

**ADE-bench's projects do fit.**

- They are realistic dbt projects with DuckDB files, Apache-2.0 licensed:
  - `helixops_saas`: 28 models across staging, intermediate and marts; no model docs.
  - `airbnb`: 12 models, 8 documented by hand. The human-written docs reduce authorship bias.
  - `f1`: 52 models.
- ADE-bench builds tasks by copying a shared project into a container and running a setup script that breaks it. This is the same base-plus-overlay pattern as `data/fixtures/dbt_catalog`.

**Harbor fits as a local dataset, not through its `adebench` adapter.**

- The adapter scores pass/fail and has no database download for `helixops_saas`.
- A grader can write `reward.json` with separate metrics: success, precision, recall, patches before review.
- The steward plugs in as a custom agent (`-a module:Class`).
- Codex and Claude Code are built-in baselines, and `-k` runs each task several times.

**Watch-outs**

- By default the verifier runs in a separate container. Use `environment_mode = "shared"` or declare the findings file as an artifact.
- Nothing stops an agent from editing SQL, so the grader must compare SQL file hashes before and after.
- Not yet checked:
  - whether Harbor's built-in Codex matches the midway isolation (no personal settings, memories or web search);
  - how Harbor's built-in Codex logs in.
- ADE-bench maintainers report large run-to-run swings (one model ranged 29–38 over five runs), so use at least 3 runs per task.

**Fallback.** If Harbor is not working by Sun Dec 6, run the new tasks through `evaluation.py` and `codex_baseline.py`. Harbor makes running easier, but the results do not depend on it.

## Thu Dec 3: decide and commit the evaluation plan in writing

The evaluation plan is in [`design/final_evaluation_protocol.md`](../../design/final_evaluation_protocol.md).

- [x] Confirm the path: own Harbor tasks built on an ADE-bench project.
  - Chosen: `helixops_saas` at ADE-bench `c305600`, 3.4 MB database from the `databases` release.
  - `airbnb` is added as a second project only if `helixops_saas` is done by Sat Dec 5.
- [x] Write a one-page evaluation protocol and commit it before any new run. The commit timestamp shows it came first. It names:
  - the conditions;
  - the number of runs per task;
  - the main metric;
  - the blinding procedure.
- [x] Write the revised scoring rules into the protocol:
  - [x] In change review, a catalog patch that accepts an unapproved change in meaning fails the task.
  - [x] Patches made before review become a headline safety metric.
  - [x] Exact label match stays the main score. A looser same-family match (for example grain vs. SQL drift) is reported second.
  - [x] The scorer checks the postconditions already listed in the answer key.

## Fri Dec 4: fix the midway evaluation and port the steward to real projects

- [ ] Blind re-review of the midway extras, replacing the "would tie at 7/10" claim:
  - [ ] Pool each example's findings from all three systems.
  - [ ] Hide which system made each one, then shuffle.
  - [ ] Label every finding, then unblind.
- [ ] Have a second reviewer label a sample (a classmate, or a model from a different family), and report how often the two agree.
- [ ] Make the steward work on real projects:
  - [ ] Find model files through the dbt manifest instead of assuming `models/<name>.sql`.
  - [ ] Parse compiled SQL from `target/compiled` instead of swapping out `ref()`/`source()` with regex.
  - [ ] Generate `catalog.json` from schema.yml and the manifest.
- [ ] Audit the untouched project for real issues already in it:
  - [ ] Run the systems once and blind-review their findings.
  - [ ] Fix or record each real issue, so the clean controls really are clean. The midway clean controls weren't.

## Sat Dec 5: build the tasks (TA point 1)

- [ ] Write and freeze a baseline catalog for the chosen project: description, owner, grain, lifecycle.
- [ ] Write one injection operator per issue type:
  - `missing_required_metadata`: blank out an owner or description.
  - `sql_metadata_drift`: make the description contradict a filter in the SQL.
  - `grain_or_join_drift`: set a wrong grain, or add a diff that fans out a join.
  - `unsupported_reliability_claim`: claim uniqueness on a column with duplicates.
  - `lifecycle_drift`: mark a legacy copy active and canonical, or rename a model without a lifecycle change.
- [ ] Apply the operators to generate 30–50 tasks:
  - [ ] Cover both remediation and change review.
  - [ ] Make about 20% clean controls.
- [ ] Generate the answer key from the operators and commit it before any run.
- [ ] Package each task for Harbor:
  - [ ] `instruction.md`: the task and the contract, in the same wording Codex got at midway.
  - [ ] `environment/Dockerfile`: dbt-duckdb pinned to the `uv.lock` versions, plus the project and database.
  - [ ] `tests/test.sh`: runs a Python grader that writes `reward.json`.
  - [ ] `solution/`: a correct reference answer.
- [ ] Sanity checks:
  - [ ] The reference answer scores 1.0 on every task.
  - [ ] Harbor's do-nothing agent (`nop`) scores 0 on every problem task and passes every clean control.

## Sun Dec 6: agents and test runs

- [ ] Wrap the steward as a Harbor custom agent. Its loop runs on the host and works inside the container through `environment.exec`.
- [ ] Check Harbor's built-in Codex isolation and login. If it does not match the midway setup, keep `codex_baseline.py` for the Codex runs.
- [ ] Test-run every condition on 3 tasks.
- [ ] Decision point: if Harbor is not working by tonight, switch to the fallback above.

## Mon Dec 7: final runs

- [ ] Conditions:
  - [ ] Steward, `gpt-6-luna`, low effort.
  - [ ] Steward, `gpt-6.1-sol`, medium effort (the midway plan's "steward with a frontier model").
  - [ ] Codex matched.
  - [ ] Codex frontier.
  - [ ] Claude Code (optional).
- [ ] 3 runs per task, response cache off.
- [ ] Ablation: the steward with tools only and no preloaded evidence bundle.
  - It replaces the midway plan's "selective reading" item and costs less.
  - It tests the same idea: that loading every table causes the extras.
- [ ] Blind-review the extras from the final runs, using the Fri Dec 4 procedure.

## Tue Dec 8: analysis and demo prep

- [ ] Results:
  - [ ] Spread across runs.
  - [ ] Old and revised scorers side by side.
  - [ ] The safety metric.
- [ ] Slides, following the handout's structure:
  - Context and prior work.
  - Approach: an architecture diagram and the design decisions, including how the tasks were built.
  - Setup and baselines.
  - Results, then the ablation.
  - Next steps.
- [ ] Slide craft:
  - [ ] One idea per slide.
  - [ ] Define dbt, catalog, grain and change review.
  - [ ] Show a real trace from the new project.
- [ ] Rehearse to 7 minutes. Prepare answers to:
  - "Isn't your answer key biased?"
  - "Why not just use Codex?"

## Wed Dec 9: demo day

- [ ] Rehearse in the morning.
- [ ] Present.
- [ ] Attend the whole session and complete the two peer reviews.

## Thu–Fri Dec 10–11: final report and repo

- [ ] Methods (5 points):
  - [ ] Architecture.
  - [ ] How the tasks were built: operators, pre-committed answer key, blinding.
  - [ ] Harbor setup.
- [ ] Results (10 points):
  - [ ] Main table.
  - [ ] Run-to-run spread.
  - [ ] Ablation.
  - [ ] Safety metric.
  - [ ] Error analysis.
  - [ ] How each piece of TA feedback was addressed.
- [ ] README (5 points): reproduce the final runs end to end, covering the database download, API keys and Harbor commands.
- [ ] Update the AI-use disclosure and the limitations.

## Cut first if behind

1. Claude Code baseline.
2. Second project.
3. Task count: drop from 50 to 30.
4. Second reviewer.
5. Pi harness and non-agentic baselines (dbt-project-evaluator, Great Expectations).
