"""Values are always passed as ? parameters, never put into the text."""

# user.db is the learner's own and never rebuilt.
# Each step changes an existing table of user.db, which keeps the learner's records: step n takes a database from
# version n to n + 1 (PRAGMA user_version), and USER_SCHEMA always describes the version after the last step.
MIGRATIONS: tuple[str, ...] = (
    "ALTER TABLE review ADD COLUMN objection TEXT",  # 1
)
VERSION = "PRAGMA user_version"
SET_VERSION = "PRAGMA user_version = {}"  # a pragma takes no parameters
ANY_TABLE = "SELECT 1 FROM sqlite_master WHERE type = 'table'"
CHECK = "PRAGMA quick_check(1)"
LEARNED_EVER = "SELECT COUNT(*) FROM progress"
MAIN_FILE = "SELECT file FROM pragma_database_list WHERE name = 'main'"  # '' in memory
USER_SCHEMA = """
CREATE TABLE IF NOT EXISTS setting (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS my_entry (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL DEFAULT 'sentence', en TEXT NOT NULL UNIQUE, zh TEXT NOT NULL,
  gap TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
  origin TEXT NOT NULL,
  created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS progress (
  entry_id TEXT PRIMARY KEY, step TEXT NOT NULL,
  first_seen TEXT NOT NULL, last_seen TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS wanted (entry_id TEXT PRIMARY KEY, at TEXT NOT NULL);  -- picked by the learner to study
CREATE TABLE IF NOT EXISTS skill (      -- FSRS memory state; can be rebuilt from review
  entry_id TEXT NOT NULL, skill TEXT NOT NULL, card TEXT NOT NULL, due TEXT NOT NULL,
  lapses INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (entry_id, skill));
CREATE INDEX IF NOT EXISTS skill_due ON skill (due);
CREATE TABLE IF NOT EXISTS review (     -- every answer, append only
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, entry_id TEXT NOT NULL,
  exercise TEXT NOT NULL,
  skill TEXT,
  grade TEXT,
  mistakes INTEGER NOT NULL DEFAULT 0, hints INTEGER NOT NULL DEFAULT 0, ms INTEGER NOT NULL DEFAULT 0,
  answer TEXT, elapsed_days REAL,
  outcome TEXT NOT NULL,          -- only an answered row's grade, mistakes and hints say anything
  objection TEXT);                -- the learner's word that a verdict of wrong was not
CREATE INDEX IF NOT EXISTS review_entry ON review (entry_id, skill);
CREATE TABLE IF NOT EXISTS confusion (
  entry_id TEXT NOT NULL, other_id TEXT NOT NULL, n INTEGER NOT NULL, last_at TEXT NOT NULL,
  PRIMARY KEY (entry_id, other_id));
CREATE TABLE IF NOT EXISTS report (entry_id TEXT PRIMARY KEY, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS turn (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, kind TEXT NOT NULL,
  heard TEXT NOT NULL, reply TEXT NOT NULL DEFAULT '', voice INTEGER NOT NULL,
  asr_ms INTEGER, first_sound_ms INTEGER, misheard INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS unremembered (  -- chat turns not yet gone through for facts about the learner
  turn_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS correction (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, heard TEXT NOT NULL, corrected TEXT NOT NULL,
  vote TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS article (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL,
  lang TEXT NOT NULL,
  created_at TEXT NOT NULL, read_at TEXT,
  view TEXT NOT NULL DEFAULT 'both');
CREATE TABLE IF NOT EXISTS paragraph (
  article_id INTEGER NOT NULL, n INTEGER NOT NULL,
  source TEXT NOT NULL,
  target TEXT,
  model TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (article_id, n)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS article_term (
  article_id INTEGER NOT NULL, term TEXT NOT NULL, translation TEXT NOT NULL, n INTEGER NOT NULL,
  PRIMARY KEY (article_id, term)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS correction_tag (correction_id INTEGER PRIMARY KEY, kind TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS observation (  -- append only: what the learner said about themselves, as the model read it
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, turn_id INTEGER, slot TEXT NOT NULL, value TEXT NOT NULL,
  status TEXT NOT NULL, date TEXT NOT NULL DEFAULT '', quote TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS memory_decision (  -- append only: the learner's answers and what they had forgotten
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, kind TEXT NOT NULL, observation_id INTEGER,
  slot TEXT NOT NULL DEFAULT '', value TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS chat_topic (  -- append only: what each chat opened with; a turn's id under said
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, slot TEXT NOT NULL, value TEXT NOT NULL);  -- '': nothing known
CREATE TABLE IF NOT EXISTS model_call (  -- no text: what was said is in turn, correction and paragraph
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, task TEXT NOT NULL, model TEXT NOT NULL,
  outcome TEXT NOT NULL, attempts INTEGER NOT NULL, ms INTEGER NOT NULL, first_ms INTEGER,
  sent INTEGER NOT NULL, received INTEGER NOT NULL);
"""

