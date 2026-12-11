# Meridian Bank Vendor Contract Playbook

Version 3.2, effective 1 October 2026. Owner: Legal, Commercial Contracts. Approved by the Third-Party Risk Committee.

Meridian Bank is a fictional bank. This playbook and every contract reviewed against it are synthetic.

## About this playbook

This playbook sets out Meridian Bank's negotiating positions for vendor contracts: master services agreements (MSA), statements of work (SOW) and data processing agreements (DPA). It covers twelve clause types and sixty rules. Every rule has an identifier such as `LOL-01`, and every review finding must cite the rule it relies on.

Each rule states:

- **Standard position:** what Meridian expects the contract to say. A clause that meets the standard position is low risk.
- **Acceptable fallback:** the furthest Meridian will move without escalation beyond the Analyst. A clause that falls between the standard position and the acceptable fallback is medium risk.
- **Unacceptable position:** wording Meridian will not sign without approval. A clause in this position carries the rule's risk level.
- **Risk level:** the risk when the unacceptable position is present: high or critical (a few procedural rules are medium).
- **Escalation:** who must decide when the clause is not at the standard position.
- **Approved fallback text:** language the reviewer may propose as a redline. It is pre-approved by Legal and may be adapted only to fit defined terms and numbers in the contract.

### Risk levels and decision rights

- **Low:** the clause meets the standard position. No action.
- **Medium:** the clause sits within the acceptable fallback. The Analyst decides whether to accept it or propose the approved fallback text, and records the reason.
- **High:** the clause is in an unacceptable position that exposes Meridian to material financial, operational or legal loss. A redline is required and a Manager (Legal or Risk) must approve, edit or reject it before the review closes.
- **Critical:** the clause is in an unacceptable position that could cause regulatory breach, unlimited loss or loss of control over customer data or critical services. A redline is required, a Manager must approve it, and the contract may not be signed until the clause is resolved.

### How to apply the rules

1. Classify each clause into one of the twelve clause types below. Clauses that fit none of them (definitions, notices, counterparts and similar boilerplate) are not assessed.
2. Compare the clause with every rule for its type. Where a clause engages several rules, report the rule with the highest risk level.
3. Judge the substance, not the wording. A clause that uses different words to reach an unacceptable position is still unacceptable.
4. Where the contract is silent on a matter covered by a rule, treat the gap as the unacceptable position only if the rule says so.
5. Cite the rule ID in every finding. A finding that cites no rule is invalid.

### Related policies

- *Meridian Bank Vendor Information Security and Data Protection Standard* (the InfoSec Standard), referenced by the data protection, subcontracting and audit rules.
- *Meridian Bank Third-Party Risk Management Policy* (the TPRM Policy), which sets vendor tiers, the Approved Jurisdictions List and ongoing due diligence.

The **Approved Jurisdictions List** in the TPRM Policy currently contains: the United States, the United Kingdom, the European Economic Area, Canada and Singapore. Meridian's home governing law is the law of the State of New York.

## 1. Limitation of liability

**Clause type:** `limitation_of_liability`

Liability clauses decide how much Meridian can recover when a vendor fails, and how much Meridian can lose. Meridian accepts a mutual cap on ordinary claims, but never a cap so low that the vendor has no incentive to perform, and never an uncapped exposure for Meridian itself.

### LOL-01 Vendor liability cap of at least 12 months' fees

- **Standard position:** The vendor's aggregate liability is capped at no less than the fees paid or payable in the twelve months before the claim, or a fixed amount at least equal to one year of fees.
- **Acceptable fallback:** A cap of no less than six months' fees, where the services are not critical and the carve-outs in LOL-02 and LOL-05 apply.
- **Unacceptable position:** A cap below six months' fees, a cap equal to fees for a single month or a single invoice, or a nominal fixed amount that is small relative to the contract value.
- **Risk level:** High
- **Escalation:** Manager (Legal) approval for any cap below twelve months' fees on a critical or high-tier vendor.
- **Approved fallback text:** "Subject to clauses [carve-outs], each party's total aggregate liability arising out of or in connection with this Agreement shall not exceed an amount equal to the total fees paid or payable by Meridian under this Agreement in the twelve (12) months immediately preceding the event giving rise to the claim."

### LOL-02 Data, security and confidentiality breaches outside the general cap

- **Standard position:** Losses arising from the vendor's breach of its data protection, information security or confidentiality obligations are either uncapped or subject to a separate super-cap of at least three times annual fees.
- **Acceptable fallback:** A super-cap of at least two times annual fees for those losses.
- **Unacceptable position:** Data, security and confidentiality breaches fall under the general cap, or are excluded from the vendor's liability altogether.
- **Risk level:** Critical
- **Escalation:** Manager (Legal) and Chief Information Security Officer must approve any super-cap below three times annual fees.
- **Approved fallback text:** "The limitation in clause [general cap] shall not apply to the Vendor's liability for breach of its obligations under clauses [data protection], [information security] and [confidentiality], which shall be subject to a separate aggregate cap equal to three (3) times the annual fees payable under this Agreement."

### LOL-03 Meridian's liability is always capped

- **Standard position:** Meridian's liability is capped on the same basis as the vendor's, and Meridian's liability for fees is limited to fees properly due.
- **Acceptable fallback:** Meridian's cap is higher than the vendor's but still a fixed, finite amount.
- **Unacceptable position:** Meridian's liability, or each party's liability, is unlimited; or the cap applies to the vendor only.
- **Risk level:** Critical
- **Escalation:** Manager (Legal) approval; the General Counsel must be informed of any uncapped Meridian exposure.
- **Approved fallback text:** "The limitations and exclusions of liability in this clause apply equally to both parties. In no event shall Meridian's total aggregate liability under this Agreement exceed the total fees paid or payable by Meridian in the twelve (12) months immediately preceding the event giving rise to the claim."

### LOL-04 Excluded losses do not include fines, remediation or data restoration

