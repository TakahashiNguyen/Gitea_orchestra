# C4 Component Diagram (Role Internals)

```plantuml
@startuml
package "Role Agent (per phase)" as ROLE {
    rectangle "Propose Mode\nread-only MCP tools" as PROP
    rectangle "Apply Mode\nwrite MCP tools" as APPLY
    rectangle "Claude Code SDK\nclaude-code-sdk Python" as SDK
    rectangle ".claude/prompts/<role>.md" as PROMPT
}

PROP -->|loads| SDK
APPLY -->|loads| SDK
SDK -->|reads| PROMPT
SDK -->|calls| PROP
SDK -->|calls| APPLY
@enduml
```
