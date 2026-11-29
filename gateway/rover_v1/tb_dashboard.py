"""ThingsBoard dashboard for the rover (observation only).

`build_dashboard()` returns a dashboard in ThingsBoard's export/import format
(the same body `POST /api/dashboard` accepts). Widget types and their config
shape follow ThingsBoard's own demo dashboards (thingsboard/thingsboard v4.4.1,
Apache-2.0): `system.time_series_chart`, `system.cards.entities_table`,
`system.cards.timeseries_table`. There are no input/RPC widgets: the cloud
never drives the rover.

Devices are selected by device type (`rover-node`, `rover-gateway`, set by
`thingsboard.DEVICES`) so the file carries no tenant-specific ids or tokens.
Only telemetry keys that are unique on a device are used, because CloudSync
flattens all topics of one device into a single key space.
"""
import json
import urllib.parse
import uuid

from .thingsboard import DEVICES, ProvisionError, _call, _ok, check_base_url

TITLE = "Rover v1 - observation"
_NS = uuid.UUID("6f1c2a8e-5d0b-4f8e-9a51-7c3e2b1d0a00")

DEVICE_TOPICS = {
    "rover/v1/node/distance": "rover01",
    "rover/v1/node/motion": "rover01",
    "rover/v1/node/light": "rover01",
    "rover/v1/node/obstacle": "rover01",
    "rover/v1/control/status": "rover01",
    "rover/v1/device/heartbeat": "rover01",
    "rover/v1/gateway/environment": "gateway01",
    "rover/v1/gateway/ir": "gateway01",
    "rover/v1/ai/detection": "gateway01",
    "rover/v1/mission/status": "gateway01",
}
_TYPE = {s["name"]: s["type"] for s in DEVICES}
_COLORS = ["#2196f3", "#4caf50", "#f44336", "#ffc107", "#607d8b", "#9c27b0", "#ff9800", "#795548"]


def _id(name):
    return str(uuid.uuid5(_NS, name))


def _font(size, weight="400", line="1"):
    return {"family": "Roboto", "size": size, "sizeUnit": "px", "style": "normal",
            "weight": weight, "lineHeight": line}


def _alias(device):
    return {"id": _id(f"alias:{device}"), "alias": device,
            "filter": {"type": "deviceType", "resolveMultiple": True, "deviceNameFilter": "",
                       "deviceTypes": [_TYPE[device]]}}


def _key(name, label, i, *, units=None, decimals=None, settings=None):
    key = {"name": name, "type": "timeseries", "label": label, "color": _COLORS[i % len(_COLORS)],
           "settings": settings or {}, "_hash": round((i + 1) / 100, 2)}
    if units is not None:
        key["units"] = units
    if decimals is not None:
        key["decimals"] = decimals
    return key


def _chart_key_settings():
    fill = {"type": "none", "opacity": 0.4, "gradient": {"start": 100, "end": 0}}
    return {
        "yAxisId": "default", "showInLegend": True, "dataHiddenByDefault": False, "type": "line",
        "lineSettings": {"showLine": True, "step": False, "stepType": "start", "smooth": False,
                         "lineType": "solid", "lineWidth": 2, "showPoints": True,
                         "showPointLabel": False, "pointLabelPosition": "top",
                         "pointLabelFont": _font(11), "pointLabelColor": "rgba(0, 0, 0, 0.76)",
                         "pointShape": "circle", "pointSize": 4, "fillAreaSettings": fill},
        "barSettings": {"showBorder": False, "borderWidth": 2, "borderRadius": 0, "showLabel": False,
                        "labelPosition": "top", "labelFont": _font(11),
                        "labelColor": "rgba(0, 0, 0, 0.76)", "backgroundSettings": dict(fill)},
    }


def _axis_common():
    grey = "rgba(0, 0, 0, 0.54)"
    return {"show": True, "label": "", "labelFont": _font(12, "600"), "labelColor": grey,
            "showTickLabels": True, "tickLabelColor": grey, "showTicks": True, "ticksColor": grey,
            "showLine": True, "lineColor": grey, "showSplitLines": True,
            "splitLinesColor": "rgba(0, 0, 0, 0.12)"}


