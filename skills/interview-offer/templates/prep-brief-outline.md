# Prep brief: round {{round_number}}, {{company}}, {{role_title}}

One page. Save as `out/{{application_id}}/prep-round-{{round_number}}.md`. Fill from the card, the posting and the
stories file only. Anything reported by others is labelled "reported" with its source and date.

## 1. The round
- Date and time: {{date}} {{time}} {{candidate_tz}} ({{their_tz}})
- Format and length: {{format}} ({{minutes}} min). Video link or venue: {{link_or_venue}}
- Interviewers (name, title, from `jh contact list`): {{interviewer_1}}, {{interviewer_2}}
- Who decides next: {{next_step_owner}} (from the card or the recruiter's email)

## 2. What the company does (two lines from the card)
{{company_one_liner}}
{{recent_news_or_stage_line_with_date}}

## 3. What the role needs, and our evidence
Take the first three must-haves from the posting. For each: the evidence from the master CV, in one line.
| Must-have | Our evidence (master CV) | Gap to name |
|---|---|---|
| {{must_have_1}} | {{evidence_1}} | {{gap_or_none}} |
| {{must_have_2}} | {{evidence_2}} | {{gap_or_none}} |
| {{must_have_3}} | {{evidence_3}} | {{gap_or_none}} |

## 4. Likely questions (reported, not certain)
Six at most. Each: the question, who reported it and when (from `ws jobs --interviews`), and the story to answer with.
1. {{reported_question_1}} (reported {{source}}, {{date}}). Story: {{story_id}}
2. {{reported_question_2}} (reported {{source}}, {{date}}). Story: {{story_id}}

## 5. Stories to use (from `profile/stories.md`)
- {{story_id}}: {{situation_in_one_line}}. Result: {{metric_exactly_as_in_master_cv}}.
- {{story_id}}: {{situation_in_one_line}}. Result: {{metric_exactly_as_in_master_cv}}.

## 6. Three things to say about you
1. {{point_1}}
2. {{point_2}}
3. {{point_3}}

## 7. Three questions to ask them
1. {{question_about_the_team}}
2. {{question_about_success_in_first_90_days}}
3. {{question_about_next_steps_and_timing}}

## 8. Checklist
- [ ] Link or venue tested; time zone confirmed in writing
- [ ] Panel names known; resume copy (`out/.../resume.pdf`) to hand
- [ ] Pay question answer agreed with the person before the round (`profile/answers.toml`)
