# Negotiation and exit: script outline

Every message here is drafted in voice, checked by a reviewer child, passed through `jh claims` if it has figures, and
sent only after approval (`negotiate` for pay, `email_send` for logistics and letters, never auto).
The person decides what to accept. This outline only sets out what to ask for and in what order.

## 0. Before you write anything
- The offer in writing: fixed, variable and payout basis, joining bonus, ESOP, notice, start date, expiry.
- `jh comp` output for the offer (India only) and `pay/observations.jsonl` for the role, city and level, with sources.
- Real alternatives only: another written offer or process with a number on paper. Never an invented one.
- The person's walk-away number and what they would trade (start date, title, remote days, joining bonus).

## 1. Thank and confirm interest (one or two sentences)
"Thank you, I am glad the team wants me. I am keen to make this work and I want to get the package right before I decide."

## 2. Ask for the band before you counter
"What is the range for this role at this level?" If they name it, the counter goes inside it.
If they will not, use the band from `pay/observations.jsonl` and the search result, and say which.

## 3. Counter with one number and its reason
"Based on {{reason_one_line: the role's scope, a real alternative, the band}}, I would like {{figure}} {{basis}}."
State the basis (CTC, fixed, in-hand). Never let them compare two bases.

## 4. Where a fixed-pay move is unlikely (common outside band in GCC)
Ask for the levers that usually move:
- Joining bonus, sized to cover the notice buyout at the current employer.
- Start date or a notice-period waiver.
- Variable payout floor for the first year.
- Level or title, if the scope matches.
- Relocation support, if relevant.

## 5. "What is your current CTC?"
The person decides in advance whether to answer, and what to say. Answers live in `profile/answers.toml`. If the answer
is not there, ask the person; do not guess. A line that works without a figure: "I would rather we agree on the role's value. What is the package for this level?"

## 6. Get it in writing, with a date
"Could you send the revised offer by {{date}}? I want to decide by {{decision_date}}." Ask for the revised offer in writing before you accept anything.

## 7. Extension request (only if the person wants one)
"I am still in {{process_name}} with another company and want to make a fair decision. Could the expiry move to {{date}}?"
Never name the other company's pay.

## Exit: resignation letter (send only after a written offer is accepted by the person)
```
Subject: Resignation, {{candidate_name}}

Dear {{manager_first_name}},

Please accept this as formal notice of my resignation from {{role_title}}. My last working day will be {{last_day}}, which completes my {{notice_period}} notice.

Thank you for {{one_specific_thing_learned_or_supported}}. I will hand over {{handover_items}} before I leave and I am glad to help with the transition.

Regards,
{{candidate_name}}
```

## Exit: notice buyout conversation (with the new employer)
1. "I have a notice period of {{notice_period}} with my current employer. A buyout would cost {{buyout_amount}}. Could the joining bonus cover it?"
2. Ask for the buyout figure in writing from the current employer before agreeing to anything.
3. If the counter-offer comes from the current employer: record it, tell the person, do not reply until they decide.
