"""Every query the store runs, and the two schemas.
Values are always passed as ? parameters, never put into the text."""

# user.db: the learner's own, created on first start and never rebuilt.
USER_SCHEMA = """
CREATE TABLE IF NOT EXISTS setting (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS my_entry (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL DEFAULT 'sentence', en TEXT NOT NULL UNIQUE, zh TEXT NOT NULL,
  gap TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
  origin TEXT NOT NULL,                 -- mine | chat
  created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS progress (   -- one row per item the learner has started
  entry_id TEXT PRIMARY KEY, step TEXT NOT NULL,   -- the next learning exercise, or 'done'
  first_seen TEXT NOT NULL, last_seen TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS skill (      -- FSRS memory state; can be rebuilt from review
  entry_id TEXT NOT NULL, skill TEXT NOT NULL, card TEXT NOT NULL, due TEXT NOT NULL,
  lapses INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (entry_id, skill));
CREATE INDEX IF NOT EXISTS skill_due ON skill (due);
CREATE TABLE IF NOT EXISTS review (     -- every answer, append only
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, entry_id TEXT NOT NULL,
  exercise TEXT NOT NULL,               -- flash choose order fill say translate implied chat
  skill TEXT,                           -- set when this answer graded a skill
  grade TEXT,                           -- good | hard | again
  mistakes INTEGER NOT NULL DEFAULT 0, hints INTEGER NOT NULL DEFAULT 0, ms INTEGER NOT NULL DEFAULT 0,
  answer TEXT, elapsed_days REAL);       -- days since this skill was last graded
CREATE INDEX IF NOT EXISTS review_entry ON review (entry_id, skill);
CREATE TABLE IF NOT EXISTS confusion (  -- chose or wrote the other one instead
  entry_id TEXT NOT NULL, other_id TEXT NOT NULL, n INTEGER NOT NULL, last_at TEXT NOT NULL,
  PRIMARY KEY (entry_id, other_id));
CREATE TABLE IF NOT EXISTS report (entry_id TEXT PRIMARY KEY, at TEXT NOT NULL); -- learner says the card is wrong
CREATE TABLE IF NOT EXISTS turn (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, kind TEXT NOT NULL,   -- chat | drill | translate
  heard TEXT NOT NULL, reply TEXT NOT NULL DEFAULT '', voice INTEGER NOT NULL,
  asr_ms INTEGER, first_sound_ms INTEGER, misheard INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS correction (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, heard TEXT NOT NULL, corrected TEXT NOT NULL,
  vote TEXT NOT NULL);                  -- useful | misheard | unneeded
CREATE TABLE IF NOT EXISTS article (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL,
  lang TEXT NOT NULL,                   -- zh | en: the language pasted
  created_at TEXT NOT NULL, read_at TEXT,
  view TEXT NOT NULL DEFAULT 'both');   -- both | en | zh
CREATE TABLE IF NOT EXISTS paragraph (  -- the source as pasted is never changed; translating only sets target
  article_id INTEGER NOT NULL, n INTEGER NOT NULL,
  source TEXT NOT NULL,
  target TEXT,                          -- NULL: not translated yet
  model TEXT NOT NULL DEFAULT '',       -- the model that translated it
  PRIMARY KEY (article_id, n)) WITHOUT ROWID;
"""

