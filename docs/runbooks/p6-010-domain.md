# P6-010: move the hosted development stack to fotosho.co

The product's public address is **https://fotosho.co** (owner decision, nabilazahraa, 13 December
2026). The generated Gen3 address, https://marathon-photo-dev-web.amplify.app, keeps serving the
same website; after the switch sign-in, cookies and payment return links use fotosho.co.

Each AWS step below is part of the deployment the owner approved for this task (`production_aws`).
Run them as an administrator of the development account (profile `marathon-dev`, us-east-1).

## Already done (13 December 2026)

- Route 53 public hosted zone `fotosho.co` (tags project=marathon-photo, env=dev).
- The registrar (Hostinger) points the domain at the zone's four Route 53 name servers (owner).
- `aws amplifygen3 domain add fotosho.co --env production --dns-type manual --app marathon-photo-dev-web`,
  and its three records (ACM validation CNAME, `_amplify-challenge` TXT, apex A) created in the zone
  by the operator. `--dns-type route53` failed: the Amplify service role has no Route 53 rights,
  and this task does not grant any.

## Before the switch (additive, nothing breaks)

1. Wait until `aws amplifygen3 domain get fotosho.co --app marathon-photo-dev-web` shows the domain
   available and `https://fotosho.co/` answers 200.
2. Add `www.fotosho.co` as a 301 redirect to `fotosho.co`
   (`aws amplifygen3 domain add www.fotosho.co --redirect-to fotosho.co --dns-type manual ...`)
   and create the records it prints.
3. Cognito app client `MarathonPhotoStaffDashboard` (pool `us-east-1_EDbCcjuDb`, not managed by a
   stack): add `https://fotosho.co/auth/callback` to the callback URLs and `https://fotosho.co/login`
   to the sign-out URLs, keeping the existing ones. `update-user-pool-client` replaces every
   field it is given and resets the ones it is not: pass the full current configuration.
4. Storage stack: set `UploadOrigin` to `https://fotosho.co` (template unchanged, every other
   parameter UsePreviousValue). The originals bucket then allows browser part uploads from
   fotosho.co and the Gen3 address (a template literal); it no longer allows localhost:3000.
5. Confirm the deploy pipeline still sees one website alias: `list-aliases` for the production
   environment returns exactly one alias of type ENVIRONMENT (deploy.py `web_routes`).

## The switch

The web server sends `MARATHON_WEB_ORIGIN` as Origin and the API compares it with
`MARATHON_ALLOWED_ORIGIN`, so the two move together. Between steps 1 and 3 participant purchases,
face actions and sign-in posts answer 403; keep the gap short.

1. `uv run --project apps/api python infra/operations/p6-010/domain_deploy.py plan`, then `apply`.
   Only ApiTask (replaced) and ApiService change; the template is read back.
2. `aws amplifygen3 var set MARATHON_WEB_ORIGIN https://fotosho.co --env production --app marathon-photo-dev-web`
   (this drifts the HostedWebSessions stack's Gen3App variable; its CDK now allows the value as
   `HostedOrigin`, so a later stack update with `HostedOrigin=https://fotosho.co` matches it).
3. Approve the `deploy` run of main in the `hosted-dev` environment: its website step publishes a
   deployment that reads the new variable.

## After the switch

- `https://fotosho.co/` 200; staff sign in at fotosho.co and land back on it; a runner signs in
  with an emailed code, opens a gallery, applies a coupon and buys in test mode, and returns to
  fotosho.co from checkout; a photographer uploads a photo from fotosho.co.
- `https://www.fotosho.co/` redirects to `https://fotosho.co/`.

## Rollback

Apply the P6-009 HostedRuntime template the same way (UsePreviousValue, template from
`infra/operations/p6-009/release`), set `MARATHON_WEB_ORIGIN` back to the Gen3 address and
republish the website. The Cognito, Storage and DNS additions can stay. The pipeline accepts a
HostedRuntime on the P6-009 template, but its next API change set would send the P6-010 one
again: point deploy.py `RELEASE` back at P6-009 in the same change.
