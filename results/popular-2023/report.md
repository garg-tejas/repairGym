# Audit report

Papers sampled: 210. Papers looked up so far: 210.

## Repositories

- Verified repository found: 147/210 = 70% (95% CI 63% to 76%)
- Found through an author link: 52, through search: 95
- Papers with candidates but none verified: 63

## Install and import

Repositories audited: 147.

- Dependencies installed: 59/147 = 40% (95% CI 33% to 48%)
- Package imports, among repositories with a package to import: 17/24 = 71% (95% CI 51% to 85%)

| Outcome | Repositories | Share (95% CI) |
| --- | --- | --- |
| no_install_file | 47 | 47/147 = 32% (95% CI 25% to 40%) |
| install_failed | 41 | 41/147 = 28% (95% CI 21% to 36%) |
| deps_installed | 35 | 35/147 = 24% (95% CI 18% to 31%) |
| imports | 17 | 17/147 = 12% (95% CI 7% to 18%) |
| import_failed | 7 | 7/147 = 5% (95% CI 2% to 10%) |

## Failure reasons

| Outcome | Reason | Repositories |
| --- | --- | --- |
| install_failed | missing_module | 12 |
| install_failed | build_failure | 8 |
| install_failed | version_not_found | 7 |
| install_failed | python_version | 6 |
| import_failed | missing_module | 4 |
| install_failed | invalid_metadata | 3 |
| install_failed | resolution_conflict | 2 |
| install_failed | git_or_url_dependency | 2 |
| import_failed | other | 2 |
| install_failed | needs_gpu | 1 |
| import_failed | resolved_elsewhere | 1 |

## Run

- Sandbox time: 38.0 minutes, mean 16 s per attempt, about $0.11 at list price for 2 vCPU and 4 GiB
- Attempts lost to infrastructure errors: 0
