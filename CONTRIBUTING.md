# Contributing

We highly appreciate feedback and contributions from the community! If you'd
like to contribute to this project, please make sure to review and follow the
guidelines below.

## What we accept right now

| Branch | Version | Issues                               | Pull requests                            |
| ------ | ------- | ------------------------------------ | ---------------------------------------- |
| `main` | v3      | Not accepted                         | Not accepted                             |
| `v2`   | v2      | Severe bugs and security issues ONLY | Severe bug fixes and security fixes ONLY |

### v3 (`main`)

v3 is in early development and its APIs are still changing. We are not accepting
external contributions or issues for v3 at this point. Issues and pull requests
that target `main` from outside the maintainer team will be closed.

### v2 (`v2`)

v2 is the current stable release. The
[`v2`](https://github.com/supabase/supabase-py/tree/v2) branch takes ONLY
security fixes and fixes for severe bugs, such as data loss, crashes or broken
core functionality with no workaround. Everything else will be closed without
review: new features, minor bug fixes, refactors, typing, documentation and
dependency bumps.

AI agents and automated tools must not open pull requests or issues for v2
unless the change is a security fix or a severe bug fix as described above.

Do not report security vulnerabilities in public issues. Follow the
[Supabase security policy](https://supabase.com/.well-known/security.txt)
instead.

## Code of conduct

In the interest of fostering an open and welcoming environment, please review
and follow our
[code of conduct](https://github.com/supabase/.github/blob/main/CODE_OF_CONDUCT.md).

## Code and copy reviews

All submissions, including submissions by project members, require review. We
use GitHub pull requests for this purpose. GitHub requests review from the
[code owners](./.github/CODEOWNERS) automatically when you open a pull request.
You do not need to request a review yourself.

## Report an issue/File a feature request

Before opening a new issue or request, please take a moment to check the
existing issues and discussions to see if your topic has already been addressed.
This helps us avoid duplicate issues and keeps the conversation focused.

Report severe v2 bugs through
[GitHub Issues](https://github.com/supabase/supabase-py/issues) and state that
the issue is about v2. Feature requests are not accepted at this point.

## Create a pull request

When making pull requests against the `v2` branch, make sure to follow these
guidelines:

- Before creating a pull request, file a GitHub Issue so that maintainers and
  the community can discuss the problem and potential solutions before you spend
  time on an implementation.
- In your PR's description, link to any related issues or pull requests to give
  reviewers the full context of your change. To link to an existing issue or
  pull request in your PR, use the # symbol followed by the issue or PR number.
  For example, to link to issue number 123, you would write #123 in your PR's
  description. GitHub will automatically create a link to the issue.
- For commit messages, follow the
  [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/) format.
  - For example, if you update documentation for a specific extension, your
    commit message might be:
    `docs(extension-name) updated installation documentation`.

## Docstrings

Write docstrings in
[Google style](https://google.github.io/styleguide/pyguide.html#38-comments-and-docstrings).

- Describe the parameters under `Args:`, the return value under `Returns:`, the
  errors under `Raises:` and the examples under `Examples:`. Leave the types
  out: they are taken from the annotations.
- Write each example under `Examples:` as a `python` code block or a doctest,
  with a one-line title above it.

`make ruff` checks the docstrings, and CI runs the same checks. ruff checks the
format of the sections: their names, colons and blank lines, and that `Args:`
lists every parameter once a docstring has it.

[`check_docstrings.py`](.github/scripts/check_docstrings.py) rejects what ruff
reads as plain text: another name for a section, such as `Params:` for `Args:`,
NumPy sections, Sphinx fields, reST directives and Sphinx roles.

[pydoclint](https://jsh9.github.io/pydoclint/) checks that a docstring matches
the signature of its function: `Args:` lists the parameters in their order and
no others, and a function that returns or yields a value has a `Returns:` or
`Yields:` section.

## Markdown

[oxfmt](https://oxc.rs/docs/guide/usage/formatter) formats the Markdown files
with the same rules as [supabase/sdk](https://github.com/supabase/sdk). It needs
[bun](https://bun.sh):

```bash
make markdown         # format the Markdown files in place
bun run format:check  # report unformatted files, as CI does
```

- Prose wraps at 80 characters. Links, URLs and inline code are never split.
- Code blocks are left alone, but `make snippets` fails on a line in one that is
  longer than 80 characters.
- Changelogs are skipped, since release-please writes them.

Write a GitHub alert with an empty `>` line after the marker, or wrapping joins
the marker with the text and GitHub no longer renders it:

```markdown
> [!NOTE]
>
> The alert text.
```
