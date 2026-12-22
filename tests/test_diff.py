from redpen.diff import parse_diff

DIFF = """\
diff --git a/app.py b/app.py
index 111..222 100644
--- a/app.py
+++ b/app.py
@@ -1,4 +1,5 @@
 import os
-x = 1
+x = 2
+y = 3
 print(x)
@@ -10,2 +11,2 @@ def f():
     return 1
-    pass
+    raise
diff --git a/old.txt b/old.txt
deleted file mode 100644
--- a/old.txt
+++ /dev/null
@@ -1 +0,0 @@
-bye
"""


def test_parses_files_and_lines():
    app, old = parse_diff(DIFF)
    assert app.path == "app.py"
    assert app.added == {2, 3, 12}
    assert app.commentable == {1, 2, 3, 4, 11, 12}
    assert old.deleted and not old.added


def test_empty_diff():
    assert parse_diff("") == []