def _chart_settings(units):
    y = {**_axis_common(), "units": units, "decimals": None, "position": "left",
         "tickLabelFont": _font(12), "ticksFormatter": None, "id": "default", "order": 0,
         "min": None, "max": None}
    x = {**_axis_common(), "position": "bottom", "tickLabelFont": _font(10)}
    return {
        "yAxes": {"default": y}, "thresholds": [], "dataZoom": True, "stack": False, "xAxis": x,
        "noAggregationBarWidthSettings": {
            "strategy": "group",
            "groupWidth": {"relative": False, "relativeWidth": 2, "absoluteWidth": 1800000},
            "barWidth": {"relative": True, "relativeWidth": 2, "absoluteWidth": 1000}},
        "showLegend": True, "legendLabelFont": _font(12, "400", "16px"),
        "legendLabelColor": "rgba(0, 0, 0, 0.76)",
        "legendConfig": {"direction": "column", "position": "bottom", "sortDataKeys": False,
                         "showMin": True, "showMax": True, "showAvg": True, "showTotal": False,
                         "showLatest": True},
        "showTooltip": True, "tooltipTrigger": "axis", "tooltipValueFont": _font(12, "500", "16px"),
        "tooltipValueColor": "rgba(0, 0, 0, 0.76)", "tooltipShowDate": True,
        "tooltipDateFormat": {"format": "yyyy-MM-dd HH:mm:ss", "lastUpdateAgo": False, "custom": False},
        "tooltipDateFont": _font(11, "400", "16px"), "tooltipDateColor": "rgba(0, 0, 0, 0.76)",
        "tooltipDateInterval": True, "tooltipHideZeroValues": False,
        "tooltipBackgroundColor": "rgba(255, 255, 255, 0.76)", "tooltipBackgroundBlur": 4,
        "animation": {"animation": True, "animationThreshold": 2000, "animationDuration": 300,
                      "animationEasing": "cubicOut", "animationDelay": 0,
                      "animationDurationUpdate": 300, "animationEasingUpdate": "cubicOut",
                      "animationDelayUpdate": 0},
        "background": {"type": "color", "color": "#fff",
                       "overlay": {"enabled": False, "color": "rgba(255,255,255,0.72)", "blur": 3}},
        "padding": "12px",
    }


def _realtime(window_ms, limit):
    return {"selectedTab": 0,
            "realtime": {"realtimeType": 0, "timewindowMs": window_ms, "interval": 1000},
            "aggregation": {"type": "NONE", "limit": limit}}


def _base_config(title, device, keys, window_ms, limit, padding):
    return {"title": title, "showTitle": True, "backgroundColor": "#FFFFFF",
            "color": "rgba(0, 0, 0, 0.87)", "padding": padding, "dropShadow": True,
            "enableFullscreen": True, "useDashboardTimewindow": False, "displayTimewindow": True,
            "showLegend": False, "widgetStyle": {}, "showTitleIcon": False, "titleTooltip": "",
            "timewindow": _realtime(window_ms, limit),
            "datasources": [{"type": "entity", "name": None,
                             "entityAliasId": _id(f"alias:{device}"), "dataKeys": keys}],
            "actions": {}}


def _chart(title, device, keys, units=None):
    keys = [_key(n, lbl, i, units=units, settings=_chart_key_settings()) for i, (n, lbl) in enumerate(keys)]
    cfg = _base_config(title, device, keys, 900_000, 5000, "0px")
    cfg.update({"configMode": "basic", "settings": _chart_settings(units), "units": units or "",
                "decimals": None, "noDataDisplayMessage": "No data yet"})
    return "system.time_series_chart", "timeseries", cfg


_CELL = {"columnWidth": "0px", "useCellStyleFunction": False, "useCellContentFunction": False}
_SIM_STYLE = {"columnWidth": "0px", "useCellContentFunction": False, "useCellStyleFunction": True,
              "cellStyleFunction": "return value === 'true' || value === true "
                                   "? {color: 'rgb(230, 81, 0)', fontWeight: 600} : {};"}


def _latest_table(title, device, keys):
    data = []
    for i, (n, lbl, units, dec) in enumerate(keys):
        data.append(_key(n, lbl, i, units=units, decimals=dec,
                         settings=dict(_SIM_STYLE if n == "simulated" else _CELL)))
    cfg = _base_config(title, device, data, 86_400_000, 200, "4px")
    cfg["timewindow"]["realtime"]["realtimeType"] = 1
    cfg["timewindow"]["realtime"]["quickInterval"] = "CURRENT_DAY"
    cfg["settings"] = {"enableSearch": False, "displayPagination": False, "defaultPageSize": 10,
                       "defaultSortOrder": "entityName", "displayEntityName": True,
                       "displayEntityType": False, "enableSelectColumnDisplay": True,
                       "entitiesTitle": title, "displayEntityLabel": False,
                       "entityNameColumnTitle": "Device"}
    return "system.cards.entities_table", "latest", cfg


def _history_table(title, device, keys):
    data = [_key(n, lbl, i, settings=dict(_CELL)) for i, (n, lbl) in enumerate(keys)]
    cfg = _base_config(title, device, data, 86_400_000, 200, "8px")
    cfg["configMode"] = "basic"
    cfg["settings"] = {"showTimestamp": True, "displayPagination": True, "defaultPageSize": 10,
                       "enableSearch": True, "enableSelectColumnDisplay": True}
    return "system.cards.timeseries_table", "timeseries", cfg


