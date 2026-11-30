The current folder is Rocket.Chat, an open-source team chat (TypeScript, Meteor, React, MongoDB). Implement the
feature specified in `SPEC.md`, in the server, the web client and the REST API, with tests.

Setup:

- Everything is installed and built (`yarn install` and `yarn build` have run). There is no internet access.
- Start the app with `cd apps/meteor && yarn dev`: the server with its own MongoDB, and the web client at
  http://localhost:3000. With `ADMIN_USERNAME=admin ADMIN_PASS=password ADMIN_EMAIL=admin@example.com
  OVERWRITE_SETTING_Show_Setup_Wizard=completed` set, an admin user exists and the setup wizard is skipped.
- Playwright and Chromium are installed for browser tests.

Follow the repository's conventions (`AGENTS.md`, `docs/`). Your changes are collected from the working tree when
you finish; committing is optional. You have about 90 minutes.
