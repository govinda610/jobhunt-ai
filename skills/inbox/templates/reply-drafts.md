# Reply drafts

Placeholders are `{{double braces}}`. Fill every one from the email, the master CV or `profile/voice.md`, never from
memory. Under 120 words each. One detail specific to this role. No "I am excited to" or "I would be a great fit".
The reply goes into the same thread (`--target thread:THREAD_ID`). Approval kind: `email_send`, or `follow_up` for the nudge.

## 1. Interested (recruiter asked whether you are open)

```
Hi {{recruiter_first_name}},

Thanks for reaching out about the {{role_title}} role at {{company}}. I am open to it. {{one_specific_detail_about_role_or_company}}.

My closest work is {{proof_point_from_master_cv}}, which matches {{must_have_from_the_posting}}.

Could you send the job description, the team size and the location or remote policy? My time zone is {{timezone}}.

{{sign_off}}
{{candidate_name}}
```

## 2. Offer two slots (scheduling)

```
Hi {{recruiter_first_name}},

Happy to talk. These work for me, all in {{candidate_timezone}}:

- {{weekday}} {{date}}, {{time}} {{candidate_tz_abbrev}} ({{recruiter_time_in_their_zone}} {{recruiter_tz_abbrev}})
- {{weekday}} {{date}}, {{time}} {{candidate_tz_abbrev}} ({{recruiter_time_in_their_zone}} {{recruiter_tz_abbrev}})

If none suits, tell me two windows in your time zone and I will fit around them.

{{sign_off}}
{{candidate_name}}
```

## 3. Confirm a slot

```
Hi {{recruiter_first_name}},

Confirmed: {{weekday}} {{date}}, {{time}} {{candidate_tz_abbrev}} ({{recruiter_time_in_their_zone}} {{recruiter_tz_abbrev}}).
I will join the video link you send. Please tell me the names of the panel so I can prepare.

{{sign_off}}
{{candidate_name}}
```

## 4. Assessment received (acknowledge, ask for time if needed)

```
Hi {{recruiter_first_name}},

Thanks, I have the assessment link ({{assessment_name}}) and the deadline of {{deadline}} {{deadline_tz}}.
{{only_if_needed: Could you confirm whether {{requested_extension}} is possible? I am {{reason_one_line}}.}}

{{sign_off}}
{{candidate_name}}
```

## 5. Rejection (short, gracious, keeps the door open)

```
Hi {{recruiter_first_name}},

Thank you for telling me, and for the time you spent with the team. I would welcome a chance to hear about other
roles at {{company}} if one comes up that fits {{proof_point_one_line}}.

{{sign_off}}
{{candidate_name}}
```

## 6. Follow-up (one only, same thread, day 7 for applications, day 3 for people)

```
Hi {{recruiter_first_name}},

Following up on the {{role_title}} application (req {{requisition_id}}, sent {{applied_date}}). If the role is still open,
I would like to know where it stands. If it is closed, no problem, please let me know.

{{sign_off}}
{{candidate_name}}
```
