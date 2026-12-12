# P6-011: login emails from the fotosho.co sender, the Fotosho display name and api.fotosho.co

Owner decisions (nabilazahraa, 12-13 December 2026): runners' sign-in codes come from an address on
`fotosho.co`, shown as "Fotosho"; the API is also reachable at `https://api.fotosho.co`. Staff
inboxes are on Zoho Mail (free plan); the sender is an alias of a staff inbox so replies land there.
As in `p4-006-ses.md`, the sender address itself is never written in source, records or evidence:
it is held in the `marathon-photo/dev/ses-settings` secret and the stacks' NoEcho `SenderAddress`
parameters.

Everything below was done by an administrator (profile `marathon-dev`, us-east-1) outside the
release templates. Do not remove it; the stacks reference it by name.

## DNS (Route 53 zone fotosho.co)

| Name | Type | Purpose |
|---|---|---|
| `fotosho.co` | MX `10 mx.zoho.com`, `20 mx2.zoho.com`, `50 mx3.zoho.com` | Zoho inboxes (replace P6-010's null MX) |
| `fotosho.co` | TXT `v=spf1 include:zohomail.com ~all` and the Zoho verification TXT | One SPF string at the apex: merge any new sender into it |
| `zmail._domainkey` | TXT | Zoho DKIM |
| `_dmarc` | TXT `v=DMARC1; p=reject; adkim=s; aspf=s` | Zoho passes by DKIM and SPF; SES passes by DKIM only (`aspf=s` cannot align with the `bounce` MAIL FROM) |
| three `<token>._domainkey` | CNAME to `<token>.dkim.amazonses.com` | SES Easy DKIM (2048-bit, `d=fotosho.co`) |
| `bounce` | MX `10 feedback-smtp.us-east-1.amazonses.com`, TXT `v=spf1 include:amazonses.com -all` | SES custom MAIL FROM |
| `fotosho.co` | CAA, Amazon issuers only | Certificates |
| `api` | A alias to the API Gateway regional domain | api.fotosho.co |

## SES

- Domain identity `fotosho.co`: DKIM 2048, MAIL FROM `bounce.fotosho.co` (reject on MX failure),
  default configuration set `marathon-photo-dev-login`, feedback forwarding off. Created by
  hand: the SES stack's new-domain mode failed (its execution role lacks `ses:TagResource`) and
  rolled back, so `MarathonPhotoDevSes` stays `IdentityMode=existing-email`.
- Email identity for the sender address, verified through the Zoho alias. The API's policies name
  the sender's own identity ARN, so this identity must exist next to the domain one. It has no
  MAIL FROM of its own and inherits `bounce.fotosho.co` from the domain identity.
- The sender address is a NoEcho `SenderAddress` parameter in **three** stacks; change all three
  (UsePreviousTemplate, every other parameter UsePreviousValue), then force a new deployment of
  the API service so it reads the settings secret again:
  - `MarathonPhotoDevSecurityFoundation`: RuntimeBoundary (the permission boundary);
  - `MarathonPhotoDevApplication`: the DemoApi role policy;
  - `MarathonPhotoDevSes`: the `marathon-photo/dev/ses-settings` secret (and the unattached
    sending policy).
  Missing the RuntimeBoundary on 12 December stopped all codes for about seven minutes: the
  boundary's explicit deny of other senders wins over the role policy.
- Sandbox: only `SandboxRecipientAddress` (Application and SecurityFoundation) receives codes
  until production access is granted (requested 12 December 2026). After it is granted, SES
  stops checking recipients: any roster email can receive codes, and the OTP abuse controls
  are the only limit on sends. The recipient statement can stay.
- Display name: the API sends `Fotosho <address>` (`email_sender.SENDER_DISPLAY_NAME`). IAM checks
  `ses:FromAddress`, the address alone (the display name is the separate key
  `ses:FromDisplayName`, which no policy uses), so no policy change.

### After deploying the display name

Request a code to the sandbox recipient. Pass: the code arrives, the sender shows as "Fotosho",
and the message headers show `dkim=pass header.d=fotosho.co` and `dmarc=pass`. If no code arrives,
check the log group for "participant sign-in code delivery failed" and roll back by redeploying the
previous API image (deploy workflow, `source_sha` of the previous main commit, `allow_older`).

## api.fotosho.co

ACM certificate `api.fotosho.co` (DNS-validated), API Gateway regional custom domain
`api.fotosho.co` (TLS 1.2) mapped to the HTTP API `avz7w6ob2i`, stage `$default`, and the Route 53
alias. The execute-api address keeps working, and the website still calls it. Moving
`MARATHON_API_BASE_URL` (HostedWebSessions `ApiOrigin` pattern, deploy.py `API_URL`) is a later
reviewed change; recheck the cookie scope and SameSite reasoning then, because `api.fotosho.co`
is same-site with the website. Register `https://api.fotosho.co` with the payment provider when it
is connected.
