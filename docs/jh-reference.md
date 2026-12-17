# jh command reference (generated from --help; wave 2 adds scan, verify, score, source: see docs/P2-jh-spec.md)

## jh 
usage: jh [-h]
          {init,status,act,company,add,list,show,mark,label,app,contact,gig,due,comp,claims,pdfcheck} ...

JobHunt AI workspace CLI.

positional arguments:
  {init,status,act,company,add,list,show,mark,label,app,contact,gig,due,comp,claims,pdfcheck}
    act                 approvals ledger
    company             companies
    add                 add a job by URL
    list                jobs, best fit first
    show                one job, with its company and application
    mark                set a job's status
    label               label a job +1, -1 or 0
    app                 applications
    contact             people, referral paths and the LinkedIn import
    gig                 freelance pipeline: lead to invoice to payment
    due                 follow-ups, assessments, offers, proposals, invoices
    comp                India CTC to in-hand pay
    claims              check a draft's figures against the master CV
    pdfcheck            check a rendered PDF resume

options:
  -h, --help            show this help message and exit

## jh act
usage: jh act [-h] {propose,approve,reject,done,check,list,log} ...

positional arguments:
  {propose,approve,reject,done,check,list,log}

options:
  -h, --help            show this help message and exit

## jh company
usage: jh company [-h] {add,list,show,set} ...

positional arguments:
  {add,list,show,set}

options:
  -h, --help           show this help message and exit

## jh app
usage: jh app [-h] {new,stage,list,set} ...

positional arguments:
  {new,stage,list,set}

options:
  -h, --help            show this help message and exit

## jh contact
usage: jh contact [-h] {add,list,show,set,touch,path,import-linkedin} ...

positional arguments:
  {add,list,show,set,touch,path,import-linkedin}
    add                 add or update a contact
    set                 KEY=VALUE pairs
    touch               record that you contacted them now
    path                best people to reach for a job's company
    import-linkedin     LinkedIn Connections.csv

options:
  -h, --help            show this help message and exit

## jh gig
usage: jh gig [-h] {add,list,set,invoice,paid} ...

positional arguments:
  {add,list,set,invoice,paid}
    add                 add or update a gig by URL
    set                 KEY=VALUE pairs
    invoice             record the invoice; status becomes invoiced
    paid                mark paid now

options:
  -h, --help            show this help message and exit

## jh comp
usage: jh comp [-h] [--json] [--home PATH] [--fixed FIXED]
               [--variable VARIABLE] [--payout PAYOUT]
               [--joining-bonus JOINING_BONUS] [--retention RETENTION]
               [--esop-value ESOP_VALUE] [--esop-years ESOP_YEARS]
               [--esop-discount ESOP_DISCOUNT] [--basic-pct BASIC_PCT]
               [--epf {capped,full}] [--country COUNTRY] [--show-rules]
               [--write-rules]

options:
  -h, --help            show this help message and exit
  --json                print exactly one JSON object
  --home PATH           workspace directory (default: $JH_HOME)
  --fixed FIXED         annual fixed pay in INR, including employer PF and
                        gratuity
  --variable VARIABLE   target variable pay in INR
  --payout PAYOUT       expected payout fraction of variable, 0-1
  --joining-bonus JOINING_BONUS
  --retention RETENTION
  --esop-value ESOP_VALUE
  --esop-years ESOP_YEARS
  --esop-discount ESOP_DISCOUNT
  --basic-pct BASIC_PCT
                        basic as a fraction of fixed
  --epf {capped,full}
  --country COUNTRY
  --show-rules          print the tax rules in use
  --write-rules         write the default rules to pay/india_rules.toml

## jh claims
usage: jh claims [-h] [--json] [--home PATH] [--source PATH] file

positional arguments:
  file           the draft to check

options:
  -h, --help     show this help message and exit
  --json         print exactly one JSON object
  --home PATH    workspace directory (default: $JH_HOME)
  --source PATH  a source to check against (repeatable)

## jh pdfcheck
usage: jh pdfcheck [-h] [--json] [--home PATH] [--max-pages MAX_PAGES] pdf

positional arguments:
  pdf

options:
  -h, --help            show this help message and exit
  --json                print exactly one JSON object
  --home PATH           workspace directory (default: $JH_HOME)
  --max-pages MAX_PAGES

## jh due
usage: jh due [-h] [--json] [--home PATH] [--wake]

options:
  -h, --help   show this help message and exit
  --json       print exactly one JSON object
  --home PATH  workspace directory (default: $JH_HOME)
  --wake       wake the bot once if anything is due

## jh add
usage: jh add [-h] [--json] [--home PATH] [--title TITLE] [--company COMPANY]
              [--location LOCATION] [--country COUNTRY] [--remote {0,1}]
              [--comp-text COMP_TEXT] [--exp-text EXP_TEXT]
              [--posted-at POSTED_AT] [--description-file PATH]
              [--source SOURCE]
              url

positional arguments:
  url

