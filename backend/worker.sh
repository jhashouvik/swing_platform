#!/bin/sh
# Scheduled jobs for both docker compose and Railway. Set JOB_LOG=/proc/1/fd/1 to see them in the service log.
ln -sf /usr/share/zoneinfo/Asia/Kolkata /etc/localtime
printenv > /etc/environment

log() { echo "${JOB_LOG:-/var/log/$1.log}"; }
job() { echo "$1 cd /app && /usr/local/bin/python -m $2 >> $(log "$3") 2>&1"; }

{
  job '0,15,30 9 * * 1-5' app.monitor monitor
  job '15,30,45 15 * * 1-5' app.monitor monitor
  job '15 16 * * 1-5' app.daily_job scan
  job '0 8 * * *' app.intelligence.daily_briefing briefing
  job '0 8 * * 6' app.learning.retrain learn
} | crontab -

echo "Scheduled jobs:"; crontab -l
exec cron -f
