# Contributing to ReToon

Thanks for wanting to help! Changes to ReToon go as pull requests on the
source in `source/`. They are tested and taken into a release by the
maintainers; the PR is then closed with a note on what was included.

Before you open a pull request:

- **Run it on a real Toon.** Build an image as `source/README.md` explains
  and put it on a Toon; on a Toon 2 and a Toon 1 if you can. A build on
  another computer does not show what a change does on the screen, and
  testing every PR on our own test units takes a lot of time. Say in the
  PR which Toon(s) you tested on and what you checked.
- **Make it useful for most ReToon users, not only for your own setup.**
  Something for your own dashboard usually fits better in an app
  ([ReToon-apps](https://github.com/ToonSoftwareCollective/ReToon-apps)),
  with its own settings.
- **For a bigger idea, open an issue first**
  ([ReToon issues](https://github.com/ToonSoftwareCollective/ReToon/issues)),
  so we can discuss whether and how it fits before you put work into it.
- **One subject per PR**, and keep it as small as the change allows.

The `docs/` folder is made from the maintainers' own copy at every release;
changes there are overwritten. Describe a documentation change in the PR
instead, and it is taken over in the right place.
