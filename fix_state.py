import json
with open('/tmp/orchestra-state/1/state.json', 'r') as f:
    s = json.load(f)
s['status'] = 'in_progress'
s['current_role'] = 'coder'
# Xóa các entry reviewer failed hoặc in_progress
s['phase_history'] = [p for p in s['phase_history'] if p['role'] != 'reviewer']
with open('/tmp/orchestra-state/1/state.json', 'w') as f:
    json.dump(s, f, indent=2)
