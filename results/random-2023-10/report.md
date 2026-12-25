# Audit report

Papers sampled: 500. Papers looked up so far: 300.

## Repositories

- Verified repository found: 149/300 = 50% (95% CI 44% to 55%)
- Found through an author link: 45, through search: 104
- Papers with candidates but none verified: 151

## Install and import

Repositories audited: 149.

- Dependencies installed: 36/149 = 24% (95% CI 18% to 32%)
- Package imports, among repositories with a package to import: 5/8 = 62% (95% CI 31% to 86%)

| Outcome | Repositories | Share (95% CI) |
| --- | --- | --- |
| no_install_file | 73 | 73/149 = 49% (95% CI 41% to 57%) |
| install_failed | 39 | 39/149 = 26% (95% CI 20% to 34%) |
| deps_installed | 28 | 28/149 = 19% (95% CI 13% to 26%) |
| imports | 5 | 5/149 = 3% (95% CI 1% to 8%) |
| import_failed | 3 | 3/149 = 2% (95% CI 1% to 6%) |
| conda_only | 1 | 1/149 = 1% (95% CI 0% to 4%) |

## Failure reasons

| Outcome | Reason | Repositories |
| --- | --- | --- |
| install_failed | version_not_found | 8 |
| install_failed | invalid_metadata | 7 |
| install_failed | build_failure | 6 |
| install_failed | missing_module | 6 |
| install_failed | resolution_conflict | 4 |
| install_failed | system_library | 4 |
| import_failed | missing_module | 2 |
| install_failed | other | 2 |
| install_failed | python_version | 2 |
| import_failed | resolved_elsewhere | 1 |

## Run

- Sandbox time: 23.5 minutes, mean 9 s per attempt, about $0.06 at list price for 2 vCPU and 4 GiB
- Attempts lost to infrastructure errors: 0
