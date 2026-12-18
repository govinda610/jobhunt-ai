# Question map: form question -> answers.toml key -> field type

Match the question text (lower case, keywords or a regex) to one row. The first matching row wins. Check the field type
on the form before filling: a select takes one of its listed options, never free text.

| Question matches | answers.toml key | Field type | Notes |
|---|---|---|---|
| authorized to work, legally authorised, right to work | work_authorisation | yes/no or select | Already allowed to work there. Not the same as sponsorship. |
| sponsorship, visa sponsorship, require visa | sponsorship_needed | yes/no | Needs sponsorship now or later. |
| relocat | relocation | yes/no or select | |
| notice period, how soon can you join, availability | notice_period | text or number | Give days, not a date. |
| current ctc, current salary, current pay | current_pay_script | text or number | Use the script; a figure only if the script has one. |
| expected ctc, expected salary, salary expectation | expected_pay_script | text or number | Same rule as current pay. |
| gender, race, ethnicity, veteran, disability | self_identification | select | Only if the person wrote it in answers.toml. Otherwise ask. |

Rules:
- An empty value is unanswered: ask the person once, then save the answer under a new snake_case key in `answers.toml`.
- A compulsory question is asked, never skipped: a blank required field fails the submit.
- Numbers: the figure the person's script gives, in the field's unit (per year, in the posting's currency). Never convert.
- Years of experience: from the dates in `master_cv.md` only. If they can't give it, ask.
- A question that matches no row is asked, never guessed.
