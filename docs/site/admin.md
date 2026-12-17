# Administer Evergreen Theme

## Open Administration

1. Follow [Install Evergreen Theme](install.md) and configure a bootstrap administrator.
2. On the author homepage, choose **Sign in to create** and enter the bootstrap credentials. If the site is open or creation is paused, choose **Explore the library → Sign in to an account**.
3. Open **Administration** from the theme library. Use **Accounts** to manage named users, **Site settings** to choose when creation and publication are allowed, and **Theme review** to review publication requests.

If you use the instance password and see a username field, leave it blank. Administration is available on the author hostname. A hostname mapped to a public theme serves that theme and its files.

## Give someone access

Under **Accounts → Add account**, enter a username and a strong initial password. Give an **Author** access to their own themes. An **Administrator** can manage accounts, library settings and all themes, including drafts and guest themes. Share the credentials privately. Ask the recipient to sign in from the author homepage.

For a managed account, change its role with **Save role**, disable or re-enable access, or open **Reset password** and save a new password. Role and password changes require the affected user to sign in again. Disabling keeps the themes in the library and makes the account unavailable at sign-in. An administrator can still manage those themes. To change a configuration account or the bootstrap password, update deployment configuration and recreate the application container using the same volume.

## Choose who can create

The deployment setting `EVERGREEN_ACCESS` controls whether people need to sign in. The default `locked` mode requires an account to create a theme. In `open` mode, visitors on the author hostname can create themes without an account. Their work belongs to that browser session. To continue an unsigned theme, return in the same browser without clearing cookies. If the session is lost, ask an administrator to help recover the saved work.

Use **Site settings** to pause creation for authors and guests while maintaining access to existing themes. Administrators can still create themes. The dashboard setting is saved to the library and takes precedence over the deployment default `EVERGREEN_CREATION_ENABLED`.

## Choose how themes become public

| Policy | What authors see |
| --- | --- |
| **Private only** | Saved themes are hidden from guests, including themes that previously appeared in public. An owner or administrator can also make a previously published theme private permanently. If you later lift Private only, prior publications can reappear. |
| **Author choice** | Themes start private. An owner or administrator can publish a theme or make it private. |
| **Administrator approval** | Authors request publication from Studio. Administrators review the request and decide whether to publish. |
| **Public by default** | Newly created themes immediately appear publicly, with a notice above the creation form. Existing drafts retain their privacy. An owner or administrator can make the theme private. |

The dashboard policy takes precedence over `EVERGREEN_PUBLICATION`, which defaults to `author-choice`. Setting names for deployment are `private-only`, `author-choice`, `admin-approval` and `all-public`.

For a pending request, open **Administration → Theme review** and find it under **Needs approval**. Use **Preview** to inspect the saved theme and **Edit theme** to review the wallpaper choices. Approve to make it public, or reject to return it to a private draft. Under **Administrator approval**, when an author saves a change to an already public theme, the updated theme goes back to review and the public link is unavailable until it is approved again.

Publishing shares the theme's palette, preview, design guide and export files. The author separately selects each wallpaper and records a credit or ownership statement. From a signed-out browser, check the theme preview and any intended wallpaper links. To withdraw access, unpublish the theme or clear the relevant wallpaper choice and save.

## Back up settings and accounts

The application saves managed accounts, policy overrides, themes and photos together in the library's SQLite volume. Preserve the volume when upgrading and keep the same `SECRET_KEY` if existing sessions should remain usable. See [Retain your library](install.md#retain-your-library).
