# Example probe steps: run with
#   .\.runtime\python312\python.exe scripts\qt_dev\run_limited.py --timeout 45 -- .\.runtime\python312\python.exe scripts\qt_dev\probe.py scripts\qt_dev\example_steps.py
# In scope: app (QtApp), window, qapp, shot(name) -> %TEMP%\qt-probe\<name>.png, mem() in MB, OUT, Path.
from test_execution_consistency import fixture
plan, inventory = fixture()
plan.steps[0].completed = True
app.inventory = [plan.steps[0].child, inventory[-1]]
app.active_plan = plan
for mode in ("scan", "inventory", "planner", "author"):
    app._select_workspace_mode(mode); app.refresh_plan_status(); qapp.processEvents()
    shot(f"example-{mode}")
print("modes ok", f"{mem()} MB", flush=True)
