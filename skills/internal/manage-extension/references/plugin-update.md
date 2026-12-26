# plugin-update

## An update the user brought in (for example after `git pull`)

Look at `plugin list`.

- Active: nothing to do. If a command printed that the plugin was updated, tell the user in one sentence.
- Broken: run `plugin inspect <folder>`. `since_approval` names the files that were added, changed or removed, and in `wider` any step, point or role it newly takes part in. Say in plain words what changed and why it did not apply by itself (`reason`), then ask for the approval and go on with steps 2 to 5 of plugin-install.md. Offer to approve later updates too when that is not on yet.

When the user no longer wants updates to apply on their own, run `plugin inspect` and `plugin add <folder> --approve <sha256> --no-follow-updates`.

## A change you make

Check the current registration and active work before changing a plugin. Work on a separate copy and preserve the original. Inspect and test the copy, show the difference and obtain approval. Apply approved changes, inspect the original again, and obtain approval of its new digest before `plugin add`. Verify the active registration. If validation or approval fails, keep the original. If application fails, restore the preserved files and verify the prior registration; report any failure to restore.
