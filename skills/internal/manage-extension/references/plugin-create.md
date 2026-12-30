# plugin-create

Inspect `plugin list` for an existing provider and conflicts. Derive only the roles and steps required by the request. For a skill-only plugin use `plugin draft <folder> --role <role>` and complete every generated TODO, including input, method, evidence, failure handling and selection guidance. Preserve existing files. For code, follow the existing plugin manifest and handler contract. Inspect the completed draft using plugin-inspect.md. Creation alone does not register it.

When the request is to have something checked or enforced, read [extension points](extension-points.md) and choose the point before writing the plugin.
