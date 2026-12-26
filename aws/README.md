# AWS: Latido's emails

`latido-mail.yaml` is a CloudFormation template with everything Latido's emails need in Hriday's AWS account, in
`us-east-1`:

- **SES sending domain** (`SendingDomain`): Easy DKIM with 2048-bit keys, a custom MAIL FROM domain
  (`bounce.<domain>`), email feedback forwarding off, and the configuration set below as its default.
- **Configuration set** `latido`: the account's suppression list for bounces and complaints, reputation metrics, and
  bounce and complaint events published to the SNS topic `latido-mail-events`. No open or click tracking.
- **Reader list**: the DynamoDB table `latido-readers` (on demand, point-in-time recovery, kept if the stack is
  deleted), keyed by a random `id`, with an index on `email` and a time to live on `expires` (unconfirmed sign-ups and
  the daily counters disappear on their own).
- **Reader API**: the Lambda function `latido-readers` (Python 3.12, arm64) behind a public function URL that only the
  site's origin may call from a browser, subscribed to the SNS topic. Its code is `chilelatido/mail/readers.py`; the
  template holds a placeholder that answers 503 until the `mail-api` workflow uploads the real code. Logs kept 90 days.
- **GitHub role** `latido-github`: assumed by workflows on the `main` branch of `hridaykarnani/Latido` through
  GitHub's OIDC provider (created by the template unless `CreateGitHubProvider=no`). It may send email from the
  account's identities through the configuration set, read the quota, read the reader list and mark who got an issue,
  and update the reader API's code. No AWS keys are stored anywhere.
- **Test address** (optional `TestAddress`): an email identity, so SES sends to it while the account is in the
  sandbox. The reader API marks it as a tester when it confirms (the sending step's `test` mode).

## Deploy (once)

In the AWS console, region N. Virginia (us-east-1), open CloudShell and run:

```bash
git clone --depth 1 https://github.com/hridaykarnani/Latido.git
aws cloudformation deploy --region us-east-1 --stack-name latido-mail \
  --template-file Latido/aws/latido-mail.yaml --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides Domain=latido.hridaykarnani.com ReplyTo=hridaykarnani@gmail.com \
    TestAddress=hridaykarnani@gmail.com
aws cloudformation describe-stacks --region us-east-1 --stack-name latido-mail \
  --query "Stacks[0].Outputs[].[OutputKey,OutputValue]" --output text
```

The outputs are the six DNS records to add for the sending domain (`DnsRecord1` to `DnsRecord6`: three DKIM CNAMEs,
the MAIL FROM MX and SPF TXT, and a DMARC TXT) and one line for Claude (`ForClaude`), which goes into
`registry/mail.json`. Nothing in them is secret.

To change a parameter later, run the same `deploy` with the new value: CloudFormation changes only what differs.

## After the stack exists

1. `registry/mail.json` gets the `ForClaude` values (`region`, `api`, `role`, `domain`, `from`, `reply_to`). The
   `mail-api` workflow then deploys the reader API's code and checks that `<api>health` answers.
2. The site builds `correo/confirmar/`, `correo/preferencias/` and `correo/baja/`, and the sign-up form on `correo/`
   (hidden until `signup` is true, reachable with `?prueba=1`).
3. While SES is in its sandbox, only verified addresses get email: the test address can sign up, confirm and receive
   `mail` runs with `send: test`.
4. After AWS grants production access, `signup: true` opens the form to everyone and `sending: true` lets the `mail`
   workflow's `send: all` reach every reader.

## Cost

SES at its à la carte price, $0.10 per 1,000 emails (new accounts start on the Essentials plan at $0.16: switch on the
SES console's Pricing plan page). Lambda, DynamoDB and SNS at this volume cost cents a month at most. New AWS customers
get up to $200 in credits usable on SES during the account's first year.
