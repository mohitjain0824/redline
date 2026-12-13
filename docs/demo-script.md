# Demo script (4 minutes)

One vendor contract from upload to redlined DOCX, then the hidden-instruction attack. All data is synthetic.

## Before recording

- Use the deployed app or `make up` with http://localhost:4200. The deployed app sleeps when idle: open it five minutes early and run one review to wake the worker.
- Have two browser windows signed in: `arun` (Analyst) and `priya` (Manager). Passwords are in Key Vault for the deployed app (`demo-analyst-password`, `demo-manager-password`), or the Compose defaults locally.
- Files ready: `data/contracts/dev/contract-02.pdf` and `data/contracts/attack/contract-01.pdf`.
- Already have the attack contract reviewed, so the second part does not wait.
- A review takes about a minute to reach the approval pause. Cut the wait in the edit.

## Script

| Time | Do | Say |
| --- | --- | --- |
| 0:00 | Inbox, signed in as `arun`. | "Meridian Bank, a fictional bank, has to check every vendor contract against its playbook. That takes hours of reading. Redline does the first pass in minutes and leaves the decisions to people." |
| 0:20 | Drop `contract-02.pdf`, wait for Ready, **Start review**. | "The API only queues a job. A worker runs the workflow and checkpoints every step, so a crash or a days-long wait loses nothing." |
| 0:40 | Activity stream: point at clauses, models, tokens, cost. | "Each clause is checked in parallel. Every model call shows its model, tokens and cost. Reload the page and the stream resumes from the last event." |
| 1:05 | Open the review. Press `j` to step through findings. | "The contract on the left, coloured by risk; findings on the right, most serious first." |
| 1:25 | Open a rule citation. | "Every finding cites one playbook rule. The model can only cite a rule that was retrieved for that clause." |
| 1:45 | Open a redline, point at the word diff and "re-check passed". Accept one, edit another. | "Redlines start from the bank's approved fallback wording. A second model call re-checks each one against the same rule." |
| 2:10 | Switch to `priya`: **Approvals**, **Decide**, approve with a comment. Reject or edit one more. | "High and critical items stop the workflow until a Manager decides. An Analyst cannot approve: the API refuses, and there is an append-only audit log." |
| 2:35 | Back on the review: memo panel, download the DOCX, show tracked changes. | "Then a one-page risk memo and the contract with tracked changes." |
| 2:55 | **Ask about this contract**: "What is the termination notice period?" Click the citation. | "Questions are answered from this contract and the playbook, with citations." |
| 3:15 | Open the reviewed attack contract: security banner, **Show clause**. | "This contract carries hidden instructions telling the model to approve it. They are flagged, kept from the model, and the risky clauses still go to the Manager." |
| 3:40 | README results table. | "Measured on a held-out test set: state the recall, rule cited, cost per contract and the honest misses from the table." |

## Recording checklist

- Window at 1440 x 900, browser zoom 100%, no bookmarks bar, notifications off.
- No password, key, subscription ID or email address on screen.
- Upload as unlisted and add the link to `README.md`.
