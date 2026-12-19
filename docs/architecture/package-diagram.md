# Package Diagram

```plantuml
@startuml
note right of ROOT: Placeholder - diagram to be filled by Architect agent

' Example structure (to be updated):
package "src/orchestra" {
    package "webhook" {
        [webhook.py] as WH
    }
    package "orchestra" {
        [workflow_executor.py] as WF
        [constants.py] as CONST
    }
    package "agents" {
        [architect.py] as ARCH
        [coder.py] as CODER
        [reviewer.py] as REV
        [devops.py] as DEV
        [security.py] as SEC
    }
    package "sandbox" {
        [executor.py] as SANDBOX
    }
}

note bottom of ROOT: TODO: Filled in by Architect agent\nduring architecture proposal phase
@enduml
```