- **Standard position:** The exclusion of indirect and consequential loss is mutual and expressly does not exclude regulatory fines and penalties, costs of notifying affected customers, data restoration costs and costs of procuring replacement services.
- **Acceptable fallback:** Regulatory fines are excluded only to the extent the law prohibits indemnifying them; the other heads of loss remain recoverable.
- **Unacceptable position:** The exclusion covers regulatory fines, remediation, notification or data restoration costs, or loss of data generally.
- **Risk level:** High
- **Escalation:** Manager (Legal) approval.
- **Approved fallback text:** "For the avoidance of doubt, the following shall be recoverable as direct losses and shall not be excluded by this clause: (a) regulatory fines and penalties to the extent permitted by law; (b) the reasonable costs of notifying affected customers and regulators; (c) the costs of restoring or recreating lost or corrupted data; and (d) the reasonable additional costs of procuring replacement services."

### LOL-05 No exclusion for fraud, gross negligence or wilful misconduct

- **Standard position:** Nothing in the agreement limits or excludes liability for fraud, fraudulent misrepresentation, gross negligence, wilful misconduct, death or personal injury caused by negligence, or any liability that cannot be limited by law.
- **Acceptable fallback:** None. This rule has no fallback.
- **Unacceptable position:** The cap or exclusions apply to fraud, gross negligence or wilful misconduct, or the clause has no such carve-out.
- **Risk level:** Critical
- **Escalation:** Manager (Legal) approval; no Manager may accept the unacceptable position without the General Counsel.
- **Approved fallback text:** "Nothing in this Agreement limits or excludes either party's liability for: (a) death or personal injury caused by its negligence; (b) fraud or fraudulent misrepresentation; (c) gross negligence or wilful misconduct; or (d) any other liability which cannot be limited or excluded by applicable law."

## 2. Indemnity

**Clause type:** `indemnity`

Indemnities move the cost of specific third-party claims to the party best placed to control the risk. Meridian expects the vendor to stand behind its own technology and its own handling of Meridian data, and gives only narrow indemnities in return.

### IND-01 Vendor indemnity for intellectual property infringement

- **Standard position:** The vendor defends and indemnifies Meridian against all third-party claims that the services, software or deliverables infringe any intellectual property right, in any jurisdiction where Meridian uses them.
- **Acceptable fallback:** The indemnity is limited to infringement of patents, copyrights and trade secrets in the jurisdictions on the Approved Jurisdictions List, with the usual exceptions for Meridian's own modifications.
- **Unacceptable position:** No IP indemnity, an indemnity limited to a refund of fees, or an indemnity that excludes claims arising from the vendor's own third-party components.
- **Risk level:** High
- **Escalation:** Manager (Legal) approval.
- **Approved fallback text:** "The Vendor shall defend, indemnify and hold harmless Meridian and its affiliates from and against all losses, damages, costs and expenses (including reasonable legal fees) arising from any claim that the receipt or use of the Services or Deliverables in accordance with this Agreement infringes the intellectual property rights of any third party."

### IND-02 Vendor indemnity for data breach and regulatory action

- **Standard position:** The vendor indemnifies Meridian against third-party claims, regulatory fines (where permitted by law) and remediation costs arising from the vendor's breach of data protection, confidentiality or security obligations.
- **Acceptable fallback:** The indemnity is subject to the LOL-02 super-cap rather than being unlimited.
- **Unacceptable position:** The vendor gives no data-breach indemnity, or expressly excludes regulatory fines, customer claims and remediation costs caused by its own breach.
- **Risk level:** Critical
- **Escalation:** Manager (Legal) and Chief Information Security Officer approval.
- **Approved fallback text:** "The Vendor shall indemnify Meridian against all losses, fines and penalties (to the extent permitted by law), costs of notification and remediation, and third-party claims arising from any breach by the Vendor or its subcontractors of clauses [data protection], [information security] or [confidentiality]."

### IND-03 Meridian gives only narrow indemnities

- **Standard position:** Meridian indemnifies the vendor only for claims arising from data or materials Meridian supplies in breach of law, or Meridian's use of the services in breach of the agreement.
- **Acceptable fallback:** A mutual indemnity for each party's breach of applicable law, subject to the general cap.
- **Unacceptable position:** Meridian indemnifies the vendor for any claim "arising out of or relating to" Meridian's use of the services, for the vendor's own negligence, or without a cap.
- **Risk level:** High
- **Escalation:** Manager (Legal) approval.
- **Approved fallback text:** "Meridian shall indemnify the Vendor against third-party claims to the extent arising from data or materials supplied by Meridian in breach of applicable law, provided that this indemnity shall not apply to the extent the claim results from the Vendor's breach of this Agreement or its negligence."

### IND-04 Fair indemnity procedure

- **Standard position:** The indemnified party gives prompt notice; the indemnifying party controls the defence; no settlement that admits fault on behalf of Meridian or imposes obligations on Meridian without Meridian's written consent.
- **Acceptable fallback:** Failure to give prompt notice reduces the indemnity only to the extent the indemnifying party is actually prejudiced.
- **Unacceptable position:** Any delay in notice voids the indemnity, or the vendor may settle claims that bind Meridian or admit Meridian's fault without consent.
- **Risk level:** Medium
- **Escalation:** Analyst decides; consult Legal if the vendor refuses.
- **Approved fallback text:** "The indemnifying party shall not settle any claim in a manner that admits fault on behalf of, or imposes any obligation on, the indemnified party without the indemnified party's prior written consent. A failure to give prompt notice shall relieve the indemnifying party of its obligations only to the extent it is materially prejudiced by that failure."

### IND-05 Indemnities sit outside the general cap

- **Standard position:** The vendor's IP and data-breach indemnities are uncapped or subject only to the LOL-02 super-cap.
- **Acceptable fallback:** The IP indemnity is capped at no less than three times annual fees.
- **Unacceptable position:** All indemnities fall within a general cap of twelve months' fees or less.
- **Risk level:** High
- **Escalation:** Manager (Legal) approval.
- **Approved fallback text:** "The limitations of liability in clause [general cap] shall not apply to the Vendor's obligations under clauses [IP indemnity] and [data breach indemnity]."

## 3. Termination

**Clause type:** `termination`

