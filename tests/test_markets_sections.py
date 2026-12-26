"""Offline tests for sections built from BDE series on Mercados, Inflación, Empleo and Internacional.
Every series here is synthetic."""

import pandas as pd

from chilelatido.site.data import Data
from chilelatido.site.fmt import EN, ES, F
from chilelatido.tidy import write_series


def quarterly(values, start="2024-01-01"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="QS"), dtype=float)


def monthly(values, start="2024-01-01"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="MS"), dtype=float)


def test_lending_survey_reads_positive_as_easier(tmp_path):
    from chilelatido.site.fiscal import lending_survey_panel

    root = tmp_path / "series"
    for group, value in (("consumer", -9.0), ("mortgage", 30.0), ("sme", 0.0), ("large", 7.7)):
        write_series(f"bls_standards_{group}", quarterly([0.0, 0.0, value]), root)
        write_series(f"bls_demand_{group}", quarterly([0.0, 0.0, 9.0 if group == "consumer" else -10.0]), root)
    panel = lending_survey_panel(Data(root), F(EN))
    assert "consumer loans tighter (−9)" in panel.reading and "mortgages easier (+30)" in panel.reading
    assert "small and medium firms unchanged (0)" in panel.reading
    assert "stronger demand for consumer loans (+9)" in panel.reading and "weaker demand for mortgages (−10)" in panel.reading


def test_stress_section_puts_the_latest_day_in_its_history(tmp_path):
    from chilelatido.site.sections import stress_section

    root = tmp_path / "series"
    days = pd.date_range("2020-01-01", periods=800, freq="D")
    fx = pd.Series([0.1] * 799 + [0.3], index=days)
    sovereign = pd.Series([0.1] * 799 + [0.2], index=days)
    write_series("stress_fx", fx, root)
    write_series("stress_sovereign", sovereign, root)
    write_series("stress_local", fx + sovereign, root)
    section = stress_section(Data(root), F(ES))
    reading = section.panels[0].reading
    assert "marcó 0,50" in reading and "(0,30 del tipo de cambio y 0,20 de la tasa soberana)" in reading
    assert "más alto que en el 100% de los días" in reading


def test_tradables_and_wages_by_sector(tmp_path):
    from chilelatido.site.sections import WAGE_SECTORS, components_section, wages_by_sector

    root = tmp_path / "series"
    write_series("cpi_tradables", monthly([100 * 1.05 ** (i / 12) for i in range(26)]), root)
    write_series("cpi_nontradables", monthly([100 * 1.03 ** (i / 12) for i in range(26)]), root)
    for i, key in enumerate(WAGE_SECTORS):
        write_series(f"wages_{key}", monthly([100 * (1 + (5 + i / 10) / 100) ** (j / 12) for j in range(26)]), root)
    d = Data(root)
    section = components_section(d, F(EN))
    tradables = next(p for p in section.panels if p.title == "Tradables and non-tradables")
    assert "Tradable prices rose 5.0%" in tradables.reading and "non-tradable prices 3.0%" in tradables.reading
    table = wages_by_sector(d, F(EN))
    assert len(table.rows) == len(WAGE_SECTORS) and table.rows[0].label == "Finance and insurance"


def test_peer_policy_rates_leave_china_out(tmp_path):
    from chilelatido.site.sections import international_page

    root = tmp_path / "series"
    days = pd.date_range("2026-01-01", periods=30, freq="D")
    write_series("tpm", pd.Series(4.75, index=days), root)
    write_series("us_policy_rate", pd.Series(4.25, index=days), root)
    write_series("cpi_yoy", monthly([4.0, 4.8], "2026-10-01"), root)
    for code, rate, cpi in (("per", 4.5, 2.0), ("col", 9.0, 5.0), ("mex", 7.0, 4.0), ("bra", 14.0, 5.0), ("eur", 2.0, 2.0),
                            ("chn", 4.35, 0.5), ("usa", 0, 3.0)):
        if code != "usa":
            write_series(f"intl_policy_{code}", pd.Series(rate, index=days), root)
        write_series(f"intl_cpi_{code}", monthly([cpi, cpi], "2026-10-01"), root)
    page = international_page(Data(root), F(ES))
    rates = next(s for s in page.sections if s.id == "tasas")
    table = rates.bars[0]
    labels = [r.label for r in table.rows]
    assert "China" not in labels and labels[0] == "Brasil" and len(labels) == 7


