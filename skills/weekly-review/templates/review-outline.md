# Weekly review: week {{iso_week}}, {{date}}

One page. Numbers come only from `out/weekly/{{date}}.txt`. Write "too few to judge" where a group has fewer than five
sent applications. The top three lines are what the person reads on the phone.

## 1. Decision first (three lines)
- {{most_important_finding_with_number}}
- {{second_finding}}
- {{decision_needed_from_the_person}}

## 2. Funnel (block 1 and 2)
| Stage | Now | Ever reached this stage |
|---|---|---|
| applied | {{n}} | {{n}} |
| screening | {{n}} | {{n}} |
| assessment | {{n}} | {{n}} |
| interview | {{n}} | {{n}} |
| offer | {{n}} | {{n}} |
| rejected / ghosted | {{n}} | {{n}} |

## 3. Replies (block 3)
- By channel: {{channel_rates_with_sent_counts}}
- By resume variant: {{variant_rates_with_sent_counts_or_too_few}}
- By first source: {{source_rates_with_sent_counts_or_too_few}}

## 4. Pay (block 4)
- {{family}}, {{basis}}, {{currency}}: median {{median}} (n={{n}}, last 90 days), previous period {{median_prev}} (n={{n_prev}}).
- Sources of the figures: {{list_of_sources}}. Only same-basis comparisons are shown.

## 5. Sources (block 5)
- {{source_name}}: last run found {{found}}, kept {{kept}} ({{yield}}). {{last_error_if_any}}
- Health of the sampled jobs: {{open_rate_from_last_sample_or_none}}.

## 6. Companies to add (block 8), three to five
1. {{company}}: {{jobs_above_bar}} jobs above the bar, {{employer_type}}. Why: {{one_reason}}.
2. {{company}}: ...

## 7. Career layer (block 9)
- The weakest part of fit across jobs not being pursued: {{part}} ({{avg_points}} of {{max}}).
- Proposed artifact: {{public_artifact}}. Unlocks: {{target_roles}}. Ask: {{yes_or_no}}.

## 8. Proposed changes
The app shows the first two on the person's week (`#/week`) with Yes and No buttons; the answer comes in the chat. One line each, in plain
words, a question they can answer with yes or no, then the numbers. None is fine.
1. {{question_ending_with_a_question_mark}}? Why: {{numbers_in_plain_words}}

## 9. Approvals and freelance (blocks 10 and 11)
- Waiting for a tap: {{count}}. Expired without a tap: {{count}}.
- Gigs: {{pipeline_counts}}. Realised rate: {{rate_per_hour}}. Overdue invoices: {{list_or_none}}.
