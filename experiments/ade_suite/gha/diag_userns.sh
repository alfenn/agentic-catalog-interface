#!/usr/bin/env bash
pkg=$(uv run --locked --group harbor python -I -c 'from catalog_steward.harbor import codex; print(codex.CODEX_PACKAGE_DIR)')
img=catalog-steward-ade/airbnb:1-arm64-02b5032b2f07
docker info --format '{{.SecurityOptions}} {{.ServerVersion}} {{.CgroupVersion}}'; uname -r
sysctl kernel.apparmor_restrict_unprivileged_userns kernel.unprivileged_userns_clone user.max_user_namespaces 2>&1
cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>&1
t='cd /workspace; export HOME=/home/agent CODEX_HOME=/home/agent/.cc; mkdir -p $CODEX_HOME; unshare -U true; echo unshare=$?; /opt/codex/bin/codex sandbox -- /bin/bash -c "echo SANDBOX_OK" 2>&1 | head -3'
for opts in "" "--security-opt apparmor=unconfined" "--security-opt seccomp=unconfined" "--security-opt apparmor=unconfined --security-opt seccomp=unconfined"; do
  echo "=== opts: [$opts]"
  docker run --rm --user agent $opts --entrypoint sh -v "$pkg:/opt/codex:ro" $img -c "$t"
done
echo "=== root, default"
docker run --rm --entrypoint sh $img -c 'unshare -U true; echo unshare_root=$?'
echo "=== host unshare"; unshare -U true; echo host=$?
aa-status 2>&1 | head -3; sudo dmesg 2>/dev/null | grep -i "apparmor.*userns\|DENIED" | tail -5