def test_regional_gdp_leads_with_the_quarter_then_four_quarters(tmp_path):
    from chilelatido.site.tracker_panels import GDP_REGIONS, four_quarter_growth, regional_gdp_section

    root = tmp_path / "series"
    for i, (code, _) in enumerate(GDP_REGIONS):
        growth = 1 + (0.10 if code == "02" else -0.05 if code == "11" else 0.02)  # synthetic: Antofagasta +10%, Aysén −5%
        base = [100.0, 110.0, 105.0, 120.0]
        write_series(f"gdp_r{code}", quarterly(base + [v * growth for v in base] + [base[0] * growth * growth]), root)
        year = pd.Series([400.0 if code == "13" else 40.0], index=pd.DatetimeIndex(["2025-01-01"]))
        write_series(f"gdp_nom_r{code}", year, root)
    write_series("gdp_regionalized", quarterly([100.0, 110.0, 105.0, 120.0, 102.0, 112.2, 107.1, 122.4, 104.04]), root)
    s = four_quarter_growth(quarterly([100.0, 110.0, 105.0, 120.0, 110.0, 121.0, 115.5, 132.0]))
    assert abs(s.iloc[-1] - 10.0) < 1e-9 and len(s) == 1
    section = regional_gdp_section(Data(root), F(ES))
    reading = section.panels[0].reading
    assert reading.startswith("En el 1er trim. 2026, frente al mismo trimestre de un año antes, la mayor caída fue la de "
                              "Aysén (−5,0%) y el mayor crecimiento, el de Antofagasta (+10,0%).")
    assert "En los cuatro trimestres hasta el 1er trim. 2026, frente a los cuatro anteriores," in reading
    assert "La suma de las regiones creció 2,0%." in reading
    assert "La Región Metropolitana, que pesa 40% del PIB regional, creció 2,0%." in reading  # 400 of 1,000 at current prices
    rows = {row.label: row for row in section.bars[0].rows}
    assert rows["Antofagasta"].value == "+10,0%" and rows["Metropolitana"].highlight
    assert rows["Metropolitana"].period == "+2,0% (40,0%)"
    # Without the consumption series, the table is GDP's alone.
    assert section.bars[0].title.startswith("PIB por región") and not section.bars[0].second_head
    assert rows["Metropolitana"].second == "" and rows["Metropolitana"].mark is None


def test_regional_table_puts_household_consumption_beside_gdp(tmp_path):
    # Synthetic: GDP falls 12% in Antofagasta and 10% in Atacama and grows 2% elsewhere; household consumption grows 1%,
    # 0.8% in Antofagasta, and falls 2.6% in La Araucanía (Hriday, December 24).
    from chilelatido.site.tracker_panels import GDP_REGIONS, regional_gdp_section

    root = tmp_path / "series"
    base = [100.0, 110.0, 105.0, 120.0]
    for code, _ in GDP_REGIONS:
        growth = {"02": 0.88, "03": 0.90}.get(code, 1.02)
        write_series(f"gdp_r{code}", quarterly(base + [v * 1.02 for v in base] + [base[0] * 1.02 * growth]), root)
        spent = {"02": 1.008, "09": 0.974}.get(code, 1.01)
        write_series(f"cons_r{code}", quarterly(base + [v * 1.01 for v in base] + [base[0] * 1.01 * spent]), root)
    for lang, title, sentence in (
            (ES, "PIB y consumo de los hogares por región, 1er trim. 2026",
             "El consumo de los hogares creció en 15 de las 16 regiones. Donde más cayó el PIB, en Antofagasta y Atacama, el "
             "consumo de los hogares varió +0,8% y +1,0%, respectivamente."),
            (EN, "GDP and household consumption by region, Q1 2026",
             "Household consumption grew in 15 of the 16 regions. Where GDP fell most, in Antofagasta and Atacama, household "
             "consumption changed +0.8% and +1.0% respectively.")):
        section = regional_gdp_section(Data(root), F(lang))
        table = section.bars[0]
        assert table.title.startswith(title) and sentence in section.panels[0].reading
        rows = {row.label: row for row in table.rows}
        assert table.second_head and table.legend
        assert rows["Antofagasta"].value.startswith(("−12", "-12")) and rows["Antofagasta"].second.endswith("0,8%" if lang == ES else "0.8%")
        assert rows["La Araucanía"].second.endswith("2,6%" if lang == ES else "2.6%") and rows["La Araucanía"].mark is not None


