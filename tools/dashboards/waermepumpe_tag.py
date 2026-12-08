import json, sys
DS = {"type": "influxdb", "uid": "influxdb"}
B = "homeassistant"

def base(filters, fn="mean", every="v.windowPeriod", extra=""):
    return f'''from(bucket: "{B}")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => r.site == "${{site}}" and r._field == "value")
  |> filter(fn: (r) => {filters})
  |> filter(fn: (r) => r.entity_id =~ /${{filter}}/)
  |> aggregateWindow(every: {every}, fn: {fn}, createEmpty: false){extra}
  |> keep(columns: ["_time", "_value", "friendly_name", "entity_id"])'''

TZ = 'import "timezone"\noption location = timezone.location(name: "Europe/Berlin")\n\n'

def ts(id_, title, q, unit, x, y, w=12, h=9, extra_defaults=None, ptype="timeseries", options=None, timeFrom=None, desc=None):
    d = {"unit": unit, "displayName": "${__field.labels.friendly_name}"}
    if extra_defaults: d.update(extra_defaults)
    p = {"id": id_, "type": ptype, "title": title, "datasource": DS,
         "gridPos": {"x": x, "y": y, "w": w, "h": h},
         "targets": [{"refId": "A", "datasource": DS, "query": q}],
         "fieldConfig": {"defaults": d, "overrides": []},
         "options": options or {"legend": {"displayMode": "table", "placement": "right", "calcs": ["min", "max", "mean", "lastNotNull"]},
                                "tooltip": {"mode": "multi", "sort": "desc"}}}
    if timeFrom: p["timeFrom"] = timeFrom
    if desc: p["description"] = desc
    return p

panels = []
panels.append(ts(1, "Temperaturen", base('r._measurement == "°C"'), "celsius", 0, 0, w=24, h=10))
panels.append(ts(2, "Leistung", base('r._measurement == "W" or r._measurement == "kW"'), "none", 0, 10))
panels.append(ts(3, "Durchfluss, Druck, Modulation, Drehzahl",
                 base('r._measurement == "%" or r._measurement == "bar" or r._measurement == "l/min" or r._measurement == "L/min" or r._measurement == "rpm" or r._measurement == "Hz"'),
                 "none", 12, 10, desc="Einheit steht im Messwertnamen (_measurement); bei Bedarf Filter oben nutzen."))

energy_q = TZ + f'''from(bucket: "{B}")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => r.site == "${{site}}" and r._field == "value" and r._measurement == "kWh")
  |> filter(fn: (r) => r.entity_id =~ /${{filter}}/)
  |> aggregateWindow(every: 1d, fn: spread, createEmpty: false, timeSrc: "_start")
  |> keep(columns: ["_time", "_value", "friendly_name", "entity_id"])'''
panels.append(ts(4, "Energie pro Tag (kWh)", energy_q, "kwatth", 0, 19, w=12, h=10, timeFrom="14d",
                 extra_defaults={"custom": {"drawStyle": "bars", "fillOpacity": 80, "barAlignment": 1}},
                 desc="Tageszuwachs der Energiezaehler (max - min je Kalendertag)."))

def day(entity_var):
    return f'''from(bucket: "{B}")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => r.site == "${{site}}" and r._field == "value" and r._measurement == "kWh" and r.entity_id == "${{{entity_var}}}")
  |> aggregateWindow(every: 1d, fn: spread, createEmpty: false, timeSrc: "_start")
  |> keep(columns: ["_time", "_value"])'''
cop_q = TZ + f'''heat = {day("heat_entity")}
power = {day("power_entity")}

join(tables: {{h: heat, p: power}}, on: ["_time"])
  |> map(fn: (r) => ({{_time: r._time, _value: if r._value_p > 0.0 then r._value_h / r._value_p else 0.0}}))
  |> rename(columns: {{_value: "Arbeitszahl"}})'''
