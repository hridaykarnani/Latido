"""Latido's emails, built from the same data and formats as the site (chilelatido.site).

``weekly``: "Datos de la semana", the Saturday email: the week's releases with the figure before and the survey, up to
two of the site's charts, the week in markets and next week's releases.
``render``: the email as HTML for mail programs and as plain text, in Spanish and English.
``images``: the charts as PNG files, drawn by the site's own export in a headless browser.
``guard``: checks every email must pass before it goes out (no semicolons, no forecasts of the policy rate, no
number that is not in the week's figures).
"""