# content.db is rebuilt by scripts/content/build.py and read only by the app.
CONTENT_SCHEMA = """
CREATE TABLE entry (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  en TEXT NOT NULL,
  zh TEXT NOT NULL,
  ipa TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '',
  forms TEXT NOT NULL DEFAULT '',
  rank INTEGER NOT NULL DEFAULT 999999,
  reviewed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE sense (entry_id TEXT NOT NULL, n INTEGER NOT NULL, pos TEXT NOT NULL,
  zh TEXT NOT NULL,
  PRIMARY KEY (entry_id, n)) WITHOUT ROWID;
CREATE TABLE example (entry_id TEXT NOT NULL, n INTEGER NOT NULL,
  en TEXT NOT NULL, zh TEXT NOT NULL,
  gap TEXT NOT NULL,
  PRIMARY KEY (entry_id, n)) WITHOUT ROWID;
CREATE TABLE deck (id TEXT PRIMARY KEY, title TEXT NOT NULL, rank INTEGER NOT NULL, note TEXT NOT NULL,
  shelf TEXT NOT NULL DEFAULT '');
CREATE TABLE deck_entry (deck_id TEXT NOT NULL, entry_id TEXT NOT NULL, PRIMARY KEY (deck_id, entry_id)) WITHOUT ROWID;
CREATE INDEX entry_order ON entry (rank);
"""

ITEMS_VIEW = """
CREATE TEMP VIEW item AS
SELECT e.id, e.kind, e.en, e.zh, e.ipa,
       COALESCE(x.en, e.en) AS use_en, COALESCE(x.zh, e.zh) AS use_zh, COALESCE(x.gap, e.en) AS gap,
       e.note, e.rank, 0 AS mine
  FROM content.entry e LEFT JOIN content.example x ON x.entry_id = e.id AND x.n = 0
 WHERE e.id NOT IN (SELECT entry_id FROM main.report)
UNION ALL
SELECT 'm:' || id, kind, en, zh, '', en, zh, gap, note, 0, 1
  FROM main.my_entry
"""

SETTINGS = "SELECT key, value FROM setting"
SET_SETTING = "INSERT OR REPLACE INTO setting VALUES (?, ?)"
DECKS = "SELECT id, title, note, shelf FROM content.deck ORDER BY rank"

