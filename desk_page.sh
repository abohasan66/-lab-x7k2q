#!/usr/bin/env bash
# يجلب آخر صفحتين لفريق التداول من فرع trading-desk. إن تعذّر الجلب تبقى الصفحات السابقة ويكتمل نشر الموقع.
set -u
mkdir -p site
tmp=$(mktemp)
git fetch -q --depth 1 origin trading-desk || { echo "trading team pages skipped"; exit 0; }
for pair in site:desk summary:summary trade:trade; do
  if git show "FETCH_HEAD:desk/reports/${pair%%:*}.html" > "$tmp" && [ -s "$tmp" ]; then
    cp "$tmp" "site/${pair##*:}.html"
  else
    echo "${pair##*:}.html skipped"
  fi
done