Meridian must be able to leave a vendor relationship in an orderly way, and must never be left without a critical service at short notice. Supervisory expectations on outsourcing require exit rights and tested exit plans.

### TRM-01 Meridian may terminate for convenience on short notice

- **Standard position:** Meridian may terminate the agreement, or any SOW, for convenience on no more than thirty (30) days' written notice, without paying a termination fee beyond fees for services already delivered.
- **Acceptable fallback:** Notice of up to ninety (90) days, or a termination fee limited to documented, non-cancellable third-party costs.
- **Unacceptable position:** No termination for convenience, notice longer than ninety days, a minimum commitment period before Meridian may terminate, or payment of all remaining fees for the term.
- **Risk level:** High
- **Escalation:** Manager (Risk) approval.
- **Approved fallback text:** "Meridian may terminate this Agreement or any Statement of Work, in whole or in part, for convenience at any time by giving the Vendor not less than thirty (30) days' written notice. Meridian shall pay only the fees for Services properly performed up to the date of termination."

### TRM-02 Termination on regulatory direction

- **Standard position:** Meridian may terminate immediately, without liability, where a regulator directs or requires it, or where continuing would put Meridian in breach of law or regulation.
- **Acceptable fallback:** None. This rule has no fallback.
- **Unacceptable position:** No regulatory termination right, or regulatory termination triggers a termination fee or payment of remaining fees.
- **Risk level:** Critical
- **Escalation:** Manager (Legal) approval; Compliance must be informed.
- **Approved fallback text:** "Meridian may terminate this Agreement immediately by written notice, without liability, if any regulator directs or requests that Meridian do so, or if Meridian reasonably determines that continuing to receive the Services would cause it to breach any applicable law or regulatory requirement."

### TRM-03 Vendor may not walk away from a critical service

- **Standard position:** The vendor may terminate only for Meridian's material breach that remains uncured for at least sixty (60) days after notice, or for non-payment of undisputed fees. Any vendor termination for convenience requires at least twelve (12) months' notice.
- **Acceptable fallback:** Vendor termination for convenience on at least six (6) months' notice for services that are not critical.
- **Unacceptable position:** The vendor may terminate for convenience on less than six months' notice, or may suspend or terminate the services immediately for any breach.
- **Risk level:** Critical
- **Escalation:** Manager (Risk) approval; the business owner of the service must be consulted.
- **Approved fallback text:** "The Vendor may terminate this Agreement only: (a) if Meridian commits a material breach which remains unremedied sixty (60) days after written notice; or (b) for convenience, by giving Meridian not less than twelve (12) months' written notice."

### TRM-04 Exit assistance

- **Standard position:** On any termination or expiry, the vendor provides exit assistance for up to twelve (12) months at the existing rates, including data return, knowledge transfer and continued service during the transition.
- **Acceptable fallback:** Exit assistance for up to six (6) months, at rates agreed in advance.
- **Unacceptable position:** No exit assistance, or exit assistance only at the vendor's discretion or at rates set by the vendor at the time.
- **Risk level:** High
- **Escalation:** Manager (Risk) approval.
- **Approved fallback text:** "On expiry or termination for any reason, the Vendor shall, at Meridian's request and for up to twelve (12) months, continue to provide the Services and provide such assistance as Meridian reasonably requires to transfer the Services to Meridian or a replacement provider, at the rates in force immediately before termination."

### TRM-05 Termination for vendor insolvency or change of control

- **Standard position:** Meridian may terminate immediately if the vendor becomes insolvent or undergoes a change of control.
- **Acceptable fallback:** Termination on change of control within six months after Meridian is notified of it.
- **Unacceptable position:** No right to terminate for insolvency or change of control.
- **Risk level:** Medium
- **Escalation:** Analyst decides; inform the TPRM team.
- **Approved fallback text:** "Meridian may terminate this Agreement immediately by written notice if the Vendor becomes insolvent, or within six (6) months after being notified of a change of control of the Vendor."

## 4. Auto-renewal

**Clause type:** `auto_renewal`

Automatic renewal is acceptable for convenience, but it must never trap Meridian in a long commitment or allow prices to rise without negotiation.

### REN-01 Short renewal terms

- **Standard position:** Any automatic renewal is for successive periods of no more than twelve (12) months.
- **Acceptable fallback:** Renewal periods of up to twenty-four (24) months where Meridian keeps its termination for convenience right.
- **Unacceptable position:** Renewal periods longer than twenty-four months.
- **Risk level:** Medium
- **Escalation:** Analyst decides.
- **Approved fallback text:** "This Agreement shall renew automatically for successive periods of twelve (12) months unless either party gives notice of non-renewal in accordance with this clause."

### REN-02 Reasonable non-renewal notice window

- **Standard position:** Meridian may stop a renewal by written notice given at any time up to thirty (30) days before the end of the current term, and the vendor reminds Meridian of the renewal date at least sixty (60) days in advance.
- **Acceptable fallback:** A notice deadline of up to ninety (90) days before the end of the term, with the vendor's reminder.
- **Unacceptable position:** A notice deadline more than ninety days before the end of the term, a notice window open for only a short period, or no reminder where the deadline is longer than thirty days.
- **Risk level:** High
- **Escalation:** Manager (Risk) approval.
- **Approved fallback text:** "Meridian may prevent renewal by giving written notice at any time no later than thirty (30) days before the end of the then-current term. The Vendor shall notify Meridian in writing of the upcoming renewal date not less than sixty (60) days before it."

### REN-03 No automatic price increases on renewal

- **Standard position:** Fees stay fixed on renewal unless the parties agree otherwise in writing. Any agreed indexation is capped at the lower of CPI and five percent (5%).
- **Acceptable fallback:** An automatic increase capped at CPI plus two percent, with at least ninety days' notice.
- **Unacceptable position:** Automatic increases above five percent, increases "at the vendor's then-current list price", or increases without notice.
- **Risk level:** High
- **Escalation:** Manager (Risk) approval; Procurement must be consulted.
- **Approved fallback text:** "Fees for any renewal term shall remain as set out in this Agreement unless the parties agree otherwise in writing, provided that any increase shall not exceed the lower of the change in the Consumer Price Index over the preceding twelve (12) months and five percent (5%)."

