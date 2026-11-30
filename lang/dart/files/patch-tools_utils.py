Let tools/test.py run on FreeBSD (series 0023).
FreeBSD-specific, not submitted upstream yet.
--- tools/utils.py.orig	2026-11-17 08:01:24 UTC
+++ tools/utils.py
@@ -1007,7 +1007,7 @@ def FileDescriptorLimitIncreaser():
     if osname == 'macos':
         return IncreasedNumberOfFileDescriptors(nofiles=10000)
 
-    assert osname in ('linux', 'win32')
+    assert osname in ('linux', 'freebsd', 'win32')
     # We don't have support for MacOS yet.
     return NooptContextManager()
 