# content.db: built from the dictionary by scripts/content/build.py, read only by the app.
CONTENT_SCHEMA = """
CREATE TABLE entry (
  id TEXT PRIMARY KEY,               -- stable: w:agree, s:i agree with you.
  kind TEXT NOT NULL,                -- word | sentence
  en TEXT NOT NULL,
  zh TEXT NOT NULL,                  -- the meaning on the card
  ipa TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '',
  forms TEXT NOT NULL DEFAULT '',    -- a word's inflections and other spellings, joined with |
  rank INTEGER NOT NULL DEFAULT 999999, -- how common: 1 is the most common word
  reviewed INTEGER NOT NULL DEFAULT 0); -- confirmed by a person
CREATE TABLE sense (entry_id TEXT NOT NULL, n INTEGER NOT NULL, pos TEXT NOT NULL,
  zh TEXT NOT NULL,                  -- its Chinese words, joined with a full-width semicolon
  PRIMARY KEY (entry_id, n)) WITHOUT ROWID;
-- Sentences that use an entry; n = 0 is the one practised with. A word with none is practised alone;
-- a sentence entry has itself here, with the part to fill in.
CREATE TABLE example (entry_id TEXT NOT NULL, n INTEGER NOT NULL,
  en TEXT NOT NULL, zh TEXT NOT NULL,
  gap TEXT NOT NULL,                 -- the exact part of en to fill in
  PRIMARY KEY (entry_id, n)) WITHOUT ROWID;
CREATE TABLE deck (id TEXT PRIMARY KEY, title TEXT NOT NULL, rank INTEGER NOT NULL, note TEXT NOT NULL,
  shelf TEXT NOT NULL DEFAULT '');   -- the group it is listed under: exams at home, exams abroad, everyday and special
CREATE TABLE deck_entry (deck_id TEXT NOT NULL, entry_id TEXT NOT NULL, PRIMARY KEY (deck_id, entry_id)) WITHOUT ROWID;
CREATE INDEX entry_order ON entry (rank);
"""

ITEMS_VIEW = """
CREATE TEMP VIEW item AS
SELECT e.id, e.kind, e.en, e.zh, e.ipa,
       COALESCE(x.en, e.en) AS use_en, COALESCE(x.zh, e.zh) AS use_zh, COALESCE(x.gap, e.en) AS gap,  -- else alone
       e.note, e.rank, 0 AS mine
  FROM content.entry e LEFT JOIN content.example x ON x.entry_id = e.id AND x.n = 0
 WHERE e.id NOT IN (SELECT entry_id FROM main.report)
UNION ALL
SELECT 'm:' || id, kind, en, zh, '', en, zh, gap, note, 0, 1
  FROM main.my_entry
"""

# settings and decks

SETTINGS = "SELECT key, value FROM setting"
SET_SETTING = "INSERT OR REPLACE INTO setting VALUES (?, ?)"
DECKS = "SELECT id, title, note, shelf FROM content.deck ORDER BY rank"

# items

ITEM = """
SELECT i.*, COALESCE(p.step, :new) AS step
  FROM item i LEFT JOIN progress p ON p.entry_id = i.id
 WHERE i.id = :id
"""
ADD_ITEM = """
INSERT OR IGNORE INTO my_entry (en, zh, gap, note, origin, created_at)
VALUES (?, ?, ?, ?, ?, ?)
"""
# The learner's own first, then the deck's sentences, then its words, the most common first.
UNSEEN = """
SELECT i.*, :new AS step
  FROM item i LEFT JOIN progress p ON p.entry_id = i.id
 WHERE p.entry_id IS NULL
   AND (i.mine OR i.id IN (SELECT entry_id FROM content.deck_entry WHERE deck_id = :deck))
 ORDER BY i.mine DESC, i.kind = 'word', i.rank, i.id
 LIMIT :n
"""
# How far through a deck: its items, and those of them started.
DECK_PROGRESS = """
SELECT COUNT(*) AS total, COUNT(p.entry_id) AS learned
  FROM content.deck_entry d
  JOIN item i ON i.id = d.entry_id
  LEFT JOIN progress p ON p.entry_id = i.id
 WHERE d.deck_id = :deck
"""
LEARNED_SINCE = "SELECT COUNT(*) FROM progress WHERE first_seen >= ?"
# Studied, with tests still to take.
UNTESTED = """
SELECT i.*, p.step
  FROM item i JOIN progress p ON p.entry_id = i.id
 WHERE p.step NOT IN (:done, :study)
 ORDER BY p.first_seen
"""
# Recognition is reviewed once an item is studied; writing and saying once its tests are done.
DUE = """
SELECT i.*, p.step, s.skill, s.card, s.due, s.lapses
  FROM skill s
  JOIN item i ON i.id = s.entry_id
  JOIN progress p ON p.entry_id = i.id
 WHERE s.skill = :skill AND (s.skill = 'recall_zh' OR p.step = :done) AND s.due < :before
"""
# Speaking is unlocked once an item can be written; until then it has no card.
NEVER_SAID = """
SELECT i.*, p.step
  FROM item i JOIN progress p ON p.entry_id = i.id
 WHERE p.step = :done
   AND NOT EXISTS (SELECT 1 FROM skill s WHERE s.entry_id = i.id AND s.skill = 'say')
 ORDER BY p.first_seen
"""
# Sentences to translate: from what was studied first, then those of words common enough; the least translated first.
TO_TRANSLATE = """
SELECT s.entry_id, s.en, s.zh
  FROM (SELECT e.entry_id, e.en, e.zh, i.rank
          FROM content.example e JOIN item i ON i.id = e.entry_id  -- a library sentence is its own example
        UNION ALL
        SELECT id, en, zh, rank FROM item WHERE mine AND kind != 'word') s
  LEFT JOIN progress p ON p.entry_id = s.entry_id
  LEFT JOIN (SELECT entry_id, COUNT(*) AS n FROM review WHERE exercise = 'translate' GROUP BY entry_id) t
         ON t.entry_id = s.entry_id
 WHERE (p.entry_id IS NOT NULL OR s.rank <= :most)
   AND length(s.en) BETWEEN 12 AND 80 AND s.en NOT LIKE '%"%'  -- one plain sentence, not a dialogue
 ORDER BY COALESCE(t.n, 0), p.entry_id IS NULL, random()
 LIMIT :n
"""
SET_STEP = """
INSERT INTO progress (entry_id, step, first_seen, last_seen)
VALUES (:id, :step, :at, :at)
    ON CONFLICT (entry_id) DO UPDATE
   SET step = excluded.step, last_seen = excluded.last_seen
"""
# Wrong options: same kind and about as common, at random among the closest.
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
# What to try to use in a chat: a word itself (in any of its forms), a sentence whole.
RECENT_PHRASES = """
SELECT i.id, CASE WHEN i.kind = 'word' THEN i.en ELSE i.use_en END AS en, COALESCE(e.forms, '') AS forms
  FROM progress p JOIN item i ON i.id = p.entry_id
  LEFT JOIN content.entry e ON e.id = i.id
 ORDER BY p.last_seen DESC
 LIMIT ?
"""

