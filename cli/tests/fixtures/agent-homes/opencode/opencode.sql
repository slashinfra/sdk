CREATE TABLE session_v2 (
  id TEXT PRIMARY KEY,
  directory TEXT NOT NULL,
  title TEXT NOT NULL,
  time_updated INTEGER NOT NULL,
  parent_id TEXT
);
INSERT INTO session_v2 (id, directory, title, time_updated, parent_id) VALUES
  ('ses_fixture_repo', '{{REPO}}', 'Repo OpenCode session', CAST(strftime('%s', 'now') AS INTEGER) * 1000, NULL),
  ('ses_fixture_old', '{{REPO}}', 'Old OpenCode session', (CAST(strftime('%s', 'now') AS INTEGER) - 60 * 86400) * 1000, NULL),
  ('ses_fixture_tmp', '{{TMP}}', 'Temp OpenCode session', CAST(strftime('%s', 'now') AS INTEGER) * 1000, NULL),
  ('ses_fixture_home', '{{HOME}}', 'Home OpenCode session', CAST(strftime('%s', 'now') AS INTEGER) * 1000, NULL),
  ('ses_fixture_child', '{{REPO}}', 'Child OpenCode session', CAST(strftime('%s', 'now') AS INTEGER) * 1000, 'ses_fixture_repo');
