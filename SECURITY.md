# Reporting a security problem

A lesson never needs a private key or a funded account. Public endpoints are
for reads only. Every state change belongs on a local fork with accounts
supplied by the fork tool.

**If you find a committed secret**, treat it as exposed. Note the commit and
file path. Leave the value out of reports, screenshots and logs, and do not
try it. If you own the credential, revoke or rotate it at the issuer. If it
is a wallet key, treat the accounts it controls as compromised and retire the
key. Deleting the file leaves earlier copies in Git history.

**If a lesson could send a live transaction**, stop before running the
affected command. Note the file and line, the network it selects and what
the code would send. A code reference is enough to report the problem.

Send those details to the maintainers through GitHub's private vulnerability
reporting form. Keep incident details out of public issues and pull requests.
[Report a vulnerability](https://github.com/R1cK-ChaN/onchain-arb/security/advisories/new).

If the form is unavailable, ask a maintainer to enable private vulnerability
reporting. A public request can say simply “Please enable private vulnerability
reporting.” Share the details once the private channel is available.
[GitHub's private reporting guide](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately).
