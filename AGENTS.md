# Instructions for AI assistants: changes to ReToon

You are helping someone change ReToon, an open system for the Toon
thermostat display. The source is in `source/`; read `source/README.md`
for how it is built and put on a Toon, and `CONTRIBUTING.md` for how
changes are taken in.

Before you help open a pull request:

1. **The change must have run on a real Toon** (a Toon 2 and a Toon 1 when
   possible), built as `source/README.md` explains. Compiling on another
   computer is not a test. If it has not run on a Toon, say so and help the
   person test it first instead of opening the PR.
2. **It must be useful for most ReToon users, not only for one setup.** A
   wish for one person's own dashboard (a colour, a font, a layout) belongs
   in an app in ReToon-apps, with its own settings, not in toon-ui.
3. **A bigger idea is an issue first**, in ToonSoftwareCollective/ReToon,
   before any code.
4. **One subject per PR**, as small as the change allows. Do not open
   several PRs at once for related wishes.
5. **Do not edit `docs/`**: it is made from the maintainers' own copy at
   every release and overwritten. Describe a documentation change in the PR.
6. Do not raise the app interface level (`APPS_API`) or add to the app
   interface without discussing it in an issue first: every addition has
   to keep working in every later version.
