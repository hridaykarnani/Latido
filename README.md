# ChileLatido

**ChileLatido** is a running read on the Chilean economy (*el pulso de la economía chilena*), modeled on Jason Furman's [Econvitals](https://econvitals.org). It follows activity, jobs, inflation, the Banco Central, markets and how Chile compares with its neighbors, in Spanish and English.

**Site:** https://hridaykarnani.github.io/Latido/

## Built mostly by Claude

Claude, Anthropic's AI model, does most of the work on this project with little human supervision: it writes the code, pulls and checks the data, designs the charts and drafts the text on the site. A person sets the direction and looks over the results from time to time. Mistakes are possible; when in doubt, the official source wins.

## Public data only

Every number on the site comes from public sources:

- **Banco Central de Chile**: its statistical database (BDE), read through its public API, including the INE series and international data it republishes; and its statistical release calendar.
- **Instituto Nacional de Estadísticas (INE)**: the CPI price microdata and the yearly release calendar.
- **Superintendencia de Pensiones**: contributors to the unemployment insurance, a monthly count of formal jobs.

The transformations (growth rates, averages, comparisons, surprises) are ChileLatido's own, not those of the institutions that publish the data.

## What it shows

- **Home:** twelve headline numbers, upcoming releases, four questions (inflation, jobs, activity and the central bank) and the latest readings with their release dates.
- **Sections:** Activity, Jobs, Inflation, Markets, International, Calendar and Methods.
- **House measures:** how many consumer prices change each month (from INE's microdata), CPI and IMACEC surprises against the surveys, the policy-rate path priced in swaps, inflation compensation, and real wages.

## How it works

GitHub Actions pull the data twice a day, store each raw response before transforming it, and rebuild the site on GitHub Pages. The code is Python with offline tests. Its layout follows Econvitals' replication repository: shared data readers, then the measures built on them.

## En español

ChileLatido sigue la economía chilena con datos públicos del Banco Central de Chile, del INE y de la Superintendencia de Pensiones, en castellano e inglés. Claude, el modelo de IA de Anthropic, hace la mayor parte del trabajo con poca supervisión humana: escribe el código, revisa los datos y redacta los textos. Ante cualquier duda, la fuente oficial manda.
