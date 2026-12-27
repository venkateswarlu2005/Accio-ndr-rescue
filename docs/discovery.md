# Dellivery NDR rescue pilot — discovery

## Users and workflow

The primary users are the 40-person NDR desk in Gurugram, its lead, and Dellivery's last-mile operations head. Today the desk works from a spreadsheet and calls customers after a failed attempt. It reaches about 35% of customers, often after the shipment has entered the return process. Customers mainly reply in English, Hindi, Roman-script Hinglish, and Tamil. Operations staff need a shared queue, complete conversation history, shipment timeline, and a safe way to take over.

## Bottlenecks and business impact

Low contact reach and delayed calls leave little time to correct an address, agree on a delivery window, or switch COD to prepaid. Every RTO costs a brand about ₹150–₹200 in two-way freight; high RTO rates also put brand relationships at risk. A repeated reattempt can penalize a courier, so every write needs a stable idempotency key and reconciliation. The TMS can be slow, rate limited, or temporarily unavailable.

## Success metrics and targets

- Reach every NDR customer within 30 minutes of the failed attempt.
- Reduce pilot-brand RTO rate from 31% to below 24%.
- Reattempt success above 70%.
- Median resolution under 2 hours.
- AI cost below ₹10 per rescued shipment.

These are pilot targets, not achieved results. The dashboard distinguishes contact, resolution, and confirmed TMS rescue. Estimated freight avoidance uses ₹175 per confirmed rescue, the midpoint of the brief's range.

## Pilot scope

Poll paginated NDR events, contact in the customer's language, support reattempts, address correction, prepaid conversion, refusal/RTO, one reminder then human escalation, STOP opt-out, and operations takeover. Persist messages, outcomes, TMS operations, and timeline events. Use a 30 requests/minute per-key limiter, transient error retries, and idempotent write reconciliation.

## Non-scope

Refunds, discounts, free delivery, payment collection itself, courier dispatch optimization, customer marketing, and autonomous handling of unsupported cases. The MVP does not claim a production deployment or a live WhatsApp channel; its customer chat is a web demo.

## Assumptions

The live root documentation is authoritative. NDR responses expose an `events` array and `next_page`; the shipment object contains current status/timeline and customer/address data. Pincode responses expose a serviceability boolean. The service starts with authorized tenant keys supplied by the operator. Current local time for delivery constraints is Asia/Kolkata.

## Risks and mitigations

- **Lost TMS response / duplicate booking:** persist one operation and stable idempotency key; verify shipment state before any retry; leave unverified results uncertain for operator review.
- **PII exposure:** avoid sending phone/address fields to Groq and avoid logging message contents or identifiers. Restrict dashboard access at the deployment gateway.
- **Opt-out failure:** persist local opt-out immediately and block future outbound messages even when TMS is unavailable; surface the TMS operation for reconciliation.
- **Incorrect customer intent or incomplete address:** use deterministic validation, ask for missing fields, check pincode serviceability, and allow human takeover.
- **TMS schema variance:** adapt to documented route contracts and validate response shapes; run sandbox contract checks before pilot activation.
- **Unverified deployment window:** hosting credentials and a managed environment are not present in the repository; deploy with Docker Compose or a managed platform and monitor `/health` through 31 January.