def test_demand_section_reads_annualized_and_yearly_changes(tmp_path):
    from chilelatido.site.demand import DEMAND, demand_section

    root = tmp_path / "series"
    for key, original, *_ in DEMAND:
        growth = 1.02 if key == "investment_sa" else 1.01  # synthetic: 2% a quarter for investment, 1% for the rest
        write_series(key, quarterly([100 * growth ** i for i in range(9)]), root)
        write_series(original, quarterly([100.0] * 4 + [103.0] * 4 + [105.06]), root)  # original series: +2% a year
    section = demand_section(Data(root), F(ES))
    reading = section.panels[0].reading
    assert reading == ("En el 1er trim. 2026, la demanda interna varió +2,0% frente al mismo trimestre del año anterior y el "
                       "PIB +2,0%. El consumo privado varió +2,0% y la inversión +2,0%. Desestacionalizada, la demanda "
                       "interna varió +4,1% a tasa anualizada respecto del trimestre anterior.")
    assert section.grids[0].rows[6][1:] == ["+8,2%", "+2,0%"]  # investment: 2% a quarter, annualized
    rows = section.grids[0].rows
    assert rows[0][0] == "Demanda interna" and rows[2][0] == "\u2003\u2003Bienes durables" and rows[-1][0] == "PIB"


def test_growth_expectations_name_the_survey_and_compare_with_the_outcome(tmp_path):
    from chilelatido.site.demand import annual_growth, growth_expectations_panel

    root = tmp_path / "series"
    write_series("eee_gdp_2025", monthly([2.0] * 11 + [2.4], start="2025-01-01"), root)  # synthetic survey medians
    write_series("eee_gdp_2026", monthly([2.5] * 12 + [2.2] * 11 + [1.9], start="2025-01-01"), root)
    write_series("eee_gdp_2027", monthly([2.4] * 24, start="2025-01-01"), root)
    write_series("gdp_q", quarterly([100.0, 101.0, 102.0, 103.0, 102.0, 103.02, 104.04, 105.06]), root)  # 2025: +2%
    assert abs(annual_growth(quarterly([100.0, 101.0, 102.0, 103.0, 102.0, 103.02, 104.04, 105.06]), 2025) - 2.0) < 1e-9
    panel = growth_expectations_panel(Data(root), F(ES))
    assert panel.reading == (
        "En la Encuesta de Expectativas Económicas del Banco Central de dic 2026, la mediana esperaba un crecimiento del PIB "
        "de 1,9% para 2026 y 2,4% para 2027. En enero esperaba 2,2% para 2026. Para 2025, la encuesta de diciembre esperaba "
        "2,4%. Según las cuentas nacionales, el PIB creció 2,0%.")
    assert panel.charts[0].table_head[1:] == ["2025", "2026", "2027"]
    from chilelatido.site.demand import expectations_sentence

    assert expectations_sentence(Data(root), F(ES)) == (" Los economistas de la encuesta del Banco Central (dic 2026) esperan "
                                                         "que el PIB crezca 2,4% en 2027, tras 1,9% en 2026.")


