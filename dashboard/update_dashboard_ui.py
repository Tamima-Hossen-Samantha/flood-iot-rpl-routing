from pathlib import Path
from datetime import datetime
import ast
import inspect
import shutil
import streamlit as st

path = Path(r"C:\Users\Asus\iot-project\dashboard\app.py")
source = path.read_text(encoding="utf-8-sig")

if "# DASHBOARD_SELECTION_UPDATE" in source:
    raise SystemExit("This update is already installed.")

if not {"key", "on_change"} <= set(inspect.signature(st.tabs).parameters):
    raise SystemExit(
        "Your Streamlit version needs updating. Run:\n"
        "python -m pip install streamlit==1.67.0"
    )


def change(old, new):
    global source
    if source.count(old) != 1:
        raise SystemExit(
            "Your app.py differs from the previously shared version.\n"
            "No files were changed. Send the current dashboard/app.py."
        )
    source = source.replace(old, new, 1)


change(
    'ss.setdefault("selected", 17)',
    '''ss.setdefault("selected", 17)
# DASHBOARD_SELECTION_UPDATE
ss.setdefault("active_tab", "Scenario")
ss["sensor_picker"] = int(ss.selected)


def sync_sensor():
    value = st.session_state.get("sensor_picker")
    if value is not None:
        st.session_state.selected = int(value)
''',
)

change(
    '        ss.replay = None\n',
    '        ss.replay = None\n'
    '        ss.active_tab = "Results"\n',
)

change(
    '                 for a, b in zip(ss.results, fresh)]\n',
    '                 for a, b in zip(ss.results, fresh)]\n'
    '    ss.active_tab = "Results"\n',
)

change(
    '["Scenario", "Results", "Routing over time", "Live MQTT", "Evaluation"])',
    '["Scenario", "Results", "Routing over time", "Live MQTT", "Evaluation"],\n'
    '    key="active_tab", on_change="rerun")',
)

change(
    'on_select="rerun", key=f"map_{seed}",',
    'on_select="rerun", key=f"map_{seed}_{ss.selected}",',
)

change(
    '''        if click is not None and click != 0 and click != ss.get("last_click"):
            ss.selected = click          # only a NEW click changes the selection
        ss.last_click = click''',
    '''        if click is not None and click != 0 and click != int(ss.selected):
            ss.selected = click
            ss.sensor_picker = click
            st.rerun()
        st.caption(f"Selected sensor: {ss.selected} — gold outline on the map.")''',
)

change(
    '''st.number_input("Selected sensor", 1, 30, int(ss.selected), 1,
                                   key=f"sel_{ss.selected}")''',
    '''st.number_input("Selected sensor", 1, 30, step=1,
                                   key="sensor_picker", on_change=sync_sensor)''',
)

change(
    'size=alt.condition("datum.selected", alt.value(420), alt.value(190)),',
    '''size=alt.condition("datum.selected", alt.value(850), alt.value(190)),
        stroke=alt.condition("datum.selected",
                             alt.value("#d99a00"), alt.value("#1d2733")),''',
)

change(
    'strokeWidth=alt.condition("datum.selected", alt.value(2.5), alt.value(0.6)),',
    'strokeWidth=alt.condition("datum.selected", alt.value(4.5), alt.value(0.6)),',
)

# Validate everything before writing the original file.
ast.parse(source)

stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
backup = path.with_name(f"app_backup_{stamp}.py")
shutil.copy2(path, backup)
path.write_text(source, encoding="utf-8")

print("Dashboard updated.")
print(f"Backup: {backup}")
print("Run and Replay now open Results.")
print("Selected sensors now have a gold outline.")