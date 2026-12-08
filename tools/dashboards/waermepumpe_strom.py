import json, sys
DS = {"type": "influxdb", "uid": "influxdb"}
B = "homeassistant"
HEAD = 'import "timezone"\nimport "date"\noption location = timezone.location(name: "Europe/Berlin")\n\n'
SITE = 'r.site == "${site}" and r._field == "value"'
CONS_RE = r'/_system_(heating|hot_water)_energy_(compressor|electric_heater)$/'

# Farben (dataviz-Referenzpalette, dunkle Stufen; validiert gegen #181b1f)
C = {"Heizen – Verdichter": "#338ced", "Heizen – Heizstab": "#e76624",
     "Warmwasser – Verdichter": "#00a888", "Warmwasser – Heizstab": "#d28e05",
     "Verdichter": "#338ced", "Heizstab": "#e76624",
     "Heizen": "#338ced", "Warmwasser": "#00a888"}
TEMP_COLOR = "#9887ef"

KIND = '''kind = (e) =>
    if e =~ /_system_heating_energy_compressor$/ then "Heizen – Verdichter"
    else if e =~ /_system_heating_energy_electric_heater$/ then "Heizen – Heizstab"
    else if e =~ /_system_hot_water_energy_compressor$/ then "Warmwasser – Verdichter"
    else "Warmwasser – Heizstab"

'''

def consumption(every):
    return HEAD + KIND + f'''from(bucket: "{B}")
  |> range(start: date.sub(d: {every}, from: v.timeRangeStart), stop: v.timeRangeStop)
  |> filter(fn: (r) => {SITE} and r._measurement == "kWh")
  |> filter(fn: (r) => r.entity_id =~ {CONS_RE})
  |> aggregateWindow(every: {every}, fn: last, createEmpty: false, timeSrc: "_start")
  |> difference(nonNegative: true)
  |> filter(fn: (r) => r._time >= v.timeRangeStart)
  |> map(fn: (r) => ({{_time: r._time, _value: r._value, Verwendung: kind(e: r.entity_id)}}))
  |> group(columns: ["Verwendung"])'''

def overrides(names):
    return [{"matcher": {"id": "byRegexp", "options": ".*" + n.replace(" – ", ".*") + ".*"},
             "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": C[n]}}]} for n in names]

def target(q):
    return [{"refId": "A", "datasource": DS, "query": q}]

LEG_SUM = {"displayMode": "table", "placement": "right", "calcs": ["sum"], "showLegend": True}
TOOLTIP = {"mode": "multi", "sort": "none"}

def bars(id_, title, q, x, y, w, h, label, names, unit="kwatth", stacked=True, desc=None, legend=LEG_SUM, decimals=1):
    custom = {"drawStyle": "bars", "fillOpacity": 90, "lineWidth": 1, "barAlignment": 1,
              "showPoints": "never", "axisSoftMin": 0,
              "stacking": {"mode": "normal" if stacked else "none", "group": "A"}}
    p = {"id": id_, "type": "timeseries", "title": title, "datasource": DS,
         "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": target(q),
         "fieldConfig": {"defaults": {"unit": unit, "decimals": decimals, "displayName": "${__field.labels.%s}" % label,
                                      "custom": custom},
                         "overrides": overrides(names)},
         "options": {"legend": legend, "tooltip": TOOLTIP}}
    if desc: p["description"] = desc
    return p

panels = []

# --- Kennzahlen fuer den gewaehlten Zeitraum ---
spread_base = f'''from(bucket: "{B}")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => {SITE} and r._measurement == "kWh")'''
stat_total = spread_base + f'''
  |> filter(fn: (r) => r.entity_id =~ {CONS_RE})
  |> spread()
  |> group()
  |> sum()'''
stat_heater = spread_base + f'''
  |> filter(fn: (r) => r.entity_id =~ {CONS_RE})
  |> spread()
  |> map(fn: (r) => ({{_value: r._value, h: r.entity_id =~ /_electric_heater$/, k: "x"}}))
  |> group(columns: ["k"])
  |> reduce(fn: (r, accumulator) => ({{h: accumulator.h + (if r.h then r._value else 0.0), t: accumulator.t + r._value}}), identity: {{h: 0.0, t: 0.0}})
  |> map(fn: (r) => ({{_value: if r.t > 0.0 then r.h / r.t * 100.0 else 0.0}}))'''