def test_households_section_deflates_income_and_splits_debt(tmp_path):
    from chilelatido.site.households import households_section, real_income_growth

    root = tmp_path / "series"
    income = quarterly([100.0] * 4 + [110.0] * 4 + [121.0])  # synthetic: nominal income +10% a year
    deflator = quarterly([100.0] * 4 + [105.0] * 4 + [110.25])  # synthetic: prices +5% a year
    growth = real_income_growth(income, deflator)
    assert abs(growth.iloc[-1] - (110.0 / 105.0 * 100 - 100)) < 1e-9 and growth.index[-1] == pd.Timestamp("2026-01-01")
    write_series("hh_disposable_income", income, root)
    write_series("consumption_deflator", deflator, root)
    write_series("hh_saving_rate", quarterly([9.0] * 5 + [8.5] * 4), root)
    write_series("hh_debt_income", quarterly([70.0] * 5 + [72.0] * 4), root)
    write_series("hh_debt_mortgage_income", quarterly([40.0] * 9), root)
    write_series("hh_debt_consumer_income", quarterly([15.0] * 9), root)
    write_series("hh_debt_nonbank_income", quarterly([17.0] * 9), root)
    section = households_section(Data(root), F(ES))
    income_panel, debt_panel = section.panels
    assert "el ingreso disponible de los hogares creció 4,8% descontada la inflación" in income_panel.reading
    assert "Ahorraron 8,5% de ese ingreso (−0,5 pp en un año)." in income_panel.reading
    assert debt_panel.reading == ("En el 1er trim. 2026, la deuda de los hogares equivalía a 72,0% de su ingreso disponible "
                                  "anual, frente a 70,0% un año antes (hipotecaria bancaria 40,0%, consumo bancario 15,0%, "
                                  "no bancaria 17,0%).")


def test_power_and_construction_keep_their_names(tmp_path):
    from chilelatido.site.tracker_panels import power_construction_panel

    root = tmp_path / "series"
    write_series("power_generation", monthly([100.0] * 12 + [103.0], start="2025-09-01"), root)  # synthetic
    write_series("imacon", monthly([100.0] * 12 + [98.0], start="2025-09-01"), root)
    panel = power_construction_panel(Data(root), F(ES))
    assert panel.reading == ("En sept 2026, la generación eléctrica varió +3,0% y la actividad de la construcción (Imacon) "
                             "−2,0%, frente al mismo mes del año anterior.")
    assert panel.charts[0].table_head[1:] == ["Generación eléctrica", "Construcción (Imacon)"]
    write_series("imacon", monthly([100.0] * 12 + [98.0], start="2025-08-01"), root)  # one month behind
    panel = power_construction_panel(Data(root), F(EN))
    assert panel.reading == ("Power generation changed +3.0% over 12 months in Sep 2026 and construction activity (IMACON) "
                             "changed −2.0% over 12 months in Aug 2026.")


def test_uncertainty_panel_ranks_the_latest_month(tmp_path):
    from chilelatido.site.sections import uncertainty_panel

    root = tmp_path / "series"
    days = pd.date_range("2024-01-01", periods=500, freq="D")
    write_series("idie", pd.Series([100.0] * 470 + [200.0] * 30, index=days), root)  # synthetic: a jump in the last 30 days
    write_series("epu_chile", monthly([100.0] * 30 + [180.0], start="2024-01-01"), root)
    panel = uncertainty_panel(Data(root), F(ES))
    assert panel.reading.startswith("El índice diario de incertidumbre económica del Banco Central promedió 200 en los 30 días "
                                    "al 14 may 2025: más que en el 100% de los días desde 2024 (su mediana es 100).")
    assert "marcó 180 en jul 2026 (mediana desde 2024: 100)." in panel.reading


def test_invoices_panel_compares_nominal_sales_with_inflation(tmp_path):
    from chilelatido.site.tracker_panels import INVOICE_SECTORS, invoices_panel

    root = tmp_path / "series"
    parts = {"invoices_commerce": 40.0, "invoices_manufacturing": 20.0, "invoices_business_services": 10.0,
             "invoices_transport": 10.0, "invoices_rest": 20.0}  # synthetic shares of 100
    for key, level in parts.items():
        write_series(key, monthly([level] * 24 + [level * 1.08], start="2024-10-01"), root)
    write_series("invoices_total", monthly([100.0] * 24 + [108.0], start="2024-10-01"), root)
    write_series("cpi_yoy", monthly([4.5] * 25, start="2024-10-01"), root)
    panel, table = invoices_panel(Data(root), F(ES))
    assert panel.reading.startswith("En oct 2026, las compraventas registradas en facturas electrónicas fueron 8,0% mayores "
                                    "que un año antes en pesos corrientes, con una inflación de 4,5% en el mismo período.")
    assert [row.period for row in table.rows][:1] == ["40% del total"] and len(table.rows) == len(INVOICE_SECTORS)


