import json
import base64
import urllib.request

TOKEN = "90afa56b4badb89dd58fbc4636d3be965b71a620"
REPO = "gitea_admin/web-calendar"
BRANCH = "feature/issue-1"
BASE_URL = "http://localhost:3000/api/v1"

def create_file(path, content, message):
    url = f"{BASE_URL}/repos/{REPO}/contents/{path}"
    data = {
        "content": base64.b64encode(content.encode()).decode(),
        "message": message,
        "branch": BRANCH
    }
    # Check if exists to get SHA
    req_check = urllib.request.Request(f"{url}?ref={BRANCH}")
    req_check.add_header("Authorization", f"token {TOKEN}")
    try:
        with urllib.request.urlopen(req_check) as r:
            res = json.load(r)
            data["sha"] = res["sha"]
            print(f"Updating {path}")
    except:
        print(f"Creating {path}")

    req = urllib.request.Request(url, data=json.dumps(data).encode(), method="POST")
    req.add_header("Authorization", f"token {TOKEN}")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req) as r:
            print(f"Success: {path}")
    except Exception as e:
        print(f"Failed: {path}, {e}")

# HTML/CSS/JS for Simple Calendar
html = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Web Calendar</title>
    <link rel="stylesheet" href="style.css">
</head>
<body>
    <div class="calendar-container">
        <header>
            <h2 id="monthDisplay"></h2>
            <div class="nav">
                <button id="prevBtn">&lt;</button>
                <button id="nextBtn">&gt;</button>
            </div>
        </header>
        <div class="weekdays">
            <div>Sun</div><div>Mon</div><div>Tue</div><div>Wed</div><div>Thu</div><div>Fri</div><div>Sat</div>
        </div>
        <div id="calendar" class="days"></div>
    </div>
    <div id="modal" class="modal">
        <div class="modal-content">
            <h3>Add Event</h3>
            <input type="text" id="eventTitle" placeholder="Event Title">
            <button id="saveBtn">Save</button>
            <button id="closeBtn">Close</button>
        </div>
    </div>
    <script src="app.js"></script>
</body>
</html>"""

css = """body { font-family: sans-serif; display: flex; justify-content: center; padding: 20px; background: #f4f4f9; }
.calendar-container { background: #fff; padding: 20px; border-radius: 8px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); width: 350px; }
header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; }
.weekdays { display: grid; grid-template-columns: repeat(7, 1fr); text-align: center; font-weight: bold; margin-bottom: 10px; }
.days { display: grid; grid-template-columns: repeat(7, 1fr); gap: 5px; }
.days div { aspect-ratio: 1; display: flex; align-items: center; justify-content: center; cursor: pointer; border-radius: 4px; transition: background 0.2s; }
.days div:hover { background: #e0e0e0; }
.days .today { background: #007bff; color: #fff; }
.days .has-event { border-bottom: 3px solid #ff4757; }
.modal { display: none; position: fixed; z-index: 1; left: 0; top: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.5); }
.modal-content { background: #fff; margin: 15% auto; padding: 20px; width: 300px; border-radius: 8px; }"""

js = """const calendar = document.getElementById('calendar');
const monthDisplay = document.getElementById('monthDisplay');
let nav = 0;
let clicked = null;
let events = localStorage.getItem('events') ? JSON.parse(localStorage.getItem('events')) : [];

function load() {
    const dt = new Date();
    if (nav !== 0) dt.setMonth(new Date().getMonth() + nav);
    const day = dt.getDate();
    const month = dt.getMonth();
    const year = dt.getFullYear();
    const firstDayOfMonth = new Date(year, month, 1);
    const daysInMonth = new Date(year, month + 1, 0).getDate();
    const dateString = firstDayOfMonth.toLocaleDateString('en-us', { weekday: 'long', year: 'numeric', month: 'numeric', day: 'numeric' });
    const paddingDays = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'].indexOf(dateString.split(', ')[0]);
    monthDisplay.innerText = dt.toLocaleDateString('en-us', { month: 'long' }) + ' ' + year;
    calendar.innerHTML = '';
    for(let i = 1; i <= paddingDays + daysInMonth; i++) {
        const daySquare = document.createElement('div');
        if (i > paddingDays) {
            const dayNum = i - paddingDays;
            daySquare.innerText = dayNum;
            const eventForDay = events.find(e => e.date === `${month+1}/${dayNum}/${year}`);
            if (i - paddingDays === day && nav === 0) daySquare.classList.add('today');
            if (eventForDay) daySquare.classList.add('has-event');
            daySquare.onclick = () => { clicked = `${month+1}/${dayNum}/${year}`; document.getElementById('modal').style.display='block'; };
        } else {
            daySquare.style.visibility = 'hidden';
        }
        calendar.appendChild(daySquare);
    }
}
document.getElementById('nextBtn').onclick = () => { nav++; load(); };
document.getElementById('prevBtn').onclick = () => { nav--; load(); };
document.getElementById('saveBtn').onclick = () => {
    if (document.getElementById('eventTitle').value) {
        events.push({ date: clicked, title: document.getElementById('eventTitle').value });
        localStorage.setItem('events', JSON.stringify(events));
    }
    document.getElementById('modal').style.display='none';
    load();
};
document.getElementById('closeBtn').onclick = () => { document.getElementById('modal').style.display='none'; };
load();"""

create_file("index.html", html, "feat: add index.html")
create_file("style.css", css, "feat: add style.css")
create_file("app.js", js, "feat: add app.js")
