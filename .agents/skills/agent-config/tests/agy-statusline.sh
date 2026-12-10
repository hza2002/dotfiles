#!/bin/sh
set -eu
root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
python3 - "$root/agent-config/.gemini/antigravity-cli/statusline.sh" <<'PY'
import json, os, pathlib, subprocess, sys, tempfile
with tempfile.TemporaryDirectory() as tmp:
    settings = pathlib.Path(tmp) / "settings.json"
    settings.write_text('{"toolPermission":"always-proceed"}')
    idle = subprocess.check_output([sys.argv[1],settings], input=b'{"agent_state":"idle","terminal_width":100}').decode()
    assert "模型加载中 |  默认 YOLO" in idle, idle
    for width in (240, 110, 80, 48, 38, 30, 18):
        for fields, expected in [({}, "默认 YOLO"), ({"cycle_mode":"plan"}, "plan"),
                ({"cycle_mode":"plan","tool_confirmation_pending":True}, "待批准")]:
            data = {"model":{"display_name":"Gemini Hydrogen"}, "terminal_width":width,
                    "context_window":{"used_percentage":38},
                    "quota":{"gemini-5h":{"remaining_fraction":0.36},"gemini-weekly":{"remaining_fraction":0.72}}, **fields}
            rows = subprocess.check_output([sys.argv[1],settings], input=json.dumps(data),
                text=True,env=dict(os.environ,NO_COLOR="",AGY_POWERLINE_COLOR="truecolor")).splitlines()
            assert 1 <= len(rows) <= 2 and expected in rows[0], rows
            if width in (38,48):
                assert "Hydrogen" in rows[0] and "38.0%" in rows[0], rows
                assert all(value in rows[1] for value in ("5h", "36.0%", "7d", "72.0%")), rows
            if width == 240:
                assert len(rows) == 1 and "72" in rows[0] and "36" in rows[0], rows
                assert rows[0].count("|") >= 4, rows
            if width==110:
                assert len(rows) == 2 and "72" in rows[1], rows
                assert all(icon in rows[0] for icon in ("","","")) and "" in rows[1], rows
print("Classic glyph and permission checks passed")
PY
