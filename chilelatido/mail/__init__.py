"""Latido's emails, built from the same data and formats as the site (chilelatido.site).

``weekly``: "Datos de la semana", the Saturday email: the week's releases with the figure before and the survey, up to
two of the site's charts, the week in markets and next week's releases.
``render``: the email as HTML for mail programs and as plain text, in Spanish and English.
``images``: the charts as PNG files, drawn by the site's own export in a headless browser.
``guard``: checks every email must pass before it goes out (no semicolons, no forecasts of the policy rate, no
number that is not in the week's figures).
``archive``: issues kept in emails/ and their web copies published at correo/.
``readers``: the reader API, a Lambda function in AWS (aws/latido-mail.yaml): sign-up with double opt-in, confirmation,
preferences, unsubscribing and bounces, over the reader list in DynamoDB.
``send``: sending an issue through Amazon SES, each reader with their own links and the one-click unsubscribe header.
"""
