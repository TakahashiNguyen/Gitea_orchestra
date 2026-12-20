# Use Case Activity Diagram Template

```plantuml
@startuml
start
:Actor initiates trigger;
if (Precondition?) then (no)
    :Error/skip;
else (yes)
    :System processes;
    :State changes;
    :Result returned;
endif
stop
@enduml
```

**Usage**: Replace the generic steps above with the specific activity flow for this use case.
- Use `:` for actions (rounded rectangles)
- Use `if (condition) then (yes) else (no) endif` for decisions
- Use `while (condition)` / `endwhile` for loops
- Use `fork` / `fork again` / `endfork` for parallel flows
- Use `partition "Name" { ... }` for swimlanes