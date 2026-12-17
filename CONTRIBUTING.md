# Contributing to Evergreen Theme

Use GitHub Issues for defects and proposals. Include a short reproduction, the expected behavior and what happened. For rendering or export issues, name the browser or target app, the selected appearance and the file format. Use disposable images and settings in examples.

## Prepare a pull request

- Keep each change focused. Use a Conventional Commit title for the pull request and the corresponding squash commit. Write it as a user-visible result where possible, such as `fix(downloads): remember the selected file when switching appearance`.
- Explain what changes and why, how it was tested, and any effect on existing themes, file formats, API clients or configuration. Include a concise migration or recovery note when users need to take action.
- Run the checks in [local development](README.md#develop-locally). Walk the affected flow with a keyboard and in Light and Dark. Use a temporary data directory to test saved themes or photos.
- Wait for **Conventional title** and **Test and build** and the required review before squash merging. Keep the PR title as the squash subject. For a breaking change, put `!` in the title and include the migration in the PR description. Add a `BREAKING CHANGE:` footer to the squash body when that context should appear in the release notes.

## Versioning and release notes

The first public release is **1.0.0**. Evergreen Theme follows Semantic Versioning for the documented API, supported file/export contracts and documented installation and data compatibility. [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html)

| PR and commit type | Default release effect | Example |
| --- | --- | --- |
| `fix`, `perf`, `revert` | Patch | Keep the selected archive member when switching appearance. |
| `feat` | Minor | Add an export format while keeping existing ones. |
| Type with `!` or `BREAKING CHANGE:` footer | Major | Remove a documented API response field or require a new setting for previously valid installs. |
| `docs`, `test`, `chore`, or other maintenance type | No release unless marked breaking | Clarify existing backup instructions. |

For example, a breaking PR might use the title `feat(api)!: replace the documented roles object`. Explain the migration in a footer such as `BREAKING CHANGE: Read theme colors from palette instead of roles.` in the squash message. A visual improvement that preserves the documented interface is classified by what users gain or what was fixed. [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/)

Release Please opens a release PR after qualifying changes merge. Review the version and the Markdown notes. Explain what changed for users and show the action to take for a breaking change or migration. The release PR updates [the Releases page Markdown](docs/site/releases.md). After its reviewed merge and successful verification on `main`, the release workflow creates the GitHub release and Git tag and builds the container from that tagged commit. For release `v1.0.0`, the image tag is `ghcr.io/<owner>/<repo>:1.0.0`. Use the exact numeric image tag for repeatable installs. The Pages workflow updates the hosted guide if enabled.

If publishing a released image fails, run **Release** from `main` with `image_tag` set to the existing Git release tag, for example `v1.0.0`. Check the image and release before changing repository settings or attempting another release.

## Maintainer setup on GitHub

1. Set the repository default branch to `main`. Under **Settings → General → Pull Requests**, enable squash merging and choose **Pull request title** as the default squash message. Configure the ruleset for `main` to require a pull request and **Conventional title** and **Test and build** after those checks have appeared on GitHub. Confirm an approving reviewer is available when the ruleset requires one. [Squash merge settings](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/configuring-commit-squashing-for-pull-requests) · [Rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository)
2. Under **Settings → Actions → General → Workflow permissions**, select **Allow GitHub Actions to create and approve pull requests** so the release workflow can open its pull request. A maintainer may have to approve the check runs on the generated release PR. Keep normal human review before merging. [Workflow settings](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository)
3. Enable release automation by adding the repository Actions variable `ENABLE_RELEASES` with value `true` when release publishing is approved. If this is after the first push, run **Release** from `main` with `image_tag` empty to open the first release pull request. The workflow uses the repository’s built-in GitHub Actions token. GitHub Container Registry uses the release workflow's package permissions. Verify the new package's visibility and repository access if readers should be able to pull the image without signing in.
4. To publish the static guide, make **GitHub Actions** the Pages publishing source and set the repository variable `ENABLE_PAGES` to `true`. Verify the Releases page after the first successful run. [GitHub Pages publishing source](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-a-github-pages-site)
