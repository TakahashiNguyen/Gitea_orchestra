# C4 Context Diagram

```plantuml
@startuml
left to right direction
package "External" as EXT {
    actor "User\nGitea Web UI" as USER
    rectangle "Gitea Server\nWebhooks + MCP" as GITEA
}
package "Gitea Orchestra" as SYS {
    rectangle "Orchestra Application" as APP
}

USER -->|Slash Command\n/orchestra ...| GITEA
GITEA -->|POST /webhook| APP
APP -->|MCP Tools| GITEA
APP ..>|Sandbox| SGV[(gVisor\nSandbox)]
@enduml
```

**System Boundary**: Orchestra Application receives webhooks, runs agents in
sandboxes, and acts on Gitea via MCP.
