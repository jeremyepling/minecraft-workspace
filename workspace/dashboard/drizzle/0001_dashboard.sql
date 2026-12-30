CREATE TABLE dashboard_releases (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  revision TEXT NOT NULL,
  digest TEXT NOT NULL,
  created INTEGER NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('trial','live','rollback')),
  body TEXT
);