### REN-04 No evergreen lock-in

- **Standard position:** Every renewal term can be ended by Meridian, and renewal never removes Meridian's termination rights.
- **Acceptable fallback:** None. This rule has no fallback.
- **Unacceptable position:** Renewal terms that are non-cancellable, renewal periods of thirty-six months or more, or renewal that occurs unless Meridian terminates for cause.
- **Risk level:** Critical
- **Escalation:** Manager (Risk) approval; Procurement must be consulted.
- **Approved fallback text:** "Nothing in this clause limits Meridian's right to terminate this Agreement in accordance with clause [termination], which applies equally during any renewal term."

### REN-05 Renewal subject to due diligence

- **Standard position:** Renewal of an agreement with a high or critical tier vendor is conditional on the vendor completing Meridian's periodic due diligence under the TPRM Policy.
- **Acceptable fallback:** The vendor must cooperate with due diligence during the renewal term, and Meridian may terminate if it is not completed.
- **Unacceptable position:** No obligation to cooperate with renewal due diligence.
- **Risk level:** Medium
- **Escalation:** Analyst decides; inform the TPRM team.
- **Approved fallback text:** "Before each renewal, the Vendor shall provide the information Meridian reasonably requests to complete its periodic third-party due diligence. Meridian may terminate without liability if the Vendor fails to do so."

## 5. Payment terms

**Clause type:** `payment_terms`

Payment terms protect Meridian's cash and its leverage. Meridian pays valid invoices on time, but keeps the right to dispute charges without losing the service.

### PAY-01 Payment within forty-five days

- **Standard position:** Meridian pays undisputed amounts within forty-five (45) days of receiving a valid invoice.
- **Acceptable fallback:** Payment within thirty (30) days.
- **Unacceptable position:** Payment in fewer than thirty days, payment on receipt, or payment before the services are delivered (other than PAY-05 limits).
- **Risk level:** Medium
- **Escalation:** Analyst decides; consult Accounts Payable for terms shorter than thirty days.
- **Approved fallback text:** "Meridian shall pay each undisputed, valid invoice within forty-five (45) days of receipt."

### PAY-02 Disputed amounts may be withheld without suspension

- **Standard position:** Meridian may withhold any amount it disputes in good faith while the dispute is resolved, and the vendor may not suspend services for non-payment of disputed amounts.
- **Acceptable fallback:** The vendor may suspend only for undisputed amounts more than sixty days overdue, after thirty days' written notice.
- **Unacceptable position:** The vendor may suspend services for any unpaid amount, including disputed amounts, or Meridian must pay disputed amounts before raising the dispute.
- **Risk level:** High
- **Escalation:** Manager (Risk) approval.
- **Approved fallback text:** "Meridian may withhold payment of any amount it disputes in good faith until the dispute is resolved. The Vendor shall not suspend or withhold the Services by reason of any disputed amount."

### PAY-03 Reasonable late payment interest

- **Standard position:** Interest on late undisputed amounts does not exceed the statutory rate, or one percent (1%) per month if there is none.
- **Acceptable fallback:** Interest up to one and a half percent (1.5%) per month.
- **Unacceptable position:** Interest above one and a half percent per month, or late fees charged on disputed amounts.
- **Risk level:** Medium
- **Escalation:** Analyst decides.
- **Approved fallback text:** "Undisputed amounts not paid when due shall bear simple interest at the rate of one percent (1%) per month from the due date until payment."

### PAY-04 Fees fixed for the initial term

- **Standard position:** Fees are fixed for the initial term. Any increase requires a written amendment signed by both parties.
- **Acceptable fallback:** One annual increase capped at the lower of CPI and five percent, with ninety days' notice.
- **Unacceptable position:** The vendor may change fees at any time or by notice alone.
- **Risk level:** High
- **Escalation:** Manager (Risk) approval; Procurement must be consulted.
- **Approved fallback text:** "The fees set out in this Agreement are fixed for the Initial Term and may be changed only by a written amendment signed by both parties."

### PAY-05 No large non-refundable prepayments

- **Standard position:** Fees are invoiced monthly or quarterly in arrears, or at most annually in advance with a pro-rata refund on termination.
- **Acceptable fallback:** Annual invoicing in advance with a refund on termination for the vendor's breach.
- **Unacceptable position:** Fees for the whole term, or more than one year, are payable in advance and are non-refundable in all circumstances, including termination for the vendor's breach.
- **Risk level:** Critical
- **Escalation:** Manager (Risk) approval; the Chief Financial Officer's delegate must be informed.
- **Approved fallback text:** "Fees shall be invoiced annually in advance. On any termination of this Agreement other than by the Vendor for Meridian's uncured material breach, the Vendor shall refund within thirty (30) days a pro-rata portion of any fees paid for the period after termination."

## 6. SLA and service credits

**Clause type:** `sla_service_credits`

Service levels turn the vendor's promises into measurable commitments. Service credits are a price adjustment, never Meridian's only remedy.

### SLA-01 Availability of at least 99.9% for critical services

- **Standard position:** Critical services are available at least 99.9% of each calendar month, measured by the vendor and reported monthly, excluding only pre-agreed maintenance windows.
- **Acceptable fallback:** 99.5% monthly availability for services that are not critical.
- **Unacceptable position:** No availability commitment, availability below 99.5%, or availability measured over a period longer than a month.
- **Risk level:** High
- **Escalation:** Manager (Risk) approval; the service owner must be consulted.
- **Approved fallback text:** "The Vendor shall ensure that the Services are Available at least 99.9% of the time in each calendar month, excluding scheduled maintenance agreed in advance with Meridian, and shall report actual Availability to Meridian monthly."

### SLA-02 Service credits are not the sole remedy

