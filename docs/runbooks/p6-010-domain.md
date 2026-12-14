# P6-010: move the hosted development stack to fotosho.co

The product's public address is **https://fotosho.co** (owner decision, nabilazahraa, 13 December
2026). After the switch, sign-in, cookies, the Origin the web server sends the API and payment
return links all use fotosho.co. Pages still load at the generated Gen3 address,
https://marathon-photo-dev-web.amplify.app, but every sign-in and change made there is refused
(the web server and the API both expect fotosho.co); send people to fotosho.co.

Every AWS step below runs on a recorded `production_aws` decision naming it (nabilazahraa or
Shaheer Tariq). Run as an administrator of the development account, profile `marathon-dev`,
us-east-1. The guarded steps use the operator tool:

    cd infra/operations/p6-010
    AWS_PROFILE=marathon-dev uv run --project ../../../apps/api python domain_deploy.py ACTION

(With a `login` credential profile, export temporary credentials first:
`eval "$(aws configure export-credentials --profile marathon-dev --format env)"`.)

## Done before merge (13 December 2026)

- Route 53 public hosted zone `fotosho.co` (tags project=marathon-photo, env=dev); the registrar
  (Hostinger) points the domain at its four name servers (owner).
- `aws amplifygen3 domain add fotosho.co --env production --dns-type manual --app marathon-photo-dev-web`
  and its three records (ACM validation CNAME, `_amplify-challenge` TXT, apex A), created in the
  zone by the operator. `--dns-type route53` failed: the Amplify service role has no Route 53
  rights, and this task grants none.
- Mail hardening while the domain sends no mail: `v=spf1 -all`, `_dmarc` `p=reject` (strict
  alignment), null MX (`0 .`), CAA allowing only Amazon issuers. P6-011 replaced the apex SPF (Zoho only; SES's
  SPF is on `bounce.fotosho.co`) and the null MX for Zoho Mail, and kept DMARC `p=reject` with strict alignment (SES passes by DKIM) and CAA; see
  `p6-011-email-and-api-domain.md`.
- Cognito app client `Marathon Photo Staff Dashboard` (pool `us-east-1_EDbCcjuDb`, no stack owns
  it): `https://fotosho.co/auth/callback` added to the callback URLs and `https://fotosho.co/login`
  to the sign-out URLs, existing ones kept. Method, for any later change: describe into a file
  outside the repository, drop `ClientSecret`, `CreationDate`, `LastModifiedDate` and
  `ClientType`, append the URLs, `update-user-pool-client --cli-input-json`, describe again and
  diff: only `CallbackURLs`, `LogoutURLs` and `LastModifiedDate` may differ. Delete the files; never
  paste or commit the output (it contains the client secret).

## Before the switch (after merge; nothing breaks)

1. `aws amplifygen3 domain get fotosho.co --app marathon-photo-dev-web` shows the domain available
   and `https://fotosho.co/` answers 200.
2. `aws amplifygen3 domain add www.fotosho.co --redirect-to fotosho.co --dns-type manual ...` and the
   records it prints; wait until it is available.
3. Confirm the pipeline still sees one website alias: `list-aliases` for the production
   environment returns exactly one alias of type ENVIRONMENT (deploy.py `web_routes`). If not,
   stop: every pipeline run would refuse (`web_alias_binding`).
4. `domain_deploy.py upload-origin-plan`, then `upload-origin`: the Storage stack's `UploadOrigin`
   becomes `https://fotosho.co` (template unchanged, only the originals bucket's CORS changes; CloudFormation may also list
   the bucket policy as a dynamic re-evaluation of the bucket's Arn, which the tool accepts and
   checks).
   The bucket then allows browser part uploads from fotosho.co and the Gen3 address (a template
   literal), no longer from localhost:3000.
5. `domain_deploy.py plan` must answer `plan_ok` with `ApiService` and `ApiTask`.

Between merge and the switch the pipeline refuses any API change (`hosted_runtime_switch_pending`,
plan output `hostedRuntimeTemplate: previous_apply_with_operator_tool`); website-only runs work.
(Historical: since the branding cleanup pointer merged, the pipeline checks
`infra/operations/branding-cleanup/release`, which accepts only the P6-010 HostedRuntime
template; with HostedRuntime on P6-009 every run is refused, website-only included.)

## The switch

The web server sends `MARATHON_WEB_ORIGIN` as Origin and the API compares it with
`MARATHON_ALLOWED_ORIGIN`, so the two move together. From step 2 until step 4 finishes,
participant purchases, face actions and sign-in posts answer 403; keep the gap short.

1. Start Actions > deploy > Run workflow on the main tip and let it build until it waits at the
   `hosted-dev` approval gate.
2. `domain_deploy.py apply`. Only ApiTask (replaced) and ApiService change; the template is read
   back and the API service must finish its rollout on the new task definition.
3. `aws amplifygen3 var set MARATHON_WEB_ORIGIN https://fotosho.co --env production --app marathon-photo-dev-web`.
   This drifts the HostedWebSessions stack's Gen3App variable; any later update of that stack
   must pass `HostedOrigin=https://fotosho.co` explicitly (UsePreviousValue would restore the Gen3
   address and every change would answer 403). Main's CDK accepts the value, but the live stack
   runs the frozen P6-001 candidate template, whose pattern refuses it: see
   `p6-011-email-and-api-domain.md` (P6-012) before any update of that stack.
4. Approve the waiting run: its website step publishes a deployment that reads the new variable.

Merge nothing to main from step 1 until step 4 finishes: the waiting run then refuses
(`not_newest_main_use_allow_older`) and the 403 gap lasts until a new run is approved.

## After the switch

- `https://fotosho.co/` 200 and `http://fotosho.co/` redirects to https; staff sign in at fotosho.co
  and land back on it; a runner signs in with an emailed code, opens a gallery, applies a coupon,
  buys in test mode and returns to fotosho.co from checkout; a photographer uploads a photo.
- `https://www.fotosho.co/` redirects to `https://fotosho.co/`.

## Rollback

Start a manual deploy run first and let it wait at the gate, with `source_sha` set to the commit
the live API image was built from (deploy.py `plan` reports it as `liveApiSource`) and
`allow_older` on: its API is unchanged, so it is a website-only run, which the pipeline allows
while HostedRuntime runs the P6-009 template (a run of a newer main with API changes would
refuse before publishing the website). Then `domain_deploy.py rollback-plan` and `rollback`
(P6-009 template, same checks), set `MARATHON_WEB_ORIGIN` back to the Gen3 address and approve
the run. The
Cognito, Storage and DNS additions can stay. While HostedRuntime runs the P6-009 template the
pipeline refuses API changes; to stay on the Gen3 address for longer, point deploy.py `RELEASE`
back at P6-009 in a reviewed change.

**After the branding cleanup pointer merged** ([branding-cleanup.md](branding-cleanup.md)): the
pipeline accepts only the P6-010 HostedRuntime template, so with HostedRuntime back on P6-009
it refuses every run, website-only included (`base_template_hostedruntime`). A domain rollback
then needs deploy.py `RELEASE` pointed back at a release whose manifest accepts the P6-009
HostedRuntime (P6-010's does), in a reviewed PR, before any pipeline run; that release also
expects SecurityFoundation and Application on the P6-010 templates, so roll those back too
([branding-cleanup.md](branding-cleanup.md), Rollback) or prepare a release that combines them.
