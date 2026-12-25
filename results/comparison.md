# Cohort comparison

- **random-2026-10**: Uniform random sample (seed 0) of 500 of the 9465 cs.LG or cs.CL papers submitted to arXiv from 2026-10-01 to 2026-10-31.
- **random-2023-10**: Uniform random sample (seed 0) of 500 of the 5187 cs.LG or cs.CL papers submitted to arXiv from 2023-10-01 to 2023-10-31.
- **popular-2026**: The 35 most upvoted Hugging Face Daily Papers of each of the months 2026-05, 2026-06, 2026-07, 2026-08, 2026-09, 2026-10, with upvotes as of 2026-12-25. Popular papers, not a representative sample.
- **popular-2023**: The 35 most upvoted Hugging Face Daily Papers of each of the months 2023-05, 2023-06, 2023-07, 2023-08, 2023-09, 2023-10, with upvotes as of 2026-12-25. Popular papers, not a representative sample.

Proportions with 95% Wilson intervals. Under each table are the pairs whose intervals do not overlap; every other difference is within the uncertainty. No correction is made for the number of comparisons.

## All verified repositories

| Measure | random-2026-10 | random-2023-10 | popular-2026 | popular-2023 |
| --- | --- | --- | --- | --- |
| Verified repository found | 76/300 = 25% (95% CI 21% to 31%) | 149/300 = 50% (95% CI 44% to 55%) | 162/210 = 77% (95% CI 71% to 82%) | 147/210 = 70% (95% CI 63% to 76%) |
| No install file | 14/76 = 18% (95% CI 11% to 29%) | 73/149 = 49% (95% CI 41% to 57%) | 59/159 = 37% (95% CI 30% to 45%) | 47/147 = 32% (95% CI 25% to 40%) |
| Dependencies installed | 53/76 = 70% (95% CI 59% to 79%) | 36/149 = 24% (95% CI 18% to 32%) | 79/159 = 50% (95% CI 42% to 57%) | 59/147 = 40% (95% CI 33% to 48%) |
| Dependencies installed, given an install file | 53/62 = 85% (95% CI 75% to 92%) | 36/75 = 48% (95% CI 37% to 59%) | 79/100 = 79% (95% CI 70% to 86%) | 59/100 = 59% (95% CI 49% to 68%) |
| Package imports, given a package | 27/27 = 100% (95% CI 88% to 100%) | 5/8 = 62% (95% CI 31% to 86%) | 58/60 = 97% (95% CI 89% to 99%) | 17/24 = 71% (95% CI 51% to 85%) |

- Verified repository found: random-2026-10 and random-2023-10
- Verified repository found: random-2026-10 and popular-2026
- Verified repository found: random-2026-10 and popular-2023
- Verified repository found: random-2023-10 and popular-2026
- Verified repository found: random-2023-10 and popular-2023
- No install file: random-2026-10 and random-2023-10
- No install file: random-2026-10 and popular-2026
- No install file: random-2023-10 and popular-2023
- Dependencies installed: random-2026-10 and random-2023-10
- Dependencies installed: random-2026-10 and popular-2026
- Dependencies installed: random-2026-10 and popular-2023
- Dependencies installed: random-2023-10 and popular-2026
- Dependencies installed: random-2023-10 and popular-2023
- Dependencies installed, given an install file: random-2026-10 and random-2023-10
- Dependencies installed, given an install file: random-2026-10 and popular-2023
- Dependencies installed, given an install file: random-2023-10 and popular-2026
- Dependencies installed, given an install file: popular-2026 and popular-2023
- Package imports, given a package: random-2026-10 and random-2023-10
- Package imports, given a package: random-2026-10 and popular-2023
- Package imports, given a package: random-2023-10 and popular-2026
- Package imports, given a package: popular-2026 and popular-2023

## Only repositories linked by the authors

| Measure | random-2026-10 | random-2023-10 | popular-2026 | popular-2023 |
| --- | --- | --- | --- | --- |
| No install file | 9/40 = 22% (95% CI 12% to 38%) | 18/45 = 40% (95% CI 27% to 55%) | 17/46 = 37% (95% CI 25% to 51%) | 16/52 = 31% (95% CI 20% to 44%) |
| Dependencies installed | 29/40 = 72% (95% CI 57% to 84%) | 13/45 = 29% (95% CI 18% to 43%) | 24/46 = 52% (95% CI 38% to 66%) | 21/52 = 40% (95% CI 28% to 54%) |
| Dependencies installed, given an install file | 29/31 = 94% (95% CI 79% to 98%) | 13/27 = 48% (95% CI 31% to 66%) | 24/29 = 83% (95% CI 65% to 92%) | 21/36 = 58% (95% CI 42% to 73%) |
| Package imports, given a package | 16/16 = 100% (95% CI 81% to 100%) | 3/4 = 75% (95% CI 30% to 95%) | 20/22 = 91% (95% CI 72% to 97%) | 9/11 = 82% (95% CI 52% to 95%) |

- Dependencies installed: random-2026-10 and random-2023-10
- Dependencies installed: random-2026-10 and popular-2023
- Dependencies installed, given an install file: random-2026-10 and random-2023-10
- Dependencies installed, given an install file: random-2026-10 and popular-2023