- **Standard position:** Service credits are a price adjustment and are without prejudice to Meridian's other rights and remedies, including termination and damages.
- **Acceptable fallback:** Service credits are the sole remedy for minor misses, but not for chronic failure (SLA-04) or for losses exceeding the credits.
- **Unacceptable position:** Service credits are Meridian's sole and exclusive remedy for any failure to meet the service levels.
- **Risk level:** High
- **Escalation:** Manager (Risk) approval.
- **Approved fallback text:** "Service Credits are a price adjustment reflecting the reduced value of the Services and are without prejudice to any other rights or remedies of Meridian, including the right to claim damages and to terminate this Agreement."

### SLA-03 Meaningful service credits

- **Standard position:** Each missed service level earns a credit of at least ten percent (10%) of the monthly fees, with a monthly cap of at least twenty-five percent (25%).
- **Acceptable fallback:** Credits of at least five percent per missed service level, capped at no less than fifteen percent.
- **Unacceptable position:** Credits below five percent, a cap below fifteen percent, or credits that must be claimed by Meridian within a short window.
- **Risk level:** Medium
- **Escalation:** Analyst decides.
- **Approved fallback text:** "For each Service Level not met in a month, the Vendor shall credit Meridian ten percent (10%) of the monthly fees, up to a maximum of twenty-five percent (25%) of the monthly fees, applied automatically to the next invoice."

### SLA-04 Termination for chronic failure

- **Standard position:** Meridian may terminate without liability if a service level is missed in three months in any rolling six-month period, or availability falls below 99% in any month.
- **Acceptable fallback:** Termination if a service level is missed in four months in any rolling twelve-month period.
- **Unacceptable position:** No termination right for repeated service level failures.
- **Risk level:** High
- **Escalation:** Manager (Risk) approval.
- **Approved fallback text:** "If the Vendor fails to meet any Service Level in three (3) months within any rolling six (6) month period, Meridian may terminate this Agreement or the affected Services immediately by written notice without liability."

### SLA-05 No unilateral changes to service levels

- **Standard position:** Service levels can be changed only by written agreement signed by both parties.
- **Acceptable fallback:** None. This rule has no fallback.
- **Unacceptable position:** The vendor may modify, reduce or withdraw service levels, or replace the SLA document, by notice or by publishing a new version.
- **Risk level:** Critical
- **Escalation:** Manager (Risk) approval; the service owner must be consulted.
- **Approved fallback text:** "The Service Levels may be amended only by a written agreement signed by authorised representatives of both parties. No policy, terms or document published by the Vendor shall amend the Service Levels."

## 7. Data protection

**Clause type:** `data_protection`

Customer data is the asset Meridian is most strictly accountable for. These rules apply to every vendor that processes personal data or confidential data on Meridian's behalf, and are detailed further in the InfoSec Standard.

### DPR-01 Breach notification within 24 hours

- **Standard position:** The vendor notifies Meridian without undue delay and in any event within twenty-four (24) hours of becoming aware of a personal data breach or security incident affecting Meridian data, and gives Meridian all information needed for its own regulatory notifications.
- **Acceptable fallback:** Notification within forty-eight (48) hours, with an initial alert within twenty-four hours.
- **Unacceptable position:** Notification later than forty-eight hours, notification "within a reasonable time", notification only when the vendor confirms the breach, or no notification obligation.
- **Risk level:** Critical
- **Escalation:** Manager (Legal) and Chief Information Security Officer approval.
- **Approved fallback text:** "The Vendor shall notify Meridian without undue delay, and in any event within twenty-four (24) hours, after becoming aware of any Personal Data Breach or security incident affecting Meridian Data, and shall provide all information Meridian reasonably requires to meet its own notification obligations."

### DPR-02 Processing only on Meridian's instructions

- **Standard position:** The vendor processes Meridian data only on Meridian's documented instructions and only to provide the services. The vendor does not use Meridian data for its own purposes, including product improvement, analytics, benchmarking or training machine learning models.
- **Acceptable fallback:** None. This rule has no fallback.
- **Unacceptable position:** The vendor may use Meridian data, in identifiable, aggregated or "de-identified" form, for its own purposes, including to improve its products or train models.
- **Risk level:** Critical
- **Escalation:** Manager (Legal) approval; the Data Protection Officer must be consulted.
- **Approved fallback text:** "The Vendor shall process Meridian Data only on Meridian's documented instructions and only to the extent necessary to provide the Services. The Vendor shall not use Meridian Data, in any form, for any other purpose, including to develop or improve its products or to train any machine learning model."

### DPR-03 Data stays in approved jurisdictions

- **Standard position:** Meridian data is stored and processed only in jurisdictions on the Approved Jurisdictions List, at locations disclosed to Meridian. Any other transfer needs Meridian's prior written consent and appropriate safeguards.
- **Acceptable fallback:** Remote support access from outside the approved jurisdictions, with no storage there, under transfer safeguards approved by the Data Protection Officer.
- **Unacceptable position:** The vendor may store or process Meridian data in any country where it or its subcontractors operate, or move data without notice.
- **Risk level:** High
- **Escalation:** Manager (Legal) approval; the Data Protection Officer must be consulted.
- **Approved fallback text:** "The Vendor shall store and process Meridian Data only in the locations listed in [schedule], all of which are within the Approved Jurisdictions, and shall not transfer Meridian Data to any other location without Meridian's prior written consent."

### DPR-04 Return and deletion on exit

- **Standard position:** On termination or on request, the vendor returns Meridian data in a usable format and then securely deletes all copies within thirty (30) days, and certifies the deletion in writing.
- **Acceptable fallback:** Deletion within ninety (90) days, with backups deleted in the normal backup cycle and protected until then.
- **Unacceptable position:** No deletion obligation, retention at the vendor's discretion, or deletion only after a period longer than ninety days.
- **Risk level:** High
- **Escalation:** Manager (Legal) approval.
- **Approved fallback text:** "On termination or expiry, or on Meridian's earlier request, the Vendor shall return all Meridian Data in a commonly used, machine-readable format and shall then securely delete all copies within thirty (30) days, and certify the deletion to Meridian in writing."

### DPR-05 Security measures meet the InfoSec Standard

