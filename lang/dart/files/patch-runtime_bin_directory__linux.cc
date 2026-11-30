Use the large-file names from platform/largefile.h (series 0006).
FreeBSD-specific, not submitted upstream yet.
--- runtime/bin/directory_linux.cc.orig	2026-11-17 08:01:24 UTC
+++ runtime/bin/directory_linux.cc
@@ -22,6 +22,7 @@
 #include "bin/file.h"
 #include "bin/namespace.h"
 #include "bin/platform.h"
+#include "platform/largefile.h"
 #include "platform/memory_sanitizer.h"
 #include "platform/signal_blocker.h"
 