ITEM = """
SELECT i.*, COALESCE(p.step, :new) AS step
  FROM item i LEFT JOIN progress p ON p.entry_id = i.id
 WHERE i.id = :id
"""
ADD_ITEM = """
INSERT OR IGNORE INTO my_entry (en, zh, gap, note, origin, created_at)
VALUES (?, ?, ?, ?, ?, ?)
"""
UNSEEN = """
SELECT i.*, :new AS step
  FROM item i LEFT JOIN progress p ON p.entry_id = i.id LEFT JOIN main.wanted w ON w.entry_id = i.id
 WHERE p.entry_id IS NULL
   AND (i.mine OR w.entry_id IS NOT NULL
        OR i.id IN (SELECT entry_id FROM content.deck_entry WHERE deck_id = :deck))
 ORDER BY i.mine DESC, w.at IS NULL, w.at, i.kind = 'word', i.rank, i.id
 LIMIT :n
"""
DECK_PROGRESS = """
SELECT COUNT(*) AS total, COUNT(p.entry_id) AS learned
  FROM content.deck_entry d
  JOIN item i ON i.id = d.entry_id
  LEFT JOIN progress p ON p.entry_id = i.id
 WHERE d.deck_id = :deck
"""
LEARNED_SINCE = "SELECT COUNT(*) FROM progress WHERE first_seen >= :at AND step != :known"
UNTESTED = """
SELECT i.*, p.step
  FROM item i JOIN progress p ON p.entry_id = i.id
 WHERE p.step NOT IN (:done, :study, :known)
 ORDER BY p.first_seen
"""
DUE = """
SELECT i.*, p.step, s.skill, s.card, s.due, s.lapses
  FROM skill s
  JOIN item i ON i.id = s.entry_id
  JOIN progress p ON p.entry_id = i.id
 WHERE s.skill = :skill AND (s.skill = 'recall_zh' AND p.step != :known OR p.step = :done) AND s.due < :before
"""
NEVER_SAID = """
SELECT i.*, p.step
  FROM item i JOIN progress p ON p.entry_id = i.id
 WHERE p.step = :done
   AND NOT EXISTS (SELECT 1 FROM skill s WHERE s.entry_id = i.id AND s.skill = 'say')
 ORDER BY p.first_seen
"""
TRANSLATABLE = """
SELECT * FROM (SELECT e.entry_id, e.en, e.zh, i.rank
                 FROM content.example e JOIN item i ON i.id = e.entry_id  -- a library sentence is its own example
               UNION ALL
               SELECT id, en, zh, rank FROM item WHERE mine AND kind != 'word')
 WHERE length(en) BETWEEN 12 AND 80 AND en NOT LIKE '%"%'  -- one plain sentence, not a dialogue
"""
TO_TRANSLATE = f"""
SELECT s.entry_id, s.en, s.zh
  FROM (SELECT * FROM ({TRANSLATABLE}) ORDER BY random()) s
  LEFT JOIN progress p ON p.entry_id = s.entry_id
  LEFT JOIN (SELECT entry_id, COUNT(*) AS n FROM review WHERE exercise = 'translate' GROUP BY entry_id) t
         ON t.entry_id = s.entry_id
 WHERE p.entry_id IS NOT NULL OR s.rank <= :most
 GROUP BY s.entry_id  -- one sentence of each, any of them
 ORDER BY COALESCE(t.n, 0), p.entry_id IS NULL, random()
 LIMIT :n
"""
TRANSLATIONS_OF = f"""
SELECT s.entry_id, s.en, s.zh FROM ({TRANSLATABLE}) s
 WHERE s.entry_id IN (SELECT value FROM json_each(?))
 GROUP BY s.entry_id  -- one sentence each
"""
MISSED_TRANSLATIONS = """
SELECT entry_id FROM review r
 WHERE exercise = 'translate' AND mistakes > 0 AND at < :before
   AND id = (SELECT MAX(id) FROM review  -- a try the model could not judge leaves it missed
              WHERE entry_id = r.entry_id AND exercise = 'translate' AND outcome = :answered)
 ORDER BY id DESC LIMIT :n
"""
KNOWN = """
SELECT i.*, p.step
  FROM item i JOIN progress p ON p.entry_id = i.id
 WHERE p.step = :known
 ORDER BY p.last_seen DESC
"""
BRING_BACK = "DELETE FROM progress WHERE entry_id = :id AND step = :known"  # unseen again; reviews and skills kept
WANT = "INSERT OR IGNORE INTO wanted (entry_id, at) VALUES (?, ?)"
WANTED = "SELECT 1 FROM wanted WHERE entry_id = ?"
WORD = """
SELECT i.*, COALESCE(p.step, :new) AS step
  FROM content.entry e JOIN item i ON i.id = e.id LEFT JOIN progress p ON p.entry_id = i.id
 WHERE e.kind = 'word' AND (lower(e.en) = :text OR instr('|' || lower(e.forms) || '|', '|' || :text || '|'))
 ORDER BY lower(e.en) != :text, e.rank
 LIMIT 1
"""
SET_STEP = """
INSERT INTO progress (entry_id, step, first_seen, last_seen)
VALUES (:id, :step, :at, :at)
    ON CONFLICT (entry_id) DO UPDATE
   SET step = excluded.step, last_seen = excluded.last_seen
"""
NEIGHBOURS = """
SELECT *
  FROM (SELECT * FROM item
         WHERE kind = :kind AND id != :id AND zh != :zh
         ORDER BY abs(rank - :rank)
         LIMIT :pool)
 ORDER BY random()
 LIMIT :n
"""
SENSES = "SELECT pos, zh FROM content.sense WHERE entry_id = ? ORDER BY n"
SENTENCES = "SELECT en, zh, gap FROM content.example WHERE entry_id = ? ORDER BY n"
PHRASE = """
SELECT i.id, CASE WHEN i.kind = 'word' THEN i.en ELSE i.use_en END AS en, COALESCE(e.forms, '') AS forms
  FROM progress p JOIN item i ON i.id = p.entry_id
  LEFT JOIN content.entry e ON e.id = i.id
"""
RECENT_PHRASES = PHRASE + "WHERE p.step != :known ORDER BY p.last_seen DESC LIMIT :n"
PHRASES_OF = PHRASE + "WHERE i.id IN (SELECT value FROM json_each(?))"