def stat_cop(use):
    return spread_base + f'''
  |> filter(fn: (r) => r.entity_id =~ /_system_{use}_energy_(produced|compressor|electric_heater)$/)
  |> spread()
  |> map(fn: (r) => ({{_value: r._value, p: r.entity_id =~ /_produced$/, k: "x"}}))
  |> group(columns: ["k"])
  |> reduce(fn: (r, accumulator) => ({{p: accumulator.p + (if r.p then r._value else 0.0), e: accumulator.e + (if r.p then 0.0 else r._value)}}), identity: {{p: 0.0, e: 0.0}})
  |> filter(fn: (r) => r.e > 0.0)
  |> map(fn: (r) => ({{_value: r.p / r.e}}))'''

def stat(id_, title, q, x, unit, decimals, desc):
    return {"id": id_, "type": "stat", "title": title, "datasource": DS, "description": desc,
            "gridPos": {"x": x, "y": 0, "w": 6, "h": 4}, "targets": target(q),
            "fieldConfig": {"defaults": {"unit": unit, "decimals": decimals, "noValue": "–",
                                         "color": {"mode": "fixed", "fixedColor": "text"}}, "overrides": []},
            "options": {"colorMode": "none", "graphMode": "none", "textMode": "value", "justifyMode": "center",
                        "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}}}

panels += [
    stat(1, "Strom gesamt", stat_total, 0, "kwatth", 1, "Heizen + Warmwasser, Verdichter + Heizstab, im gewaehlten Zeitraum."),
    stat(2, "davon Heizstab", stat_heater, 6, "percent", 0, "Anteil des Heizstabs am Stromverbrauch im gewaehlten Zeitraum."),
    stat(3, "Arbeitszahl Heizen", stat_cop("heating"), 12, "none", 2, "Erzeugte Waerme / Strom (Verdichter + Heizstab) fuers Heizen."),
    stat(4, "Arbeitszahl Warmwasser", stat_cop("hot_water"), 18, "none", 2, "Erzeugte Waerme / Strom (Verdichter + Heizstab) fuer Warmwasser."),
]

NAMES4 = ["Heizen – Verdichter", "Heizen – Heizstab", "Warmwasser – Verdichter", "Warmwasser – Heizstab"]
panels.append(bars(5, "Strom pro Tag nach Verwendung", consumption("1d"), 0, 4, 24, 9, "Verwendung", NAMES4,
                   desc="Tageszuwachs der Energiezaehler der Waermepumpe (Kalendertag, Europe/Berlin)."))

temp_day = HEAD + f'''from(bucket: "{B}")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => {SITE} and r.entity_id == "${{outdoor_entity}}")
  |> aggregateWindow(every: 1d, fn: mean, createEmpty: false, timeSrc: "_start")
  |> map(fn: (r) => ({{_time: date.add(d: 12h, to: r._time), _value: r._value}}))'''
panels.append({"id": 6, "type": "timeseries", "title": "Aussentemperatur – Tagesmittel", "datasource": DS,
               "gridPos": {"x": 0, "y": 13, "w": 24, "h": 5}, "targets": target(temp_day),
               "fieldConfig": {"defaults": {"unit": "celsius", "decimals": 1, "displayName": "Tagesmittel",
                                            "color": {"mode": "fixed", "fixedColor": TEMP_COLOR},
                                            "custom": {"drawStyle": "line", "lineWidth": 2, "showPoints": "always", "pointSize": 8,
                                                       "fillOpacity": 0}}, "overrides": []},
               "options": {"legend": {"showLegend": False}, "tooltip": {"mode": "single"}}})

panels.append(bars(7, "Strom pro Stunde nach Verwendung", consumption("1h"), 0, 18, 24, 9, "Verwendung", NAMES4,
                   desc="Stundenzuwachs der Energiezaehler. Zaehlen sie nur in ganzen kWh, verteilt sich der Verbrauch grob; "
                        "fuer den genauen Zeitpunkt die Leistungskurve darunter nutzen. Zum Hineinzoomen einen Bereich markieren."))

power_q = f'''from(bucket: "{B}")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => {SITE} and r._measurement == "W")
  |> filter(fn: (r) => r.entity_id =~ /_(compressor|electric_heater)_electrical_power$/)
  |> aggregateWindow(every: v.windowPeriod, fn: max, createEmpty: true)
  |> fill(usePrevious: true)
  |> map(fn: (r) => ({{_time: r._time, _value: r._value, Verbraucher: if r.entity_id =~ /_compressor_/ then "Verdichter" else "Heizstab"}}))
  |> group(columns: ["Verbraucher"])'''
panels.append({"id": 8, "type": "timeseries", "title": "Elektrische Leistung", "datasource": DS,
               "description": "Momentanleistung von Verdichter und Heizstab (Maximum je Zeitfenster).",
               "gridPos": {"x": 0, "y": 27, "w": 24, "h": 8}, "targets": target(power_q),
               "fieldConfig": {"defaults": {"unit": "watt", "decimals": 0, "displayName": "${__field.labels.Verbraucher}",
                                            "custom": {"drawStyle": "line", "lineInterpolation": "stepAfter", "lineWidth": 2,
                                                       "fillOpacity": 10, "showPoints": "never", "axisSoftMin": 0}},
                               "overrides": overrides(["Verdichter", "Heizstab"])},
               "options": {"legend": {"displayMode": "table", "placement": "right", "calcs": ["max", "mean"], "showLegend": True},
                           "tooltip": TOOLTIP}})

temp_q = f'''from(bucket: "{B}")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => {SITE} and r.entity_id == "${{outdoor_entity}}")
  |> aggregateWindow(every: v.windowPeriod, fn: mean, createEmpty: false)'''
panels.append({"id": 9, "type": "timeseries", "title": "Aussentemperatur", "datasource": DS,
               "gridPos": {"x": 0, "y": 35, "w": 24, "h": 5}, "targets": target(temp_q),
               "fieldConfig": {"defaults": {"unit": "celsius", "decimals": 1, "displayName": "Aussentemperatur",
                                            "color": {"mode": "fixed", "fixedColor": TEMP_COLOR},
                                            "custom": {"drawStyle": "line", "lineWidth": 2, "showPoints": "never", "fillOpacity": 0}},
                               "overrides": []},
               "options": {"legend": {"showLegend": False}, "tooltip": {"mode": "single"}}})

cop_q = HEAD + f'''from(bucket: "{B}")
  |> range(start: date.sub(d: 1d, from: v.timeRangeStart), stop: v.timeRangeStop)
  |> filter(fn: (r) => {SITE} and r._measurement == "kWh")
  |> filter(fn: (r) => r.entity_id =~ /_system_(heating|hot_water)_energy_(produced|compressor|electric_heater)$/)
  |> aggregateWindow(every: 1d, fn: last, createEmpty: false, timeSrc: "_start")
  |> difference(nonNegative: true)
  |> filter(fn: (r) => r._time >= v.timeRangeStart)
  |> map(fn: (r) => ({{_time: r._time, _value: r._value,
                       use: if r.entity_id =~ /_system_heating_/ then "Heizen" else "Warmwasser",
                       p: r.entity_id =~ /_produced$/}}))
  |> group(columns: ["_time", "use"])
  |> reduce(fn: (r, accumulator) => ({{p: accumulator.p + (if r.p then r._value else 0.0), e: accumulator.e + (if r.p then 0.0 else r._value)}}), identity: {{p: 0.0, e: 0.0}})
  |> filter(fn: (r) => r.e > 0.0)
  |> map(fn: (r) => ({{_time: r._time, _value: r.p / r.e, Verwendung: r.use}}))
  |> group(columns: ["Verwendung"])
  |> sort(columns: ["_time"])'''
panels.append(bars(10, "Arbeitszahl pro Tag", cop_q, 0, 40, 24, 8, "Verwendung", ["Heizen", "Warmwasser"],
                   unit="none", stacked=False, decimals=2,
                   legend={"displayMode": "table", "placement": "right", "calcs": ["mean"], "showLegend": True},
                   desc="Erzeugte Waerme / Strom (Verdichter + Heizstab) je Kalendertag."))

templating = [
    {"name": "site", "label": "Standort", "type": "query", "datasource": DS, "refresh": 1, "sort": 1,
     "query": f'import "influxdata/influxdb/schema"\nschema.tagValues(bucket: "{B}", tag: "site")',
     "current": {"text": "home", "value": "home"}},
    {"name": "outdoor_entity", "label": "Aussentemperatur", "type": "query", "datasource": DS, "refresh": 1, "sort": 1,
     "query": f'import "influxdata/influxdb/schema"\nschema.measurementTagValues(bucket: "{B}", measurement: "°C", tag: "entity_id")\n  |> filter(fn: (r) => r._value =~ /outdoor_temp/)'},
]
dash = {"uid": "waermepumpe-strom", "title": "Waermepumpe - Strom", "tags": ["homeassistant", "bosch"],
        "timezone": "browser", "schemaVersion": 39, "version": 1, "editable": True,
        "time": {"from": "now-7d/d", "to": "now"}, "refresh": "15m",
        "templating": {"list": templating}, "panels": panels, "annotations": {"list": []}}
json.dump(dash, open(sys.argv[1], "w"), indent=2, ensure_ascii=False)
