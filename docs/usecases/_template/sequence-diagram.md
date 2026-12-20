# Use Case Sequence Diagram Template

```plantuml
@startuml
actor "Actor" as ACTOR
participant "System" as SYS

ACTOR -> SYS : trigger/action
SYS -> SYS : internal processing
SYS -> ACTOR : response/result

@enduml
```

**Usage**: Replace participants and messages with the specific sequence for this use case.
- `actor "Name" as ALIAS` for external actors
- `participant "Name" as ALIAS` for system components
- `ALIAS1 -> ALIAS2 : message` for synchronous call
- `ALIAS1 --> ALIAS2 : response` for return
- `ALIAS1 ->> ALIAS2 : async` for async
- `note left/right of ALIAS: text` for annotations
- `alt Condition` / `else` / `end` for alternatives
- `loop Condition` / `end` for loops
- `par` / `and` / `end` for parallel