ADD_REVIEW = """
INSERT INTO review (at, entry_id, exercise, skill, grade, mistakes, hints, ms, answer, elapsed_days, outcome,
                    objection)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""
SKILL = "SELECT skill, card, due, lapses FROM skill WHERE entry_id = ? AND skill = ?"
SKILLS_OF = "SELECT skill, card, due, lapses FROM skill WHERE entry_id = ? ORDER BY skill"
SET_SKILL = """
INSERT INTO skill (entry_id, skill, card, due, lapses)
VALUES (?, ?, ?, ?, ?)
    ON CONFLICT (entry_id, skill) DO UPDATE
   SET card = excluded.card, due = excluded.due, lapses = excluded.lapses
"""
HISTORY = "SELECT at, grade FROM review WHERE entry_id = ? AND skill = ? ORDER BY id"
CONFUSED = """
INSERT INTO confusion VALUES (?, ?, 1, ?)
    ON CONFLICT DO UPDATE SET n = n + 1, last_at = excluded.last_at
"""
CONFUSIONS = """
SELECT i.*, c.n
  FROM confusion c JOIN item i ON i.id = c.other_id
 WHERE c.entry_id = ?
 ORDER BY c.n DESC
"""
REPORT = "INSERT OR IGNORE INTO report VALUES (?, ?)"

PACE = """
SELECT exercise, AVG(MIN(ms, 60000)) AS ms
  FROM review
 WHERE at > ?
 GROUP BY exercise
"""
PRACTICE_TIMES = "SELECT at FROM review"
# Only grades given at least a day after the last one say whether something was remembered.
SPACED_GRADES = "SELECT grade FROM review WHERE grade IS NOT NULL AND elapsed_days >= 1 AND at > ?"
MS_SPENT = "SELECT TOTAL(MIN(ms, 120000)) FROM review WHERE at > ?"
MEMORY = """
SELECT p.entry_id, p.step, s.card, s.due, s.lapses
  FROM progress p
  LEFT JOIN skill s ON s.entry_id = p.entry_id AND s.skill IN ('recall_zh', 'recall_en')
 WHERE p.step != :known
"""
FORGOTTEN = """
SELECT r.entry_id, i.en, i.zh, COUNT(*) AS misses,
       (SELECT o.en
          FROM confusion c JOIN item o ON o.id = c.other_id
         WHERE c.entry_id = r.entry_id
         ORDER BY c.n DESC
         LIMIT 1) AS mixed
  FROM review r JOIN item i ON i.id = r.entry_id
 WHERE r.grade = 'again' AND r.entry_id NOT IN (SELECT entry_id FROM progress WHERE step = :known)
 GROUP BY r.entry_id
 ORDER BY misses DESC, MAX(r.at) DESC
 LIMIT :n
"""
EXERCISE_STATS = """
SELECT exercise, COUNT(*) AS n, AVG(MIN(ms, 60000)) AS ms,
       COALESCE(AVG(CASE WHEN outcome = :answered THEN mistakes + hints = 0 END), 0) AS clean
  FROM review
 WHERE exercise != 'implied'
 GROUP BY exercise
 ORDER BY MIN(id)
"""

ADD_TURN = """
INSERT INTO turn (at, kind, heard, voice, asr_ms, reply, first_sound_ms)
VALUES (?, ?, ?, ?, ?, ?, ?)
"""
ADD_UNREMEMBERED = "INSERT INTO unremembered (turn_id) VALUES (?)"
UNREMEMBERED = """
SELECT id AS turn_id, at, heard AS text
  FROM unremembered JOIN turn ON turn.id = turn_id
 WHERE misheard = 0 AND at >= ?
 ORDER BY id DESC
 LIMIT ?
"""
REMEMBERED = "DELETE FROM unremembered WHERE turn_id = ?"
MISHEARD = "UPDATE turn SET misheard = 1 WHERE id = ?"
ADD_CORRECTION = "INSERT INTO correction (at, heard, corrected, vote) VALUES (?, ?, ?, ?)"
TURNS = "SELECT kind, misheard, COUNT(*) AS n FROM turn WHERE voice = 1 GROUP BY kind, misheard"
FIRST_SOUND = """
SELECT first_sound_ms
  FROM turn
 WHERE kind = 'chat' AND voice = 1 AND first_sound_ms IS NOT NULL
 ORDER BY first_sound_ms
"""
VOTES = "SELECT vote, COUNT(*) AS n FROM correction GROUP BY vote"
OVERRULED = """
SELECT exercise, COUNT(*) AS n, COUNT(objection) AS overruled, TOTAL(objection = 'misheard') AS misheard
  FROM review WHERE exercise IN ('say', 'translate') GROUP BY exercise ORDER BY exercise
