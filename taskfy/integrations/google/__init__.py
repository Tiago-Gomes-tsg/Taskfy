"""Google with the person's own app: Calendar, the important mail of Gmail and backups on Drive.

Rules that shaped this, read in December 2026 at developers.google.com and support.google.com:
- Each part asks only for its own access, and the person may refuse one of them on Google's page.
- `gmail.metadata` gives who wrote and the subject, never the text of the mail. It cannot send, change or delete, and
  it does not accept a search (`q`), so mail is chosen by its labels.
- `calendar.events.owned` reaches only the calendars that the person owns.
- An app of the "Personal" kind works only for its owner, without review and without the warning of an unverified app.
  In an "External" app that is still "Testing", the access ends after seven days.
- The secret of an app for computers is not treated as a secret by Google, but the sign in needs it.
- Phones use another kind of credential and never this one. See celular/src/google.js.
"""
