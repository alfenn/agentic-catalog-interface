# Third-party material in these images

- dbt projects `helixops_saas` and `airbnb` and their DuckDB release databases come from
  [dbt-labs/ade-bench](https://github.com/dbt-labs/ade-bench) at commit
  `c305600ebf17e7e7c4550bd401b6ddb530beb7c8` and its `databases` release, under the
  Apache License 2.0 (`/opt/ade/LICENSE`). Only the project directories are included; no
  ADE-bench tasks, solutions or tests.
- `dbt-labs/dbt_utils` 1.3.2 (commit `09382f23693f2e8bc1dca275cc39638129e4c683`), Apache-2.0,
  vendored under `/workspace/project/dbt_packages/dbt_utils`.
- Modifications: `profiles.yml` is replaced with a DuckDB-only profile, and the warehouse
  carries frozen clock macros (see `experiments/ade_suite/resources.yaml`).
