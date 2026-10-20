#!/usr/bin/env sh
set -eu
stamp=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p backups
chmod 700 backups
docker compose exec -T db pg_dump -U agro -d agro -Fc > "backups/agro-$stamp.dump"
docker compose exec -T api tar -C /data -czf - . > "backups/files-$stamp.tar.gz"
chmod 600 "backups/agro-$stamp.dump" "backups/files-$stamp.tar.gz"
echo "Backup saved: $stamp. Copy to encrypted off-host storage and test restoration."
