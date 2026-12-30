import sqlite3, tempfile, os
from tsqlrel.executor import ExecResult, execute_sql, has_order_by, results_match, result_signature


def _db():
    d = tempfile.mkdtemp(); p = os.path.join(d, "t.sqlite")
    c = sqlite3.connect(p); c.execute("CREATE TABLE t (a INTEGER, b TEXT)")
    c.executemany("INSERT INTO t VALUES (?,?)", [(1, "x"), (2, "y"), (3, "z")]); c.commit(); c.close()
    return p


def test_read_only_and_forbidden():
    p = _db()
    for bad in ["INSERT INTO t VALUES (9,'q')", "DROP TABLE t", "SELECT 1; DROP TABLE t", "PRAGMA table_info(t)"]:
        assert not execute_sql(p, bad).ok
    assert execute_sql(p, "SELECT COUNT(*) FROM t").rows == [(3,)]


def test_error_types():
    p = _db()
    assert execute_sql(p, "SELECT zzz FROM t").error_type == "schema"
    assert execute_sql(p, "SELECT * FORM t").error_type == "syntax"
    assert execute_sql(p, "SELEC").error_type == "syntax"
    assert execute_sql(p, "").error_type == "syntax"


def test_timeout():
    p = _db()
    r = execute_sql(p, "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c) SELECT COUNT(*) FROM c", timeout_s=0.5)
    assert not r.ok and r.error_type == "timeout" and r.seconds < 5


def test_match_semantics():
    p = _db()
    g = execute_sql(p, "SELECT a FROM t ORDER BY a"); same = execute_sql(p, "SELECT a FROM t ORDER BY a")
    rev = execute_sql(p, "SELECT a FROM t ORDER BY a DESC")
    assert results_match(same, g, "SELECT a FROM t ORDER BY a")
    assert not results_match(rev, g, "SELECT a FROM t ORDER BY a")            # order matters with ORDER BY
    assert results_match(rev, execute_sql(p, "SELECT a FROM t"), "SELECT a FROM t")   # ignored otherwise
    assert results_match(execute_sql(p, "SELECT b, a FROM t"), execute_sql(p, "SELECT a, b FROM t"), "SELECT a, b FROM t")
    assert not results_match(execute_sql(p, "SELECT a FROM t WHERE a>1"), execute_sql(p, "SELECT a FROM t"), "SELECT a FROM t")
    assert result_signature(execute_sql(p, "SELECT zzz FROM t")) is None


def test_only_outer_order_by_controls_row_order():
    p = _db()
    for sql in [
        "SELECT a, 'it''s (order by)' AS note FROM t",
        'SELECT a AS "order by" FROM t',
        "SELECT a FROM t -- order by a",
        "SELECT a FROM t /* order by a */",
        "SELECT a FROM (SELECT a FROM t ORDER BY a)",
        "SELECT a, row_number() OVER (ORDER BY a) FROM t",
    ]:
        gold = execute_sql(p, sql)
        assert gold.ok, sql
        reversed_rows = ExecResult(True, gold.rows[::-1], "none")
        assert results_match(reversed_rows, gold, sql), sql

    sql = "SELECT a FROM (SELECT a FROM t ORDER BY a) OrDeR /* sort */ BY a DESC"
    gold = execute_sql(p, sql)
    assert gold.ok and has_order_by(sql)
    assert not results_match(ExecResult(True, gold.rows[::-1], "none"), gold, sql)


def test_result_types():
    p = _db()
    for sql, literal in [("SELECT 1", "'1'"), ("SELECT X'AB'", "'ab'")]:
        gold = execute_sql(p, sql)
        text = execute_sql(p, f"SELECT {literal}")
        assert gold.ok and text.ok
        assert not results_match(text, gold, sql)
        assert result_signature(text) != result_signature(gold)
