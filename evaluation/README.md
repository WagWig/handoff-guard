# Decision checks

This page covers the original SQL policy regression suite. See the [separate agent evaluation](holdout/README.md) for the 36 held-out investigations, model attempts and rules-only comparator.

Run `python -m guard.evaluation` from the repository root. It starts a fresh simulation, prints a JSON report and exits with a nonzero status on any disagreement. Duplicate, missing and unexpected case IDs fail the run.

The [reference cases](reference.json) specify the intended action and rationale for each fictional account at 10:30 UTC on June 12, 2026. The labels come from the scenario descriptions. The SQL policy and the reference share the same design assumptions, so this is a regression suite. It cannot estimate accuracy on unseen customer data.

## What the comparison measures

Both policies see the same destination records after event ordering and deduplication. The simple baseline clears accounts where HubSpot says customer and ChurnZero says active. It proposes repair in every other case. The SQL policy can also defer a recent handoff or flag a conflict for review.

The shared question is **should we propose a repair?** Counting four-way matches would penalize the baseline for actions it cannot express. Track missed eligible repairs as well, since always withholding would produce zero incorrect proposals.

| Policy | Repairs proposed | Incorrect proposals | Eligible repairs missed |
| --- | ---: | ---: | ---: |
| Stage labels alone | 7 | 3 | 0 |
| SQL with version and grace checks | 4 | 0 | 0 |

An incorrect repair proposal is any recommendation to repair when the reference calls for a different action. The baseline would intervene in two recent handoffs and one same-version conflict. It would also clear a newer-version conflict and a late retry. The counts describe recommendations before human approval.

**Reference change for HG-009.** The original label assumed the destination ignored stale retries. We changed it from clear to review because a delivery log cannot establish that guarantee. The raw events stay fixed. Both labels withhold repair, so this changes the routing expectation only.

## How to test human impact

Before any deployment, freeze a separate set of representative handoffs and have two reviewers independently label each case, resolving disagreements before scoring. Randomly assign comparable cases to manual or assisted review and balance assignments by reviewer and issue type. Keep all writes disabled during the trial.

Measure human time from opening the case through the final decision, including corrections. Report median and 90th percentile per group, reviewer coverage, incorrect repair proposals and missed conflicts. Estimate net hours saved at a fixed volume by multiplying the difference in mean human seconds per case by that volume and dividing by 3,600. Allow negative values.

One possible trial goal is a 20% reduction in median review time with no increase in missed conflicts. This is a proposed threshold. The demo contains no human timing data.