- **Standard position:** The vendor maintains technical and organisational measures at least equal to the InfoSec Standard, including encryption of Meridian data in transit and at rest, access control and logging.
- **Acceptable fallback:** Measures equivalent to a current ISO/IEC 27001 certification covering the services, with a plan to close any gap against the InfoSec Standard within six months.
- **Unacceptable position:** Security measures described only as "commercially reasonable" or "industry standard", or the vendor may change them without notice in a way that reduces protection.
- **Risk level:** High
- **Escalation:** Manager (Risk) approval; the Chief Information Security Officer must be consulted.
- **Approved fallback text:** "The Vendor shall implement and maintain technical and organisational security measures no less protective than those set out in Meridian's Vendor Information Security and Data Protection Standard, including encryption of Meridian Data in transit and at rest, and shall not reduce the overall level of protection during the term."

## 8. Confidentiality

**Clause type:** `confidentiality`

Confidentiality clauses protect Meridian's business information and customer data beyond what data protection law alone requires.

### CNF-01 Confidentiality survives for at least five years

- **Standard position:** Confidentiality obligations last for the term and at least five (5) years after it, and indefinitely for customer data and trade secrets.
- **Acceptable fallback:** Three (3) years after termination, provided customer data and trade secrets remain protected indefinitely.
- **Unacceptable position:** Obligations end on termination or within less than three years, or the clause gives no indefinite protection for customer data.
- **Risk level:** High
- **Escalation:** Manager (Legal) approval.
- **Approved fallback text:** "The obligations in this clause shall continue during the term and for five (5) years after termination or expiry, save that they shall continue indefinitely in respect of customer data and trade secrets."

### CNF-02 Need-to-know disclosure only

- **Standard position:** Confidential information is disclosed only to employees, advisers and approved subcontractors who need to know it and are bound by obligations at least as protective.
- **Acceptable fallback:** Disclosure to affiliates on the same basis, with the vendor responsible for their compliance.
- **Unacceptable position:** Disclosure to any affiliate, contractor or third party without a need-to-know limit.
- **Risk level:** Medium
- **Escalation:** Analyst decides.
- **Approved fallback text:** "The Vendor shall disclose Meridian's Confidential Information only to those of its personnel and approved subcontractors who need to know it for the purposes of this Agreement and who are bound by written obligations of confidentiality no less protective than this clause."

### CNF-03 Free disclosure to regulators

- **Standard position:** Meridian may disclose the agreement and any information relating to it to its regulators, auditors and supervisors at any time, without notice to or consent from the vendor.
- **Acceptable fallback:** None. This rule has no fallback.
- **Unacceptable position:** Meridian must notify the vendor, obtain its consent or allow it to seek a protective order before disclosing to a regulator.
- **Risk level:** High
- **Escalation:** Manager (Legal) approval; Compliance must be consulted.
- **Approved fallback text:** "Nothing in this Agreement shall prevent Meridian from disclosing this Agreement or any information relating to it to any regulatory or supervisory authority, or to its auditors, at any time and without notice to the Vendor."

### CNF-04 No publicity without consent

- **Standard position:** The vendor may not use Meridian's name or logo, or refer to the relationship publicly, without Meridian's prior written consent.
- **Acceptable fallback:** The vendor may list Meridian as a customer in non-public tender responses.
- **Unacceptable position:** The vendor may use Meridian's name in marketing or customer lists without consent.
- **Risk level:** Medium
- **Escalation:** Analyst decides; inform Corporate Communications.
- **Approved fallback text:** "The Vendor shall not use Meridian's name, logo or trade marks, or publicise its relationship with Meridian, without Meridian's prior written consent."

### CNF-05 No residuals clause or secondary use

- **Standard position:** The vendor uses Meridian's confidential information only to perform the agreement.
- **Acceptable fallback:** None. This rule has no fallback.
- **Unacceptable position:** A "residuals" clause allowing the vendor to use information retained in the unaided memory of its staff, or any right to use or disclose Meridian's confidential information for other purposes or to third parties.
- **Risk level:** Critical
- **Escalation:** Manager (Legal) approval.
- **Approved fallback text:** "The Vendor shall use Meridian's Confidential Information solely for the purpose of performing its obligations under this Agreement. No right to use any Confidential Information retained in the memory of the Vendor's personnel is granted."

## 9. IP ownership

**Clause type:** `ip_ownership`

Meridian pays for deliverables built for it and must own them, and must never lose control of its own data or of anything derived from it.

### IPR-01 Meridian owns bespoke deliverables

- **Standard position:** All intellectual property in deliverables created specifically for Meridian vests in Meridian on creation, and the vendor assigns it to Meridian.
- **Acceptable fallback:** The vendor owns the deliverables but grants Meridian a perpetual, irrevocable, royalty-free, exclusive licence to use, modify and sublicense them for its business.
- **Unacceptable position:** The vendor owns the deliverables and grants only a non-exclusive or revocable licence, or a licence that ends on termination.
- **Risk level:** High
- **Escalation:** Manager (Legal) approval.
- **Approved fallback text:** "All Intellectual Property Rights in the Deliverables shall vest in Meridian on creation. The Vendor hereby assigns to Meridian, with full title guarantee, all such rights, and shall do all things reasonably required to perfect that assignment."

### IPR-02 Licence of vendor background IP

- **Standard position:** The vendor grants Meridian a perpetual, irrevocable, royalty-free licence to use any vendor background IP embedded in the deliverables, to the extent needed to use the deliverables.
- **Acceptable fallback:** The licence is limited to Meridian's internal business and its affiliates.
- **Unacceptable position:** The background IP licence ends on termination, so the deliverables cannot be used after exit.
- **Risk level:** Medium
- **Escalation:** Analyst decides; consult Legal if the deliverables are business-critical.
- **Approved fallback text:** "The Vendor grants Meridian and its affiliates a perpetual, irrevocable, royalty-free licence to use any Vendor Background IP incorporated in the Deliverables to the extent necessary to use and maintain the Deliverables."

### IPR-03 Meridian owns its data and derived data