# (row, col, sizeX, sizeY, widget)
_LAYOUT = [
    (0, 0, 12, 4, _latest_table("rover01 - latest (ESP32 node)", "rover01", [
        ("distance_mm", "Distance", "mm", 0), ("detected", "IR obstacle", None, None),
        ("roll_deg", "Roll", "°", 1), ("pitch_deg", "Pitch", "°", 1),
        ("light_raw", "Light raw", None, 0), ("actual_action", "Motor action", None, None),
        ("motor_enabled", "Motor enabled", None, None), ("connected", "Serial link", None, None),
        ("simulated", "Simulated", None, None)])),
    (0, 12, 12, 4, _latest_table("gateway01 - latest (Pi)", "gateway01", [
        ("state", "Mission state", None, None), ("target_class", "Target", None, None),
        ("label", "Detected", None, None), ("confidence", "Confidence", None, 2),
        ("fps", "FPS", None, 1), ("temperature_c", "Temperature", "°C", 1),
        ("pressure_hpa", "Pressure", "hPa", 1), ("simulated", "Simulated", None, None)])),
    (4, 0, 12, 6, _chart("Front distance (VL53L0X)", "rover01", [("distance_mm", "distance_mm")], "mm")),
    (4, 12, 12, 6, _chart("Tilt (MPU6050)", "rover01",
                          [("roll_deg", "roll_deg"), ("pitch_deg", "pitch_deg")], "°")),
    (10, 0, 8, 6, _chart("Light (KY-018 raw)", "rover01", [("light_raw", "light_raw")])),
    (10, 8, 8, 6, _chart("Temperature (BMP280)", "gateway01", [("temperature_c", "temperature_c")], "°C")),
    (10, 16, 8, 6, _chart("Pressure (BMP280)", "gateway01", [("pressure_hpa", "pressure_hpa")], "hPa")),
    (16, 0, 12, 6, _chart("AI confidence and FPS", "gateway01",
                          [("confidence", "confidence"), ("fps", "fps")])),
    (16, 12, 12, 6, _chart("AI inference time", "gateway01", [("inference_ms", "inference_ms")], "ms")),
    (22, 0, 12, 7, _history_table("Mission and detection events", "gateway01", [
        ("state", "state"), ("target_class", "target_class"), ("reason", "reason"),
        ("label", "label"), ("confidence", "confidence")])),
    (22, 12, 12, 7, _history_table("Motor and link events", "rover01", [
        ("actual_action", "actual_action"), ("motor_enabled", "motor_enabled"),
        ("accepted", "accepted"), ("command_id", "command_id"), ("connected", "connected")])),
]


def build_dashboard():
    widgets, layout = {}, {}
    for row, col, sx, sy, (fqn, wtype, cfg) in _LAYOUT:
        wid = _id(f"widget:{cfg['title']}")
        widgets[wid] = {"id": wid, "typeFullFqn": fqn, "type": wtype, "sizeX": sx, "sizeY": sy,
                        "row": row, "col": col, "config": cfg}
        layout[wid] = {"sizeX": sx, "sizeY": sy, "row": row, "col": col}
    aliases = {a["id"]: a for a in (_alias("rover01"), _alias("gateway01"))}
    return {
        "title": TITLE, "image": None, "mobileHide": False, "mobileOrder": None,
        "configuration": {
            "description": "Observation only: no control widgets. Rows with simulated=true are not hardware data.",
            "widgets": widgets,
            "states": {"default": {"name": TITLE, "root": True, "layouts": {"main": {
                "widgets": layout,
                "gridSettings": {"backgroundColor": "#eeeeee", "color": "rgba(0,0,0,0.870588)",
                                 "columns": 24, "backgroundSizeMode": "100%",
                                 "autoFillHeight": False, "mobileAutoFillHeight": False,
                                 "mobileRowHeight": 70, "margin": 10, "outerMargin": True}}}}},
            "entityAliases": aliases,
            "filters": {},
            "timewindow": {"selectedTab": 0, "hideInterval": False, "hideAggregation": False,
                           "hideAggInterval": False,
                           "realtime": {"realtimeType": 0, "interval": 1000, "timewindowMs": 900_000},
                           "aggregation": {"type": "NONE", "limit": 5000}},
            "settings": {"stateControllerId": "entity", "showTitle": True,
                         "showDashboardsSelect": True, "showEntitiesSelect": True,
                         "showDashboardTimewindow": True, "showDashboardExport": True,
                         "toolbarAlwaysOpen": True},
        },
        "name": TITLE,
    }


def create_dashboard(base_url, api_key, http, dashboard, *, dry_run=False):
    """Create the dashboard unless one with the same title exists (never overwrites)."""
    base = check_base_url(base_url)
    if not api_key:
        raise ProvisionError("api_key_required")
    title = dashboard["title"]
    q = urllib.parse.urlencode({"pageSize": 100, "page": 0, "textSearch": title})
    status, data = _call(http, "GET", f"{base}/api/tenant/dashboards?{q}", api_key)
    page = _ok(status, data, "list_dashboards") or {}
    for item in page.get("data", []):
        if item.get("title") == title:
            return {"action": "existing", "id": item["id"]["id"], "title": title}
    if dry_run:
        return {"action": "would_create", "title": title}
    status, data = _call(http, "POST", f"{base}/api/dashboard", api_key, dashboard)
    created = _ok(status, data, "create_dashboard")
    return {"action": "created", "id": created["id"]["id"], "title": title}


def export_json(dashboard):
    return json.dumps(dashboard, indent=2, ensure_ascii=False) + "\n"
