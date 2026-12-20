import json
import re

output = """
```json
{
  "implementation_plan": ["Init web project", "Create index.html", "Create style.css", "Create app.js"],
  "file_list": ["index.html", "style.css", "app.js"],
  "test_strategy": {
    "unit_tests": [],
    "integration_tests": [],
    "e2e_tests": []
  }
}
```
"""

def extract(output):
    match = re.search(r"```(?:json)?\s*\n(.*?)\n```", output, re.DOTALL)
    if match:
        print("Found group 1")
        return match.group(1).strip()
    match = re.search(r"\{.*\}", output, re.DOTALL)
    if match:
        print("Found whole match")
        return match.group(0).strip()
    return output.strip()

print(json.loads(extract(output)))