options:
  -h, --help            show this help message and exit
  --json                print exactly one JSON object
  --home PATH           workspace directory (default: $JH_HOME)
  --title TITLE
  --company COMPANY
  --location LOCATION
  --country COUNTRY
  --remote {0,1}
  --comp-text COMP_TEXT
  --exp-text EXP_TEXT
  --posted-at POSTED_AT
  --description-file PATH
  --source SOURCE

## jh list
usage: jh list [-h] [--json] [--home PATH]
               [--status {new,shortlisted,skipped,applying,applied,archived}]
               [--min-fit MIN_FIT] [--company COMPANY]
               [--freshness {verified_open,unverified,likely_closed,closed}]
               [--limit LIMIT]

options:
  -h, --help            show this help message and exit
  --json                print exactly one JSON object
  --home PATH           workspace directory (default: $JH_HOME)
  --status {new,shortlisted,skipped,applying,applied,archived}
  --min-fit MIN_FIT
  --company COMPANY
  --freshness {verified_open,unverified,likely_closed,closed}
  --limit LIMIT

## jh mark
usage: jh mark [-h] [--json] [--home PATH]
               id {new,shortlisted,skipped,applying,applied,archived}

positional arguments:
  id
  {new,shortlisted,skipped,applying,applied,archived}

options:
  -h, --help            show this help message and exit
  --json                print exactly one JSON object
  --home PATH           workspace directory (default: $JH_HOME)

## jh label
usage: jh label [-h] [--json] [--home PATH] id {+1,-1,0}

positional arguments:
  id
  {+1,-1,0}

options:
  -h, --help   show this help message and exit
  --json       print exactly one JSON object
  --home PATH  workspace directory (default: $JH_HOME)

## jh show
usage: jh show [-h] [--json] [--home PATH] id

positional arguments:
  id

options:
  -h, --help   show this help message and exit
  --json       print exactly one JSON object
  --home PATH  workspace directory (default: $JH_HOME)
## jh contact add
usage: jh contact add [-h] [--json] [--home PATH] [--company COMPANY]
                      [--title TITLE] [--kind KIND] [--strength STRENGTH]
                      [--profile-url PROFILE_URL] [--email EMAIL]
                      [--can-refer CAN_REFER] [--notes-path NOTES_PATH]
                      name
positional arguments:
  name
options:
  -h, --help            show this help message and exit
  --json                print exactly one JSON object
  --home PATH           workspace directory (default: $JH_HOME)
  --company COMPANY
  --title TITLE
  --kind KIND
## jh contact path
usage: jh contact path [-h] [--json] [--home PATH] job_id
positional arguments:
  job_id
options:
  -h, --help   show this help message and exit
  --json       print exactly one JSON object
  --home PATH  workspace directory (default: $JH_HOME)
## jh contact import-linkedin
usage: jh contact import-linkedin [-h] [--json] [--home PATH] [--as-of DATE]
                                  CSV
positional arguments:
  CSV
options:
  -h, --help    show this help message and exit
  --json        print exactly one JSON object
  --home PATH   workspace directory (default: $JH_HOME)
  --as-of DATE  YYYY-MM-DD; default: the file's modification date
## jh company set
usage: jh company set [-h] [--json] [--home PATH]
                      name KEY=VALUE [KEY=VALUE ...]
positional arguments:
  name
  KEY=VALUE
options:
  -h, --help   show this help message and exit
  --json       print exactly one JSON object
  --home PATH  workspace directory (default: $JH_HOME)
## jh app stage
usage: jh app stage [-h] [--json] [--home PATH] [--note NOTE]
                    id
                    {preparing,applied,screening,assessment,interview,offer,accepted,rejected,withdrawn,ghosted}
positional arguments:
  id
  {preparing,applied,screening,assessment,interview,offer,accepted,rejected,withdrawn,ghosted}
options:
  -h, --help            show this help message and exit
  --json                print exactly one JSON object
  --home PATH           workspace directory (default: $JH_HOME)
  --note NOTE
## jh app set
usage: jh app set [-h] [--json] [--home PATH] id KEY=VALUE [KEY=VALUE ...]
positional arguments:
  id
  KEY=VALUE
options:
  -h, --help   show this help message and exit
  --json       print exactly one JSON object
  --home PATH  workspace directory (default: $JH_HOME)
## jh gig invoice
usage: jh gig invoice [-h] [--json] [--home PATH] --no NO --amount AMOUNT
                      --currency CURRENCY --due DATE
                      id
positional arguments:
  id
options:
  -h, --help           show this help message and exit
  --json               print exactly one JSON object
  --home PATH          workspace directory (default: $JH_HOME)
  --no NO
  --amount AMOUNT
  --currency CURRENCY
  --due DATE
## jh act propose
usage: jh act propose [-h] [--json] [--home PATH] --kind KIND --target TARGET
                      [--summary SUMMARY] [--payload PATH]
options:
  -h, --help         show this help message and exit
  --json             print exactly one JSON object
  --home PATH        workspace directory (default: $JH_HOME)
  --kind KIND
  --target TARGET
  --summary SUMMARY
  --payload PATH
