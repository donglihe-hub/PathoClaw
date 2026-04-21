# PathClaw QuPath Bridge

This directory contains the Groovy sources for the PathClaw QuPath extension. The Python installer compiles these files with QuPath's embedded Groovy runtime and packages them into a local extension jar.

The bridge exposes a bounded localhost HTTP API for:

- `app.*`
- `viewer.*`
- `annotations.*`
- `project.save`

The extension never executes arbitrary Groovy or Java snippets from the Python side.
