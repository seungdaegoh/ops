# Internal procedure: manage-extension

Manage a plugin and its workflow role skills. A stack provides optional reference materials; a plugin declares roles for Core workflow steps.

## Input
The requested operation, target plugin, role and intended workflow scope.

## Records to read
`plugin list`, `plugin inspect <folder>`, `stack list`, the manifest, role files and ownership rules as applicable.

## Records to write
Only the requested plugin files and registration, using the selected procedure. Preserve work records and unrelated roles.

## Commands
Read the applicable document completely before acting. Paths are relative to this file. If a required file is missing, stop and report its path and reinstall the Core skills. For compound requests follow the relevant documents in order.

| Request | Required instructions |
|---|---|
| Create | [Create](references/plugin-create.md) |
| Inspect | [Inspect](references/plugin-inspect.md) |
| Install | [Install](references/plugin-install.md) |
| Update | [Update](references/plugin-update.md) |
| Remove | [Remove](references/plugin-remove.md) |
| Add role | [Add role](references/role-add.md) |
| Improve role | [Improve role](references/role-improve.md) |
| Configure role | [Configure role](references/role-configure.md) |
| Remove role | [Remove role](references/role-remove.md) |

Use `plugin list` for a list request. Route ordinary stack resources and stack skill changes to manage-stack. Use the existing work procedures for one-time tasks. Explain the result and remaining warnings.

## Ask the user when
The target or required criteria are unclear, and before approving a plugin digest or transferring plan ownership. Never approve on the user's behalf.

## Methods of plugins
For role improvement, follow the existing prepare role and work verification procedures. A plugin method cannot override Core limits or approvals.