def test_interest_panel_measures_the_burden(tmp_path):
    from chilelatido.site.fiscal import interest_panel

    root = tmp_path / "series"
    write_series("fiscal_interest", monthly([100.0] * 26, start="2024-09-01"), root)  # synthetic, CLP millions a month
    write_series("fiscal_revenue", monthly([1000.0] * 26, start="2024-09-01"), root)
    write_series("gdp_nominal_q", quarterly([30.0] * 9, start="2024-07-01"), root)  # CLP billions a quarter
    panel = interest_panel(Data(root), F(ES))
    assert panel.reading == ("En los 12 meses a oct 2026, los intereses que pagó el Gobierno Central equivalieron a 1,00% del "
                             "PIB y 10,0% de sus ingresos, frente a 1,00% del PIB un año antes.")


def test_regional_extremes_follow_the_measure_asked_for():
    """A mining region can lead over four quarters and fall in the latest one (Atacama in 2026): each sentence names
    the extremes of its own measure. Rows are (four-quarter growth, quarter's 12-month change), made up for the test."""
    from chilelatido.site.tracker_panels import extremes

    rows = {"02": (-6.6, -12.0), "03": (6.8, -10.0), "07": (0.5, 7.6), "13": (1.7, 0.7), "06": (-4.6, 2.2)}
    names = {"02": "Antofagasta", "03": "Atacama", "07": "Maule", "13": "RM", "06": "O'Higgins"}
    quarter, _ = extremes(F(ES), rows, lambda c, lang="es": names[c], 1)
    four, _ = extremes(F(ES), rows, lambda c, lang="es": names[c], 0)
    assert quarter == ("las mayores caídas fueron las de Antofagasta (−12,0%) y Atacama (−10,0%), y el mayor "
                       "crecimiento, el de Maule (+7,6%)")
    assert four == ("las mayores caídas fueron las de Antofagasta (−6,6%) y O'Higgins (−4,6%), y el mayor crecimiento, "
                    "el de Atacama (+6,8%)")
    grew, _ = extremes(F(ES), {k: (v[0], abs(v[1]) + 1) for k, v in rows.items()}, lambda c, lang="es": names[c], 1)
    assert grew == "todas las regiones crecieron, más Antofagasta (+13,0%) y menos RM (+1,7%)"


def test_each_central_banks_cycle_and_phase(tmp_path):
    """Synthetic daily policy rates: Chile one hike in December 2026 after cuts, Peru cuts that stopped in March 2026,
    Mexico cutting, Colombia hiking, Brazil, the United States and the euro area flat after a hike in 2025."""
    from chilelatido.site.sections import ECONOMIES, policy_cycle_table

    days = pd.date_range("2024-01-01", "2026-12-22", freq="D")

    def steps(moves, start=5.0):
        s = pd.Series(start, index=days)
        for when, change in moves:
            s[s.index >= when] += change
        return s

    root = tmp_path / "series"
    write_series("tpm", steps([("2024-06-01", -0.25), ("2025-01-10", -0.25), ("2026-12-16", 0.25)]), root)
    write_series("intl_policy_per", steps([("2025-09-11", -0.25), ("2026-03-12", -0.25)]), root)
    write_series("intl_policy_mex", steps([("2026-08-07", -0.5), ("2026-11-05", -0.25)]), root)
    write_series("intl_policy_col", steps([("2026-01-30", 1.0), ("2026-12-21", 0.25)]), root)
    for key in ("intl_policy_bra", "us_policy_rate", "intl_policy_eur"):
        write_series(key, steps([("2025-03-01", 0.25)]), root)
    f = F(ES)
    names = {k: f.t(es, en) for k, es, en in ECONOMIES}
    table, sentence = policy_cycle_table(Data(root), f, names)
    rows = {r.label: r for r in table.rows}
    assert rows["Chile"].value == "+25" and rows["Chile"].period == "Un alza en dic 2026" and rows["Chile"].highlight
    assert rows["Colombia"].value == "+125" and rows["Colombia"].period == "2 alzas desde ene 2026"
    assert rows["México"].value == "−75" and rows["México"].period == "2 recortes desde ago 2026"
    # Peru's last cut was more than six months before the latest day: a pause, with the cycle it closed.
    assert rows["Perú"].value == "−50" and rows["Perú"].period == "Sin cambios desde mar 2026"
    assert rows["Brasil"].period == "Sin cambios desde mar 2025"
    assert sentence == " En los últimos seis meses, subieron su tasa Chile y Colombia, y la bajó México."
