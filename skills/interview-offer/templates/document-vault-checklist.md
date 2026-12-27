# Document vault checklist

The vault is `vault/` in the workspace: mode 700, local only, never uploaded. Check it with `ls -la vault/`.
Tick an item only when the file is there and readable. Copies you share go to `out/<application>/` after redaction.

| Document | Needed for | Present | Notes |
|---|---|---|---|
| Degree certificates and marksheets (every degree) | Background verification, visa | [ ] | Originals or attested copies as the company asks |
| Government ID (passport; Aadhaar, PAN) | Background verification, visa, offer letter | [ ] | Mask Aadhaar and PAN in any shared copy |
| Offer letter from each employer | Background verification, joining | [ ] | Keep every letter, including ones you declined |
| Relieving letter from the last employer | Background verification, joining | [ ] | Ask the employer if it is missing; it takes days |
| Experience letters (every employer) | Background verification | [ ] | Same as above |
| Payslips, last three months | Background verification, mortgage, visa | [ ] | Current employer |
| Form 16 (latest two years) | Background verification, tax | [ ] | Issued by the employer after the financial year |
| UAN and PF statement | Background verification, PF transfer | [ ] | From the EPFO member portal, by the person |
| Bank account proof (cancelled cheque or statement) | Salary setup | [ ] | Name must match the offer letter |
| Passport-size photo | Joining, visa | [ ] | Check the size the company asks for |
| Visa and relocation documents | Relocation | [ ] | Only for roles abroad; the visa route decides the list |

## Before a share
1. Confirm the person approved sharing this exact document with this company.
2. Make a redacted copy in `out/<application>/` (Aadhaar and PAN masked). Never edit the original in `vault/`.
3. Propose it: `jh act propose --kind email_send --target app:APP_ID --summary "Send FILE to COMPANY" --why "REASON" --payload out/<application>/email.txt --json`.

## Reminders
- A week before a company names a date for documents: `pots wake --at "YYYY-MM-DD 09:00" --id docs-APP_ID --note "Documents due at COMPANY on DATE: list"`.
- Missing items are listed in the next debrief or offer message, never sent to the company as an apology.
