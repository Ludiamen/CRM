#!/bin/bash
cd /home/gpgr/Документы/CRM
echo running > crm-work/slice016/full.status
docker compose -p crm -f deploy/docker-compose.yml --profile test run --rm -T test tests -q > crm-work/slice016/full.log 2>&1
code=$?
echo "$code" > crm-work/slice016/full.exit
echo done > crm-work/slice016/full.status
exit "$code"
