# Public Amazon RDS trust bundle

`rds-global-bundle.pem` was downloaded on 3 December 2026 from
https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem.
It contains public CA certificates, not application credentials.

`rds-global-bundle.sha256` pins the exact reviewed bytes. The worker builder
refuses a mismatch. Updating this trust bundle requires updating and reviewing
both files, followed by TLS and artifact verification; do not fetch an
unversioned replacement during application startup.