panels.append(ts(5, "Tages-Arbeitszahl (Waerme / Strom)", cop_q, "none", 12, 19, w=12, h=10, timeFrom="14d",
                 extra_defaults={"displayName": "Arbeitszahl", "decimals": 2, "custom": {"drawStyle": "bars", "fillOpacity": 80, "barAlignment": 1}},
                 options={"legend": {"displayMode": "list", "placement": "bottom", "calcs": ["mean"]}, "tooltip": {"mode": "single"}},
                 desc="Waermezaehler und Stromzaehler oben in den Variablen auswaehlen."))

bin_q = f'''from(bucket: "{B}")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => r.site == "${{site}}" and r._field == "value" and r.domain == "binary_sensor")
  |> filter(fn: (r) => r.entity_id =~ /${{filter}}/)
  |> aggregateWindow(every: v.windowPeriod, fn: last, createEmpty: false)
  |> keep(columns: ["_time", "_value", "friendly_name", "entity_id"])'''
panels.append(ts(6, "Schaltzustaende", bin_q, "none", 0, 29, w=24, h=10, ptype="state-timeline",
                 extra_defaults={"mappings": [{"type": "value", "options": {"0": {"text": "aus", "color": "transparent"}, "1": {"text": "an", "color": "green"}}}],
                                 "color": {"mode": "fixed", "fixedColor": "green"}},
                 options={"showValue": "never", "mergeValues": True, "rowHeight": 0.8, "legend": {"showLegend": False}}))

last_q = f'''from(bucket: "{B}")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => r.site == "${{site}}" and r._field == "value")
  |> filter(fn: (r) => r.entity_id =~ /${{filter}}/)
  |> last()
  |> group()
  |> keep(columns: ["friendly_name", "entity_id", "_measurement", "_value", "_time"])
  |> rename(columns: {{friendly_name: "Name", _measurement: "Einheit", _value: "Wert", _time: "Zeit"}})
  |> sort(columns: ["entity_id"])'''
panels.append({"id": 7, "type": "table", "title": "Alle Werte (letzter Stand im Zeitraum)", "datasource": DS,
               "gridPos": {"x": 0, "y": 39, "w": 24, "h": 14},
               "targets": [{"refId": "A", "datasource": DS, "query": last_q}],
               "fieldConfig": {"defaults": {}, "overrides": []},
               "options": {"showHeader": True, "cellHeight": "sm"}})

tv_entities = lambda flt: f'''import "influxdata/influxdb/schema"
schema.measurementTagValues(bucket: "{B}", measurement: "kWh", tag: "entity_id")'''
def qvar(name, label, query, multi=False, current=None):
    v = {"name": name, "label": label, "type": "query", "datasource": DS, "query": query, "definition": query,
         "refresh": 1, "multi": multi, "includeAll": False, "sort": 1}
    if current: v["current"] = {"text": current, "value": current}
    return v
templating = [
    qvar("site", "Standort", f'import "influxdata/influxdb/schema"\nschema.tagValues(bucket: "{B}", tag: "site")', current="home"),
    {"name": "filter", "label": "Filter entity_id (Regex)", "type": "textbox", "query": ".*", "current": {"text": ".*", "value": ".*"}},
    qvar("heat_entity", "Waermezaehler (kWh)", tv_entities(None)),
    qvar("power_entity", "Stromzaehler Verdichter (kWh)", tv_entities(None)),
]
dash = {"uid": "waermepumpe-tag", "title": "Waermepumpe - Tag", "tags": ["homeassistant", "bosch"],
        "timezone": "browser", "schemaVersion": 39, "version": 1, "editable": True,
        "time": {"from": "now/d", "to": "now/d"}, "refresh": "5m",
        "templating": {"list": templating}, "panels": panels, "annotations": {"list": []}}
json.dump(dash, open(sys.argv[1], "w"), indent=2, ensure_ascii=False)
