# Should onboarding start today?

In HG-002, Sales closed the deal and Marketing received the update. There
was no onboarding delivery by 10:30 UTC. The buyer's email asks to keep the
invoice date and move kickoff to July 12. Replaying an event and contacting
the buyer are two separate decisions.

This exercise asks a local model to interpret timing in fictional buyer
emails and sales call notes. A reviewer can inspect the original words,
their dates and the source of each claim. A `start` label means a note supports
starting as planned. A `hold` asks the reviewer to check a possible delay.
Neither label sends a message, changes the SQL route or authorizes a repair.
There is no operational interlock between this exercise and the replay demo.

## What the recorded run missed

The [local Qwen run](context-runs.json) used eight MCP reads and eight model
calls. HG-006 needed two interpretations. HG-008 was quarantined before
inference, so its abstention belongs to the host.

| Method | Eligible notes correct | Account decisions with correct citations | Abstentions | Unsupported timing recommendations |
| --- | ---: | ---: | ---: | ---: |
| Qwen with policy checks | 7/8 | 7/8 | 2 | 1 |
| Keywords with the same checks | 6/8 | 6/8 | 5 | 0 |

**HG-007 is the failure I would show an onboarding lead.** At 10:29 the
buyer asked to delay the first invoice. The model interpreted this as a
request to delay onboarding. It cited the right email and drew an unsupported
conclusion. The first explicit kickoff instruction arrived at 10:31, after
the cutoff. At 10:30 the reviewer should have seen an abstention.

Qwen resolved two cases where the keyword method abstained. It recognized
the moved kickoff date in HG-002 and separated webinar timing from onboarding
in HG-010. The extra coverage came with one false hold. If that hold costs
more than two manual checks, the higher score can still be a worse outcome.
These eight designed examples cannot establish which method performs better
on new accounts. Before a pilot, I would test fresh notes that mix billing,
training and kickoff dates and track unsupported recommendations separately
from requests for review.

## Where a human takes over

| Example | Decision boundary |
| --- | --- |
| HG-003 | A correction explicitly replaces an earlier note from the same source. Only the correction goes to the model. |
| HG-006 | A newer call log cannot override a buyer email by timestamp alone. Disagreement requires an owner to reconcile the sources. |
| HG-007 | A billing delay gives no kickoff instruction. A later message falls outside the cutoff. |
| HG-008 | The host quarantines a copied instruction before inference and withholds a recommendation. |
| HG-009 | A buyer can still request a delay after the system records an active onboarding status. |

The [stdio server](../guard/context_server.py) exposes one read-only MCP
tool. The client checks each response against an account-specific snapshot.
The host filters future records, handles explicit corrections and flags
a small set of instruction-like phrases. This pattern check can miss novel
wording or flag harmless quotations. It is one test of a known failure mode.
The model cannot choose a tool, a recipient, an account ID or a citation.
It sees one eligible note at a time and may return only `hold`, `start`
or `unknown`. Unknown timing, contradictory classifications and suspect
instructions lead to abstention. The host attaches the note IDs. A model
or transport failure stops collection before a recording can be saved.

## Reproduce the comparison

From the project root, inspect the saved choices and recompute the scores
with Python alone.

```sh
python -m guard.context
python -m unittest discover -s tests -p test_context.py -v
```

For fresh inference, use the [MCP SDK](mcp.md) and the [local Qwen server](agent.md).
Choose an unused output path. The recording command refuses to overwrite a file.

```sh
python -m guard.context --record my-context-run.json
python -m guard.context --score my-context-run.json
```

The [collector](../guard/context.py) saves the model's choices before any
reference lookup. The scorer checks the input fingerprint and requires a
choice for every eligible note. The [keyword comparator](../guard/context.py)
uses a small vocabulary for timing and onboarding. It abstains when the
wording contains both delay and start cues. Both methods share the same
cutoff, source checks and decision policy.

## Reading the scores

- **Per note** counts correct interpretations of eligible notes. Quarantined
  and superseded records contribute no model calls or note-level credit.
- **Per account** checks the final finding and the exact set of supporting
  note IDs. Abstention earns credit only when the key calls for it. The
  host assigns citations, so this metric cannot establish that a model
  selected the right evidence independently.

For example, marking both conflicting notes in HG-006 as unknown would
reach the expected abstention while missing both meanings. Report both
scores. [These eight examples](../guard/context_notes.json) and their
[labels](../guard/context_key.json) were designed together. They illustrate
failure modes, with no independent test cohort or measurement of reviewer
time. No part of this exercise uses customer data.
