# P6-011: login emails from login@fotosho.co, the Fotosho display name and api.fotosho.co

Owner decisions (nabilazahraa, 12-13 December 2026): runners' sign-in codes come from
`login@fotosho.co`, shown as "Fotosho"; the API is also reachable at `https://api.fotosho.co`.
Inboxes are Zoho Mail (free plan): `hello@`, `nabila@`, `shaheer@`; `login@` is an alias of `hello@`.

Everything below was done by an administrator (profile `marathon-dev`, us-east-1) outside the
release templates. Do not remove it; the stacks reference it by name.

## DNS (Route 53 zone fotosho.co)

| Name | Type | Purpose |
|---|---|---|
| `fotosho.co` | MX `10 mx.zoho.com`, `20 mx2.zoho.com`, `50 mx3.zoho.com` | Zoho inboxes |
| `fotosho.co` | TXT `v=spf1 include:zohomail.com ~all` and the Zoho verification TXT | One SPF string at the apex: merge any new sender into it |
| `zmail._domainkey` | TXT | Zoho DKIM |
| `_dmarc` | TXT `v=DMARC1; p=reject; adkim=s; aspf=s` | Zoho passes by DKIM and SPF, SES by DKIM |
| three `<token>._domainkey` | CNAME to `<token>.dkim.amazonses.com` | SES Easy DKIM (2048-bit) |
| `bounce` | MX `10 feedback-smtp.us-east-1.amazonses.com`, TXT `v=spf1 include:amazonses.com -all` | SES custom MAIL FROM |
| `fotosho.co` | CAA, Amazon issuers only | Certificates |
| `api` | A alias to the API Gateway regional domain | api.fotosho.co |

## SES

- Domain identity `fotosho.co`: DKIM 2048, MAIL FROM `bounce.fotosho.co` (reject on MX failure),
  default configuration set `marathon-photo-dev-login`, feedback forwarding off. Created by
  hand: the SES stack's new-domain mode failed (its execution role lacks `ses:TagResource`) and
  rolled back, so `MarathonPhotoDevSes` stays `IdentityMode=existing-email`.
- Email identity `login@fotosho.co` (verified through the Zoho alias). The API's policies name
  the sender's own identity ARN, so this identity must exist next to the domain one.
- The sender address is a NoEcho `SenderAddress` parameter in **three** stacks; change all three
  (UsePreviousTemplate, every other parameter UsePreviousValue), then force a new deployment of
  the API service so it reads the settings secret again:
  - `MarathonPhotoDevSecurityFoundation`: RuntimeBoundary (the permission boundary);
  - `MarathonPhotoDevApplication`: the DemoApi role policy;
  - `MarathonPhotoDevSes`: the `marathon-photo/dev/ses-settings` secret (and the unattached
    sending policy).
- Sandbox: only `SandboxRecipientAddress` (Application and SecurityFoundation) receives codes
  until production access is granted (requested 12 December 2026). After it is granted, SES
  stops checking recipients; the recipient statement can stay.
- Display name: the API sends `Fotosho <address>` (`email_sender.SENDER_DISPLAY_NAME`). IAM checks
  `ses:FromAddress`, the address alone, so no policy change.

## api.fotosho.co

ACM certificate `api.fotosho.co` (DNS-validated), API Gateway regional custom domain
`api.fotosho.co` (TLS 1.2) mapped to the HTTP API `avz7w6ob2i`, stage `$default`, and the Route 53
alias. The execute-api address keeps working, and the website still calls it: moving
`MARATHON_API_BASE_URL` (HostedWebSessions `ApiOrigin` pattern, deploy.py `API_URL`) is a later
reviewed change. Register `https://api.fotosho.co` with the payment provider when it is connected.