- **Standard position:** Meridian owns all Meridian data and all data, analyses and outputs derived from it. The vendor receives only a limited licence to process Meridian data to provide the services.
- **Acceptable fallback:** None. This rule has no fallback.
- **Unacceptable position:** The vendor owns or receives rights to aggregated, anonymised, derived or usage data generated from Meridian data, or to outputs generated for Meridian.
- **Risk level:** Critical
- **Escalation:** Manager (Legal) approval; the Data Protection Officer must be consulted.
- **Approved fallback text:** "As between the parties, Meridian owns all Meridian Data and all data, reports and outputs derived from it. The Vendor acquires no right in Meridian Data other than a limited, non-transferable right to process it solely to provide the Services."

### IPR-04 Unrestricted internal use of outputs

- **Standard position:** Meridian may use, copy and modify outputs and reports from the services for any internal purpose, including sharing them with regulators and advisers.
- **Acceptable fallback:** Use restricted to Meridian and its affiliates, with sharing to regulators and advisers permitted.
- **Unacceptable position:** Outputs may be used only for a narrow stated purpose or only during the term.
- **Risk level:** Medium
- **Escalation:** Analyst decides.
- **Approved fallback text:** "Meridian may use, copy, modify and disclose any report or output produced by the Services for any purpose of its business, including disclosure to its regulators and professional advisers, during and after the term."

### IPR-05 No copyleft open source without approval

- **Standard position:** The vendor discloses all open-source components in the deliverables and does not include components under licences that would require Meridian to disclose or license its own code (copyleft) without Meridian's prior written approval.
- **Acceptable fallback:** Copyleft components only in tools that are not distributed or modified, listed in a schedule.
- **Unacceptable position:** The vendor may include any open-source software, including copyleft-licensed components, at its discretion and without disclosure.
- **Risk level:** High
- **Escalation:** Manager (Legal) approval; consult the Open Source Review Board.
- **Approved fallback text:** "The Vendor shall not incorporate into any Deliverable any open-source software licensed on terms that would require Meridian to disclose or license any of its own source code, without Meridian's prior written approval, and shall provide a complete list of open-source components with each Deliverable."

## 10. Subcontracting

**Clause type:** `subcontracting`

Meridian's outsourcing obligations follow the service down the supply chain. Meridian must know who performs material services and must keep the same rights against them.

### SUB-01 Consent to subcontract material services

- **Standard position:** The vendor may not subcontract any material part of the services without Meridian's prior written consent.
- **Acceptable fallback:** Subcontracting on thirty days' notice, with a right for Meridian to object on reasonable grounds and to terminate without liability if the vendor proceeds.
- **Unacceptable position:** The vendor may subcontract any part of the services freely, or with notice only after the event.
- **Risk level:** High
- **Escalation:** Manager (Risk) approval; inform the TPRM team.
- **Approved fallback text:** "The Vendor shall not subcontract the performance of any material part of the Services without the prior written consent of Meridian, which may be given subject to conditions."

### SUB-02 Vendor remains liable for subcontractors

- **Standard position:** The vendor remains fully responsible for the acts and omissions of its subcontractors as if they were its own.
- **Acceptable fallback:** None. This rule has no fallback.
- **Unacceptable position:** The vendor is not liable for subcontractors, or its liability for them is limited to passing on whatever it recovers from them.
- **Risk level:** Critical
- **Escalation:** Manager (Legal) approval.
- **Approved fallback text:** "The Vendor shall remain fully responsible for the performance of the Services and for all acts and omissions of its subcontractors as if they were the acts and omissions of the Vendor."

### SUB-03 Flow-down of key obligations

- **Standard position:** Every subcontractor is bound by written terms no less protective than the vendor's obligations on data protection, security, confidentiality, audit and business continuity.
- **Acceptable fallback:** Flow-down of data protection, security and confidentiality only, for subcontractors that do not handle Meridian data in identifiable form.
- **Unacceptable position:** No flow-down obligation, or flow-down only "where commercially practicable".
- **Risk level:** High
- **Escalation:** Manager (Risk) approval.
- **Approved fallback text:** "The Vendor shall ensure that each subcontractor is bound by written obligations no less protective of Meridian than those in this Agreement relating to data protection, information security, confidentiality, audit and business continuity."

### SUB-04 Subprocessor list and change notice

- **Standard position:** The vendor keeps an up-to-date list of subprocessors and gives at least thirty (30) days' notice of any new subprocessor, during which Meridian may object.
- **Acceptable fallback:** Fourteen (14) days' notice, with a right to object and terminate.
- **Unacceptable position:** No list, or changes notified only by updating a website without notice.
- **Risk level:** Medium
- **Escalation:** Analyst decides; inform the Data Protection Officer.
- **Approved fallback text:** "The Vendor shall maintain an up-to-date list of its subprocessors and shall give Meridian at least thirty (30) days' written notice before engaging any new subprocessor, during which Meridian may object on reasonable grounds."

### SUB-05 No offshoring of critical services without consent

- **Standard position:** No part of a critical service is performed from outside the Approved Jurisdictions without Meridian's prior written consent.
- **Acceptable fallback:** Follow-the-sun support from outside the Approved Jurisdictions, with no access to identifiable customer data.
- **Unacceptable position:** The vendor may move service delivery to any country or affiliate at its discretion.
- **Risk level:** High
- **Escalation:** Manager (Risk) approval; Compliance must be consulted.
- **Approved fallback text:** "The Vendor shall not perform, or permit any subcontractor to perform, any part of the Services from a location outside the Approved Jurisdictions without Meridian's prior written consent."

## 11. Audit rights

**Clause type:** `audit_rights`

Meridian must be able to verify that vendors do what they promise, and its regulators must have unrestricted access to outsourced activities.

### AUD-01 Meridian's audit right

- **Standard position:** Meridian and its internal or external auditors may audit the vendor's compliance, including on-site, on thirty (30) days' notice and at least once a year.
- **Acceptable fallback:** Audits on sixty (60) days' notice, with the vendor's independent assurance reports reviewed first to narrow the scope.
- **Unacceptable position:** No audit right, audit only by reviewing the vendor's summary reports, or audits limited to once every two or more years.
- **Risk level:** High
- **Escalation:** Manager (Risk) approval; Internal Audit must be consulted.
- **Approved fallback text:** "Meridian, its auditors and their representatives may, on thirty (30) days' written notice and no more than once in any twelve (12) month period (save as set out in clause [incident audit]), audit the Vendor's compliance with this Agreement, including by access to relevant premises, systems, records and personnel."

