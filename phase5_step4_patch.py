"""Apply Phase 5 Step 4 to the existing dashboard.html, preserving other features."""
from pathlib import Path
import re
import shutil
import sys

path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('app/templates/admin/dashboard.html')
if not path.is_file():
    sys.exit(f'ERROR: Dashboard template not found: {path}')
original = path.read_text(encoding='utf-8')
s = original

def replace_once(pattern, replacement, label):
    global s
    s, n = re.subn(pattern, lambda _: replacement, s, count=0, flags=re.S)
    if n != 1:
        sys.exit(f'ERROR: Expected one {label} match; found {n}. No file changed.')

# The first monitoring controller already owns the only health request.
replace_once(
    r'(\s+renderReport\(report\);)(\s+\}\s*catch \(error\) \{)',
    '\\1', 'placeholder') if False else None
# Publish each successful health response to the incident controller.
replace_once(
    r'(\s+renderReport\(report\);)(\s+\}\s*catch \(error\) \{)',
    '\n            window.dispatchEvent(new CustomEvent("monitor-health-update", { detail: report }));\n'
    '            window.latestMonitorHealth = report;\n'
    '        } catch (error) {',
    'health report publishing',
)
# Publish failures as unavailable, without making another request.
replace_once(
    r'(\s+showUnavailable\(\s*"Unable to retrieve system health\."\s*,\s*"unknown"\s*\);)(\s+\}\s*finally \{)',
    '\n            showUnavailable("Unable to retrieve system health.", "unknown");\n'
    '            const unavailable = { available: false, overall_status: "unknown" };\n'
    '            window.latestMonitorHealth = unavailable;\n'
    '            window.dispatchEvent(new CustomEvent("monitor-health-update", { detail: unavailable }));\n'
    '        } finally {',
    'health failure publishing',
)
# Remove the incident controller's duplicate health URL constant.
replace_once(
    r'\n\s*const healthUrl = "\{\{ url_for\(\'admin\.admin_system_health\'\) \}\}";',
    '',
    'duplicate health URL',
)
# Replace both fetches and health-specific handling in the incident refresh.
replace_once(
    r'\s*const \[incidentResponse, healthResponse\] = await Promise\.all\(\[.*?\]\);\s*'
    r'if \(!incidentResponse\.ok \|\| !healthResponse\.ok\) throw new Error\("API unavailable"\);\s*'
    r'const \[incidents, health\] = await Promise\.all\(\[.*?\]\);\s*'
    r'renderHistory\(incidents\);\s*'
    r'if \(!health\.available\) \{.*?\}\s*else \{.*?\}\s*'
    r'(?=\} catch \(error\) \{)',
    '\n            const response = await fetch(incidentsUrl, {\n'
    '                credentials: "same-origin", cache: "no-store",\n'
    '                headers: { Accept: "application/json" }\n'
    '            });\n'
    '            if (!response.ok) throw new Error("Incident API unavailable");\n'
    '            renderHistory(await response.json());\n'
    '        ',
    'incident duplicate health request',
)
# Incident request failure must not erase independently known health status.
replace_once(
    r'(\s+summary\.textContent = "Unable to retrieve incident history\.";)\s*'
    r'currentState\.textContent = "Current monitoring status unavailable\.";\s*'
    r'currentState\.className = "incident-current-state unknown";',
    '\n            summary.textContent = "Unable to retrieve incident history.";',
    'incident error handling',
)
# Insert event-driven health state rendering immediately before incident refresh.
replace_once(
    r'(\s+async function refreshIncidents\(\) \{)',
    '''
    function renderCurrentHealth(health) {
        if (!health || health.available !== true) {
            const stale = health && health.overall_status === "stale";
            currentState.textContent = stale
                ? "Current monitoring: STALE — monitoring may have stopped."
                : "Current monitoring: UNAVAILABLE.";
            currentState.className = "incident-current-state " + (stale ? "stale" : "unknown");
            return;
        }
        const status = String(health.overall_status || "unknown").toLowerCase();
        currentState.textContent = "Current monitoring: " + status.toUpperCase();
        currentState.className = "incident-current-state " +
            (status === "healthy" ? "healthy" : status === "unknown" ? "unknown" : "stale");
    }

    window.addEventListener("monitor-health-update", function (event) {
        renderCurrentHealth(event.detail);
    });
    if (window.latestMonitorHealth) renderCurrentHealth(window.latestMonitorHealth);

    async function refreshIncidents() {''',
    'shared health listener',
)
if 'fetch(healthUrl' not in s:
    sys.exit('ERROR: Main health polling unexpectedly missing; no file changed.')
if s.count('fetch(healthUrl') != 1:
    sys.exit('ERROR: Expected exactly one health fetch after patch; no file changed.')
if 'fetch(incidentsUrl' not in s:
    sys.exit('ERROR: Incident fetch missing; no file changed.')
backup = path.with_name(path.name + '.before_phase5_step4.bak')
if backup.exists():
    sys.exit(f'ERROR: Backup already exists; refusing to overwrite: {backup}')
shutil.copy2(path, backup)
path.write_text(s, encoding='utf-8')
print(f'Updated: {path}')
print(f'Backup:  {backup}')
print('Verified: one dashboard health fetch and one incident fetch remain.')
