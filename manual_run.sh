#!/bin/bash
cd /mnt/storage/projects/morning_aggregator
docker compose up -d --force-recreate
docker exec morning_aggregator python3 -u main.py
