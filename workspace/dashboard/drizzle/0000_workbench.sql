CREATE TABLE snapshots (id INTEGER PRIMARY KEY, version INTEGER NOT NULL, body TEXT NOT NULL);
--> statement-breakpoint
CREATE TABLE daily_usage (day TEXT PRIMARY KEY, requests INTEGER NOT NULL);
