---
name: vector-vein-control-plane
description: Operate VectorVein's Task Agent control plane through the bundled control CLI. Use this Skill before inspecting or changing Skills, MCP servers, Agent profiles, workflows, tasks, or session history.
---

# VectorVein control plane

Use the bundled `task-agent control` command as the supported entry point into
VectorVein itself. The command validates inputs, preserves the existing service
contracts, and returns JSON on stdout. Progress and bounded `<hint>` guidance are
written separately on stderr.

## Start with the current HEAD

Run the exact CLI invocation supplied by the runtime instructions. The source
checkout form is usually:

```text
python "<VectorVein>/backend/cli.py" --workspace "$PWD" task-agent control head
```

The packaged desktop form uses the sibling `VectorVeinCLI` executable. Do not
guess a different database path or edit application databases directly.

`head` returns the runtime connection state, counts, recent tasks, and the
supported intent actions. Use it once at the start of a control-plane task.

## Read with progressive disclosure

Use compact indexes first:

```text
task-agent control list --kind skill --limit 20
task-agent control list --kind mcp --limit 20
task-agent control list --kind agent --limit 20
task-agent control list --kind workflow --limit 20
task-agent control list --kind session --search "text" --limit 20 --visibility all
```

Use `get --lod 0` for a status card, `--lod 1` for a bounded detail view, and
`--lod 2` only for one deliberately selected raw object.

```text
task-agent control get --kind workflow WORKFLOW_ID --lod 1
task-agent control get --kind session TASK_ID --lod 1
task-agent control get --kind skill SKILL_ID --lod 1
```

Task Agent product history is indexed by task ID. A session read is a task
history projection. Legacy sessions remain read-only and cannot be resumed.

## Apply intent actions

Write one JSON object to a file under the current task workspace, then submit
one action. This keeps long Skill and workflow definitions out of shell quoting.

```text
task-agent control act skill.save --input-file inputs/skill.json
task-agent control act skill.import --input-file inputs/import-skill.json
task-agent control act mcp.save --input-file inputs/mcp.json
task-agent control act mcp.test --input-file inputs/mcp-test.json
task-agent control act mcp.tool_enable --input-file inputs/mcp-tool.json
task-agent control act agent.save --input-file inputs/agent.json
task-agent control act workflow.create --input-file inputs/workflow.json
task-agent control act workflow.update --input-file inputs/workflow-update.json
task-agent control act task.inspect --input-file inputs/task-inspect.json
```

The operation input is the same validated object accepted by the corresponding
VectorVein service. `workflow.update` requires `wid`, `data`, and may include
`expected_version`. A version mismatch rejects the whole update. Destructive
operations `skill.delete`, `mcp.delete`, and `workflow.delete` require
`"confirm": true` in the input object.

MCP credentials and private URLs are handled by the backend. Never put a secret
in a prompt, command argument, Skill file, or ordinary output. After saving or
changing an MCP connection, run `mcp.test` before selecting individual tools.

## Snapshot and history rules

Skill, MCP, Agent, and workflow changes affect newly created tasks. Existing
tasks retain their frozen configuration and history. Do not claim that an
existing task gained a capability after a control-plane write.

Use `task.get --lod 1` for a bounded timeline and `task.inspect` for a targeted
diagnostic. Use `--lod 2` only when the user explicitly needs the complete
retained task projection. Never read or rewrite `tasks.db`, `sessions-s1.db`, or
session keys directly.

After every successful write, follow the returned `<hint>` and refresh the
relevant compact catalog before making a dependent selection.