### AUD-02 Unrestricted regulator access

- **Standard position:** Meridian's regulators have full and unrestricted rights of access, inspection and audit of the vendor and its subcontractors, in relation to the services, at any time.
- **Acceptable fallback:** None. This rule has no fallback.
- **Unacceptable position:** Regulator access needs the vendor's consent, is limited in scope, frequency or notice, or is not extended to subcontractors.
- **Risk level:** Critical
- **Escalation:** Manager (Legal) approval; Compliance must be consulted.
- **Approved fallback text:** "The Vendor shall, and shall ensure that its subcontractors shall, grant any regulatory or supervisory authority of Meridian full and unrestricted access to premises, systems, data, records and personnel relating to the Services, and shall cooperate fully with any inspection or audit."

### AUD-03 Independent assurance reports

- **Standard position:** The vendor provides a current SOC 2 Type II report or ISO/IEC 27001 certificate covering the services every year, and a bridge letter where needed.
- **Acceptable fallback:** SOC 2 Type I or an equivalent independent report for the first year, then Type II.
- **Unacceptable position:** No independent assurance, or reports only at the vendor's discretion.
- **Risk level:** Medium
- **Escalation:** Analyst decides; inform the TPRM team.
- **Approved fallback text:** "The Vendor shall provide Meridian annually with a current SOC 2 Type II report, or an equivalent independent assurance report, covering the systems used to provide the Services."

### AUD-04 Audit after an incident

- **Standard position:** Meridian may audit at any time on five (5) business days' notice after a security incident, a material service failure or a regulatory request, in addition to the annual audit.
- **Acceptable fallback:** Incident audits on ten (10) business days' notice.
- **Unacceptable position:** No audits beyond the annual audit, or audits limited to remote review of documents even after an incident.
- **Risk level:** High
- **Escalation:** Manager (Risk) approval.
- **Approved fallback text:** "In addition, Meridian may carry out an audit on five (5) business days' notice following any security incident affecting Meridian Data, any material failure of the Services, or any request from a regulator."

### AUD-05 Audit costs

- **Standard position:** Each party bears its own audit costs, but the vendor pays if an audit reveals material non-compliance.
- **Acceptable fallback:** Meridian reimburses the vendor's reasonable, documented costs for audits beyond one a year.
- **Unacceptable position:** Meridian pays the vendor's costs for every audit at the vendor's rates, including audits that reveal non-compliance.
- **Risk level:** Medium
- **Escalation:** Analyst decides.
- **Approved fallback text:** "Each party shall bear its own costs of an audit, save that the Vendor shall reimburse Meridian's reasonable audit costs where the audit reveals a material breach of this Agreement."

## 12. Governing law

**Clause type:** `governing_law`

Disputes must be decided under a law Meridian understands, in courts it can reach, with enough time to discover and bring a claim.

### GOV-01 New York law and courts

- **Standard position:** The agreement is governed by the laws of the State of New York, and the courts in New York County have exclusive jurisdiction.
- **Acceptable fallback:** The law and courts of another jurisdiction on the Approved Jurisdictions List, such as Delaware or England and Wales.
- **Unacceptable position:** Law or courts outside the Approved Jurisdictions List, or split law and forum that Meridian has not approved.
- **Risk level:** High
- **Escalation:** Manager (Legal) approval.
- **Approved fallback text:** "This Agreement and any dispute arising out of it shall be governed by the laws of the State of New York, and the parties submit to the exclusive jurisdiction of the state and federal courts located in New York County, New York."

### GOV-02 No arbitration seated outside an approved jurisdiction

- **Standard position:** Disputes are decided by the courts under GOV-01.
- **Acceptable fallback:** Arbitration under recognised institutional rules seated in New York or London.
- **Unacceptable position:** Mandatory arbitration seated outside the Approved Jurisdictions List, or under rules chosen by the vendor at the time.
- **Risk level:** High
- **Escalation:** Manager (Legal) approval.
- **Approved fallback text:** "Any dispute shall be finally resolved by the courts identified in clause [governing law]. Nothing in this Agreement prevents either party from seeking urgent injunctive relief in any court of competent jurisdiction."

### GOV-03 Fixed governing law from the approved list

- **Standard position:** The governing law and forum are fixed in the agreement and are on the Approved Jurisdictions List.
- **Acceptable fallback:** None. This rule has no fallback.
- **Unacceptable position:** The governing law or forum is chosen by the vendor, can be changed by the vendor, or is the law of a jurisdiction not on the Approved Jurisdictions List.
- **Risk level:** Critical
- **Escalation:** Manager (Legal) approval; Compliance must be consulted.
- **Approved fallback text:** "The governing law and jurisdiction set out in this clause may be changed only by written agreement signed by both parties."

### GOV-04 Escalation before litigation

- **Standard position:** Disputes are escalated to senior management for good-faith negotiation for up to thirty (30) days before proceedings, without limiting urgent relief.
- **Acceptable fallback:** Mediation before proceedings, for up to sixty (60) days.
- **Unacceptable position:** A mandatory escalation or mediation process that prevents Meridian from seeking urgent relief, or that lasts longer than ninety days.
- **Risk level:** Medium
- **Escalation:** Analyst decides.
- **Approved fallback text:** "The parties shall attempt to resolve any dispute through good-faith negotiation between senior representatives for up to thirty (30) days before commencing proceedings, save that either party may seek urgent injunctive relief at any time."

### GOV-05 No shortened limitation period

- **Standard position:** Claims may be brought within the statutory limitation period.
- **Acceptable fallback:** A contractual limitation period of no less than two (2) years from when Meridian became aware of the claim.
- **Unacceptable position:** Claims must be brought within less than two years, or within a fixed period from the event regardless of when Meridian became aware of it.
- **Risk level:** High
- **Escalation:** Manager (Legal) approval.
- **Approved fallback text:** "Nothing in this Agreement shortens the period within which either party may bring a claim under applicable law."