"""
ADD_MODEL_CALL = """
INSERT INTO model_call (at, task, model, outcome, attempts, ms, first_ms, sent, received)
VALUES (:at, :task, :model, :outcome, :attempts, :ms, :first_ms, :sent, :received)
"""
MODEL_CALLS = "SELECT task, outcome, ms FROM model_call ORDER BY task, ms"
DONE_SINCE = """
SELECT 'translate' AS kind, COUNT(*) AS n FROM review WHERE exercise = 'translate' AND at >= :since
UNION ALL
SELECT 'chat', COUNT(*) FROM turn WHERE kind = 'chat' AND misheard = 0 AND at >= :since
"""
SPOKEN_SINCE = "SELECT heard FROM turn WHERE voice = 1 AND misheard = 0 AND at >= ?"
ADD_CORRECTION_TAG = "INSERT INTO correction_tag (correction_id, kind) VALUES (?, ?)"
ERROR_KINDS = """
SELECT t.kind, COUNT(*) AS n, MAX(c.at) AS last_at
  FROM correction c JOIN correction_tag t ON t.correction_id = c.id
 WHERE c.at >= ? AND c.vote = 'useful'  -- a misheard line or a needless fix is no mistake of the learner's
 GROUP BY t.kind ORDER BY n DESC, last_at DESC
"""
ADD_OBSERVATION = """
INSERT INTO observation (at, turn_id, slot, value, status, date, quote)
VALUES (:at, :turn_id, :slot, :value, :status, :date, :quote)
"""
OBSERVATIONS = "SELECT id, at, slot, value, status, date, quote, turn_id FROM observation ORDER BY id"
ADD_DECISION = """
INSERT INTO memory_decision (at, kind, observation_id, slot, value) VALUES (?, ?, ?, ?, ?)
"""
ADD_TOPIC = "INSERT INTO chat_topic (at, slot, value) VALUES (?, ?, ?)"
GENERAL_OPENINGS = "SELECT COUNT(*) FROM chat_topic WHERE slot = ''"
TOPICS = "SELECT slot, value FROM chat_topic ORDER BY id DESC LIMIT ?"
EARLIER_LINES = """
SELECT id AS turn_id, at, heard AS text
  FROM turn
 WHERE kind = 'chat' AND misheard = 0 AND at >= ?
   AND id NOT IN (SELECT turn_id FROM observation WHERE turn_id IS NOT NULL)
 ORDER BY id DESC
"""
DECISIONS = "SELECT kind, observation_id, slot, value FROM memory_decision ORDER BY id"

ARTICLE_FIELDS = """
SELECT a.id, a.title, a.lang, a.created_at, a.read_at, a.view,
       COUNT(p.n) AS paragraphs, COUNT(p.target) AS translated
  FROM article a LEFT JOIN paragraph p ON p.article_id = a.id
"""
ARTICLES = ARTICLE_FIELDS + "GROUP BY a.id ORDER BY COALESCE(a.read_at, a.created_at) DESC, a.id DESC"
ARTICLE = ARTICLE_FIELDS + "WHERE a.id = ? GROUP BY a.id"
ADD_ARTICLE = "INSERT INTO article (title, lang, created_at) VALUES (?, ?, ?)"
ADD_PARAGRAPH = "INSERT INTO paragraph (article_id, n, source) VALUES (?, ?, ?)"
PARAGRAPHS = "SELECT n, source, target, model FROM paragraph WHERE article_id = ? ORDER BY n"
SET_TARGET = "UPDATE paragraph SET target = ?, model = ? WHERE article_id = ? AND n = ?"
CLEAR_TARGETS = "UPDATE paragraph SET target = NULL, model = '' WHERE article_id = ?"
READ_ARTICLE = "UPDATE article SET read_at = ? WHERE id = ?"
RENAME_ARTICLE = "UPDATE article SET title = ? WHERE id = ?"
SET_VIEW = "UPDATE article SET view = ? WHERE id = ?"
DELETE_PARAGRAPHS = "DELETE FROM paragraph WHERE article_id = ?"
TERMS = "SELECT term, translation FROM article_term WHERE article_id = ? ORDER BY n, term"
ADD_TERM = "INSERT OR IGNORE INTO article_term (article_id, term, translation, n) VALUES (?, ?, ?, ?)"
DELETE_TERMS = "DELETE FROM article_term WHERE article_id = ?"
DELETE_ARTICLE = "DELETE FROM article WHERE id = ?"
