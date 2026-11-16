# Example conversations

These are **real outputs** captured from the running demo (synthetic *Northwind Freight* documents), not written by hand.
They were produced in **offline extractive mode** (no AI key configured): each answer quotes the best-matching
sentences from the retrieved documents and cites them. A connected language model writes fluent, synthesized answers;
no live-model transcript has been captured because no API key was available when this was written.
The point of these examples is the *behavior* around the answer: citations, honest 'not found', and permissions.

## Chloe (Legal): What are the payment terms and late interest in the Harbor Parts agreements?

**Result:** Supported by documents

> Supplier Agreement: Harbor Parts Ltd [1]
> Late payments incur interest at 1 percent per month. [1]
> Harbor Parts' total liability under this agreement is capped at 500,000 dollars per year. [1]

**Cited sources:** supplier_contract_2024.pdf, page 1

## Chloe (Legal): How much notice do we need to give so the Harbor Parts contract does not renew?

**Result:** Not found in documents

> I couldn't find this in the documents you have access to, so I can't answer it reliably. Try rephrasing the question, or check whether the relevant document has been uploaded.

**Cited sources:** none

## Chloe (Legal): What is the best pizza topping?

**Result:** Not found in documents

> I couldn't find this in the documents you have access to, so I can't answer it reliably. Try rephrasing the question, or check whether the relevant document has been uploaded.

**Cited sources:** none

## Ben (Employee): How many days a week can I work from home?

**Result:** Supported by documents

> Eligible employees may work from home up to 3 days per week. [6]

**Cited sources:** remote_work_policy.pdf, page 1

## Ben (Employee): Where do I send a suspicious email?

**Result:** Supported by documents

> Do not forward suspicious emails to colleagues. [4]

**Cited sources:** security_policy.docx

## Ben (Employee): What is the liability cap with Harbor Parts?

**Result:** Not found in documents

> I couldn't find this in the documents you have access to, so I can't answer it reliably. Try rephrasing the question, or check whether the relevant document has been uploaded.

**Cited sources:** none

## Ben (Employee): What is the VP salary band?

**Result:** Not found in documents

> I couldn't find this in the documents you have access to, so I can't answer it reliably. Try rephrasing the question, or check whether the relevant document has been uploaded.

**Cited sources:** none

## Amira (Admin): What is the VP salary band?

**Result:** Supported by documents

> Director level base salary band: 140,000 to 175,000 dollars. [1]
> VP level band: 180,000 to 230,000 dollars. [1]

**Cited sources:** executive_compensation.md

## What these show

- **Grounding:** every supported answer cites the document and page it came from.
- **Honest abstention:** the pizza question is answered with 'not found', and no model is called.
- **Permissions:** Ben asked about the supplier contract and the executive salary band and got 'not found'. Chloe (Legal) can read the contract; only the administrator can read the restricted compensation document. The documents were never retrieved for Ben, so they never reached the answer step.
## Known weaknesses visible in these examples (offline mode)

- **A false "not found".** Chloe's renewal-notice question *is* answered in the contract ("renews automatically for 12 months unless either party gives 90 days written notice"). The offline answerer only matches shared words, and "notice" is the only one it shares with the question, so it abstained. Retrieval did surface the right contract; the weakness is the answerer, not the search. A connected language model is expected to handle this; that has not been verified here.
- **A less useful quote.** Ben's suspicious-email question was answered with a true but less helpful sentence ("Do not forward suspicious emails to colleagues") rather than the sentence naming the reporting address.
- **No synthesis.** The first Chloe answer quotes three sentences, one of which (the liability cap) was not asked for. The offline mode cannot summarize or compare; it only quotes.

These are the honest limits of running without an AI key. They are also why the abstention path matters: when the answerer cannot find support, it says so rather than inventing something.
