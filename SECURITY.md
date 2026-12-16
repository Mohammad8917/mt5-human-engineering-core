# Security policy

## Reporting a vulnerability

Do not publish exploitable details in a public issue. Report suspected
vulnerabilities privately to the repository owner through GitHub's private
vulnerability reporting feature, if enabled for this repository.

Include the affected revision, impact, reproduction conditions, and any
available mitigation. Do not include credentials, account identifiers, or
live trading secrets.

## Safety-critical behavior

The application is intended to remain human-operated. Automated order
execution is prohibited by the project contract. Any change that could
initiate, modify, or close a trade must preserve explicit human confirmation
and must be covered by tests that prove the safety boundary.
