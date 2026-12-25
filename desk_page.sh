#!/usr/bin/env bash
# يجلب آخر صفحة لفريق التداول من فرع trading-desk. إن تعذّر الجلب تبقى الصفحة السابقة ويكتمل نشر الموقع.
set -u
mkdir -p site
if git fetch -q --depth 1 origin trading-desk && git show FETCH_HEAD:desk/reports/site.html > /tmp/desk.html && [ -s /tmp/desk.html ]; then
  cp /tmp/desk.html site/desk.html
else
  echo "trading team page skipped"
fi
