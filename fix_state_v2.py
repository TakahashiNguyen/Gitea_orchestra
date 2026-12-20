import json
with open('/tmp/orchestra-state/1/state.json', 'r') as f:
    s = json.load(f)

# Reset về trạng thái đang chờ DevOps approve (vì đã có Coder code và Reviewer review)
s['status'] = 'awaiting_approval'
s['current_role'] = 'devops'
s['pr_number'] = 2

# Cleanup phase history
s['phase_history'] = [
    {"role": "architect", "status": "completed", "started_at": "2026-12-20T02:51:44Z", "completed_at": "2026-12-20T02:51:45Z"},
    {"role": "coder", "status": "completed", "started_at": "2026-12-20T03:01:00Z", "completed_at": "2026-12-20T03:01:30Z", "pr_number": 2},
    {"role": "reviewer", "status": "completed", "started_at": "2026-12-20T03:01:31Z", "completed_at": "2026-12-20T03:01:45Z"},
    {"role": "devops", "status": "in_progress", "started_at": "2026-12-20T03:01:46Z"}
]

with open('/tmp/orchestra-state/1/state.json', 'w') as f:
    json.dump(s, f, indent=2)
