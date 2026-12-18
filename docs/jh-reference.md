# jh command reference (generated from --help)

## jh 
usage: jh [-h]
          {init,status,act,company,add,list,show,mark,label,app,contact,gig,due,comp,claims,pdfcheck,scan,verify,prune,score,source,alerts,import} ...

JobHunt AI workspace CLI.

positional arguments:
  {init,status,act,company,add,list,show,mark,label,app,contact,gig,due,comp,claims,pdfcheck,scan,verify,prune,score,source,alerts,import}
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
    scan                fetch the active sources; store and score new jobs
    verify              check that jobs are still open
    prune               delete jobs nobody needs
    score               score one job, or all unscored jobs
    source              job sources
    alerts              new job-alert emails from Gmail, as ws-format job text
    import              bring an export into the workspace

options:

## jh act
usage: jh act [-h] {propose,approve,reject,done,check,list,log} ...

positional arguments:
  {propose,approve,reject,done,check,list,log}

options:
  -h, --help            show this help message and exit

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

## jh act approve
usage: jh act approve [-h] [--json] [--home PATH] --by WHO id

positional arguments:
  id

options:
  -h, --help   show this help message and exit
  --json       print exactly one JSON object
  --home PATH  workspace directory (default: $JH_HOME)
  --by WHO

## jh company
usage: jh company [-h]
                  {add,list,show,set,link,unlink,group,suggest-groups} ...

positional arguments:
  {add,list,show,set,link,unlink,group,suggest-groups}
    link                make CHILD part of PARENT's group
    unlink              remove CHILD's parent
    group               the group root and every company in it
    suggest-groups      likely parent links; changes nothing

options:
  -h, --help            show this help message and exit

## jh company link
usage: jh company link [-h] [--json] [--home PATH] child parent

positional arguments:
  child
  parent

options:
  -h, --help   show this help message and exit
  --json       print exactly one JSON object
  --home PATH  workspace directory (default: $JH_HOME)

## jh company suggest-groups
usage: jh company suggest-groups [-h] [--json] [--home PATH] [--limit LIMIT]

options:
  -h, --help     show this help message and exit
  --json         print exactly one JSON object
  --home PATH    workspace directory (default: $JH_HOME)
  --limit LIMIT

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

## jh contact path
usage: jh contact path [-h] [--json] [--home PATH] job_id

positional arguments:
  job_id

options:
  -h, --help   show this help message and exit
  --json       print exactly one JSON object
  --home PATH  workspace directory (default: $JH_HOME)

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

## jh scan
usage: jh scan [-h] [--json] [--home PATH] [--source NAME] [--wake-if N]
               [--no-verify] [--dry-run]

options:
  -h, --help     show this help message and exit
  --json         print exactly one JSON object
  --home PATH    workspace directory (default: $JH_HOME)
  --source NAME  only this source
  --wake-if N    wake the bot once if N or more new jobs clear the bar
  --no-verify    do not check new jobs are still open
  --dry-run      count what would be found; write nothing

## jh verify
usage: jh verify [-h] [--json] [--home PATH] [--due] [--sample N] [--stale]
                 [--limit N]
                 [job_id]

positional arguments:
  job_id

options:
  -h, --help   show this help message and exit
  --json       print exactly one JSON object
  --home PATH  workspace directory (default: $JH_HOME)
  --due        jobs being acted on and not checked in a day
  --sample N   re-check N jobs marked open; exit 2 below a 0.9 open rate
  --stale      jobs still on the person's list, not checked in 72 hours
  --limit N    with --stale: at most N jobs (default 40)

## jh score
usage: jh score [-h] [--json] [--home PATH] [--unscored] [--all] [job_id]

positional arguments:
  job_id

options:
  -h, --help   show this help message and exit
  --json       print exactly one JSON object
  --home PATH  workspace directory (default: $JH_HOME)
  --unscored
  --all        rescore every job (after the preferences or synonyms change)

## jh prune
usage: jh prune [-h] [--json] [--home PATH] [--days DAYS] [--dry-run]

options:
  -h, --help   show this help message and exit
  --json       print exactly one JSON object
  --home PATH  workspace directory (default: $JH_HOME)
  --days DAYS  also delete jobs unseen for this many days (default 30)
  --dry-run    count what would be deleted; delete nothing

## jh source
usage: jh source [-h] {add,list,test,retire,health} ...

positional arguments:
  {add,list,test,retire,health}
    add                 add a source
    test                run one source; writes nothing
    retire              stop using a source
    health              judge every active source from its recorded state

options:
  -h, --help            show this help message and exit

## jh source add
usage: jh source add [-h] [--json] [--home PATH] --kind {ws,company,script}
                     [--args ARGS] [--company COMPANY] [--query QUERY]
                     [--command COMMAND] [--serves X [X ...]]
                     name

positional arguments:
  name

options:
  -h, --help            show this help message and exit
  --json                print exactly one JSON object
  --home PATH           workspace directory (default: $JH_HOME)
  --kind {ws,company,script}
  --args ARGS           ws kind: the arguments given to ws, e.g. 'jobs "ml
                        engineer" --days 3'
  --company COMPANY     company kind: the company name
  --query QUERY         company kind: the search inside that company
  --command COMMAND     script kind: a program that prints ws-format text
  --serves X [X ...]    what the source is for, e.g. India 'ML roles'

## jh source health
usage: jh source health [-h] [--json] [--home PATH] [--run]

options:
  -h, --help   show this help message and exit
  --json       print exactly one JSON object
  --home PATH  workspace directory (default: $JH_HOME)
  --run        run every active source now and record the outcome first

## jh alerts
usage: jh alerts [-h] [--json] [--home PATH] [--days DAYS] [--again]

options:
  -h, --help   show this help message and exit
  --json       print exactly one JSON object
  --home PATH  workspace directory (default: $JH_HOME)
  --days DAYS  mail from the last N days (default 3)
  --again      read every alert mail again; leaves the state alone

## jh import
usage: jh import [-h] {linkedin-archive} ...

positional arguments:
  {linkedin-archive}
    linkedin-archive  a LinkedIn data export folder

options:
  -h, --help          show this help message and exit

## jh import linkedin-archive
usage: jh import linkedin-archive [-h] [--json] [--home PATH] DIR

positional arguments:
  DIR

options:
  -h, --help   show this help message and exit
  --json       print exactly one JSON object
  --home PATH  workspace directory (default: $JH_HOME)
