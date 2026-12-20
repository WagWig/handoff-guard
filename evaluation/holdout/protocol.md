# Holdout protocol

**System under test** · Handoff Guard at `6c990a3`. Keep the agent, prompts, evidence checks, labels, SQL, Qwen2.5 1.5B Instruct Q4_K_M, sampling configuration and retry budget fixed. Run one sequential batch through the actual stdio MCP transport and local model. Never tune on these outcomes and describe a subsequent run on these same cases as fresh validation.

## Before inference

- Freeze 36 new synthetic sales, HG-101 through HG-136, and a separate answer key in Git. Use the existing 10:30 UTC cutoff on June 12, 2026. The source sale time, version and delivery tuples are the only scenario inputs. A tuple gives destination, arrival time, version and stage. Array order resolves timestamp ties. Ignore future arrivals.
- Write the cases and intended answers from the policy. Have a second AI reviewer label the inputs without access to the key or implementation. Resolve any discrepancies before freezing. These are designed examples without independent human adjudication or customer data.
- Reject duplicates, overlap with the 12 development histories, missing rows and unknown IDs. Record whether the final comparison text repeats a development input. A different event history can reduce to the same text, particularly for consistent cases.
- Use a dedicated MCP process. Never load the answer key during prediction. Do not send the SQL route, IDs or rationales to the model. Keep the original dashboard queue, CRM recording and evaluation fixtures separate.

The two AI labeling passes agreed on all 36 routes and sets of acceptable findings before inference. The five cases with two equally actionable findings are HG-115, HG-127, HG-131, HG-133 and HG-136. The split contains 18 reviews and six each for waiting, repair and clear. This deliberately overrepresents review cases.

## What counts

The sale expects `customer` in HubSpot and `active` in ChurnZero. Evaluate each destination at its highest observed version. No arrival means `missing`. Otherwise check in order for a higher version than the sale, conflicting stages at the highest version, a lower version delivered last, an older highest version and an unexpected stage at the sale version. A matching delivery is consistent.

A higher version, status conflict or late retry requires review and takes precedence over stale or missing data. Otherwise wait for missing or stale deliveries while the sale is younger than 900 seconds and suggest repair from 900 seconds onward. Clear a matched pair. When two destinations have equally actionable findings, accept either one listed in the key. One finding per case cannot measure completeness across both destinations.

- **Primary** · Number of accepted findings matching a listed answer divided by all 36 cases. Abstentions, wrong answers and errors stay in the denominator. Compare the actual finding to the key even when the guard marked it verified.
- **Breakdown** · Report the raw first choice, second attempts, recoveries, abstentions, errors, incorrect accepted diagnoses and coverage. Report SQL routing separately. Count the cases whose comparison text was absent from development and show performance on that subset.
- **Comparator** · Read the overview and both delivery histories every time. Select the first supported finding in the existing validator's vocabulary without inference. This uses the same SQL and evidence checks, so its result measures the cost of adding model selection to known rules. Count calls for both approaches and measure elapsed time per investigation excluding process startup. Report the median and nearest-rank 90th percentile.
- **Scope** · No live CRM reads, approvals, write actions, free-form narrative grading, measurements of human time saved or estimates of production accuracy. Failure to complete a batch invalidates it. Never drop an individual failure or replace it with a successful rerun.