# answers and memory

ADD_REVIEW = """
INSERT INTO review (at, entry_id, exercise, skill, grade, mistakes, hints, ms, answer, elapsed_days)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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

# statistics

PACE = """
SELECT exercise, AVG(MIN(ms, 60000)) AS ms
  FROM review
 WHERE at > ?
 GROUP BY exercise
"""
PRACTICE_TIMES = "SELECT at FROM review"
# Grades given at least a day after the last one: these say whether something was remembered.
SPACED_GRADES = "SELECT grade FROM review WHERE grade IS NOT NULL AND elapsed_days >= 1 AND at > ?"
MS_SPENT = "SELECT TOTAL(MIN(ms, 120000)) FROM review WHERE at > ?"
MEMORY = """
SELECT p.entry_id, p.step, s.card, s.due, s.lapses
  FROM progress p
  LEFT JOIN skill s ON s.entry_id = p.entry_id AND s.skill IN ('recall_zh', 'recall_en')
"""
# Items most often got wrong on a first try of the day, with what they were most mixed up with.
FORGOTTEN = """
SELECT r.entry_id, i.en, i.zh, COUNT(*) AS misses,
       (SELECT o.en
          FROM confusion c JOIN item o ON o.id = c.other_id
         WHERE c.entry_id = r.entry_id
         ORDER BY c.n DESC
         LIMIT 1) AS mixed
  FROM review r JOIN item i ON i.id = r.entry_id
 WHERE r.grade = 'again'
 GROUP BY r.entry_id
 ORDER BY misses DESC, MAX(r.at) DESC
 LIMIT ?
"""
EXERCISE_STATS = """
SELECT exercise, COUNT(*) AS n, AVG(MIN(ms, 60000)) AS ms, AVG(mistakes + hints = 0) AS clean
  FROM review
 WHERE exercise != 'implied'
 GROUP BY exercise
 ORDER BY MIN(id)
"""

# speech and chat

ADD_TURN = """
INSERT INTO turn (at, kind, heard, voice, asr_ms, reply, first_sound_ms)
VALUES (?, ?, ?, ?, ?, ?, ?)
"""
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

# articles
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
DELETE_ARTICLE = "DELETE FROM article WHERE id = ?"
