# Latido: Indicadores Económicos de Chile

**Latido** (Economic Indicators for Chile) is a daily read on the Chilean economy, modeled on Jason Furman's [Econvitals](https://econvitals.org). It follows activity, jobs, inflation, the Banco Central, markets, trade and capital flows, the public finances and how Chile compares with its neighbors, in Spanish and English.

**Site:** https://hridaykarnani.github.io/Latido/

Latido is a project by [Hriday Karnani](https://hridaykarnani.com), a PhD student in Economics at Harvard University.

## Built mostly by Claude

Claude, Anthropic's AI model, does most of the work on this project with little human supervision: it writes the code, pulls and checks the data, designs the charts and drafts the text on the site. A person sets the direction and looks over the results from time to time. Mistakes are possible: when in doubt, check the official source.

## Public data

Every number on the site comes from public sources:

- **Banco Central de Chile**: its statistical database (BDE), read through its public API, including the INE series it republishes (among them supermarket sales and the monthly survey of tourist accommodation) and international data; and its statistical release calendar.
- **Instituto Nacional de Estadísticas (INE)**: the CPI by product, the CPI price microdata, the employment survey's tables (broad underutilization, informality by region and by sector, hours worked) and the yearly release calendar.
- **Dirección de Presupuestos (Dipres)**: the structural balance by year since 2001, from its yearly report on the cyclically adjusted balance (the central government's monthly accounts, debt and sovereign funds come from Dipres through the Banco Central's database). The fiscal targets come from the fiscal policy decrees, each cited in `registry/fiscal_targets.csv`.
- **Superintendencia de Pensiones**: contributors to the unemployment insurance, a monthly count of formal jobs, their average and median taxable pay, and the claims for its benefits accepted each month.
- **Dirección del Trabajo**: the monthly reports on termination notices, the workers that employers notify of the end of their contract, in total and for the firm's needs (art. 161 of the Labor Code).
- **Comisión para el Mercado Financiero (CMF)**: the share of bank loans 90 days or more overdue, by portfolio, from its monthly workbooks; and the daily value of an IPSA index fund, which, scaled to the Banco Central's monthly IPSA, gives a daily estimate of the index.
- **Comisión Nacional de Energía (CNE)**: fuel prices at the pump by region (gasoline, diesel and kerosene), from its monthly workbook.
- **Banco Central de Reserva del Perú**: JP Morgan's EMBIG sovereign spreads for Chile and its neighbors, from its public statistics API.
- **Bolsa de Santiago** (part of nuam), which owns the IPSA: the index's official daily closes from its daily bulletin (since December 2020; the Banco Central's monthly averages before). Index data are licensed (MSCI calculates the IPSA since September 2026), so they are shown on the site but not published in this repository.
- **International Monetary Fund**: the World Economic Outlook (growth, inflation, unemployment, fiscal balance and debt, current account and GDP per capita, with the IMF's projections) for Chile, its region and the major economies, from the IMF's DataMapper API. The IMF allows its statistical data to be published with the IMF cited as the source.
- **World markets**: the VIX from Cboe, which calculates it; the S&P 500, the 10-year US Treasury yield and the Federal Reserve's broad dollar index from the St. Louis Fed's FRED; bitcoin from Coinbase's public daily candles. The VIX, the S&P 500 and bitcoin are licensed market data: shown on the site, not published in this repository.

The transformations (growth rates, averages, comparisons, surprises) are Latido's own, not those of the institutions that publish the data.

## What it shows

- **Home:** what the site holds and how to use it; a note on the week's releases; fifteen headline numbers, the day's UF among them; how inflation, jobs, activity and the policy rate are doing; where activity and inflation stand against their history; and the latest readings with their release dates.
- **Sections:** Activity, Jobs, Inflation, Markets, Trade, Public finances, Risks, International, Calendar (with upcoming and recent releases), Methods and About. Risks places 18 indicators of households, firms, banks, markets, the external accounts and public finances in their own history, and keeps the record of seven classic recession signals against Chile's falls in GDP since 1996. Trade includes trade credit (between firms, from electronic invoices, and banks' foreign trade loans) and International the world markets that move Chile's (the VIX, the S&P 500, US rates and the dollar, gold and bitcoin) and a comparison of up to four economies the reader picks, from the IMF's World Economic Outlook. Public finances opens with the fiscal rule: the structural balance against its targets and gross debt against its 45% of GDP anchor.
- **House measures:** a GDP tracker from the monthly IMACEC, GDP growth by region, job ads per unemployed person, the rise in unemployment from its 12-month low (in the spirit of the Sahm rule), age-adjusted participation, the trend of inflation across the CPI's products (weighted median, trimmed mean, dispersion and skew, share of the basket above 3%), how many consumer prices change each month and sticky against flexible prices (from INE's microdata), households' real disposable income, flows between employment, unemployment and inactivity (from INE's survey microdata, adjusted for the people the survey loses between quarters), CPI and IMACEC surprises against the surveys, the policy-rate path priced in swaps, inflation compensation, real wages, real retail sales, GDP per hour worked, the public finances as a share of GDP, what drives real tax revenue and spending, trade credit between firms, what moved the peso (the global dollar, copper and other factors), the 10-year yield split into its real part and inflation compensation and set against the US Treasury, real national income beside GDP, the economy against its pre-2019 trend, the latest fall in GDP beside past recessions, labor market slack on one scale, and the tone of each monetary policy statement (a dictionary score, set against the Consejo's next decision). Each is rebuilt independently in `measures/` and checked against the site before every update, except the two built from microdata files too large to keep (price changes and labor flows).
- **Reuse:** every chart's data can be downloaded as CSV (except licensed market data), and the release calendar can be added to Google, Apple or Outlook calendars (`calendario/chilelatido.ics`).

## How it works

GitHub Actions pull the data several times a day, store each raw response before transforming it, and rebuild the site on GitHub Pages. The code is Python with offline tests. Its layout follows Econvitals' replication repository: shared data readers, then the measures built on them. The code is in `chilelatido/` (readers in the package, the site in `chilelatido/site/`), the house measures' independent rebuilds in [`measures/`](measures/), the command-line scripts in [`scripts/`](scripts/) and how it all runs in [`docs/operations.md`](docs/operations.md).

## En español

Latido, Indicadores Económicos de Chile, sigue la economía chilena con datos públicos del Banco Central de Chile, del INE, de la Dirección de Presupuestos, de la Superintendencia de Pensiones, de la CMF, de la Comisión Nacional de Energía, del Banco Central de Reserva del Perú, de la Dirección del Trabajo y del FMI (más los cierres diarios del IPSA que publica la Bolsa de Santiago y los mercados globales de Cboe, FRED y Coinbase, que se muestran pero no se republican), en castellano e inglés. Es un proyecto de [Hriday Karnani](https://hridaykarnani.com), estudiante de doctorado en Economía en *Harvard University*. Claude, el modelo de IA de Anthropic, hace la mayor parte del trabajo con poca supervisión humana: escribe el código, revisa los datos y redacta los textos. Ante cualquier duda, se debe consultar la fuente oficial.
