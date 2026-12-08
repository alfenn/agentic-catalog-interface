FROM catalog-steward-ade/helixops_saas:1-arm64-166246b4aa7a
USER root
RUN --mount=type=bind,source=build,target=/tmp/task-build \
    set -eu; deletes=""; \
    while IFS= read -r p; do [ -n "$p" ] && deletes="$deletes --delete $p"; done < /tmp/task-build/delete.txt; \
    python /opt/ade/project.py rebuild --project helixops_saas --project-dir /workspace/project \
      --raw-database /opt/ade/raw/helixops_saas.duckdb --warehouse /workspace/warehouse.duckdb \
      --frozen-now "2025-07-01 00:00:00" --overlay /tmp/task-build/project $deletes \
      --record /opt/ade/build/task_build_record.json; \
    rm -rf /workspace/project/logs /workspace/project/target/partial_parse.msgpack; \
    chmod -R a+rX,go-w /workspace /opt/ade; chmod 0444 /workspace/warehouse.duckdb
COPY public/ /workspace/
RUN mkdir -p /workspace/project/catalog && printf '%s\n' '{"version": "2.0", "project": "helixops_saas", "assets": {}}' > /workspace/project/catalog/overrides.json \
    && chown agent:agent /workspace/project/catalog/overrides.json && chmod 0644 /workspace/project/catalog/overrides.json
USER root
RUN set -eu \
 && chown -R root:root /workspace \
 && find /workspace -type d -exec chmod 0555 {} + \
 && find /workspace -type f -exec chmod 0444 {} + \
 && chown root:agent /workspace \
 && chmod 1775 /workspace \
 && test -f /workspace/project/catalog/overrides.json \
 && chown agent:agent /workspace/project/catalog/overrides.json \
 && chmod 0644 /workspace/project/catalog/overrides.json \
 && umask 077 \
 && rm -rf /var/lib/catalog-steward/start && mkdir -p /var/lib/catalog-steward/start/files && cd /workspace && echo aW1wb3J0IGhhc2hsaWIsIG9zCmZyb20gcGF0aGxpYiBpbXBvcnQgUGF0aApmb3IgcGF0aCBpbiBzb3J0ZWQoUGF0aCgnLicpLnJnbG9iKCcqJykpOgogICAgbmFtZSA9IHBhdGguYXNfcG9zaXgoKQogICAgaWYgYW55KGMgaW4gbmFtZSBmb3IgYyBpbiAnXHJcbicpOgogICAgICAgIHJhaXNlIFZhbHVlRXJyb3IoJ3Vuc3VwcG9ydGVkIG5ld2xpbmUgaW4gd29ya3NwYWNlIHBhdGgnKQogICAgaWYgcGF0aC5pc19zeW1saW5rKCk6CiAgICAgICAgZGlnZXN0ID0gaGFzaGxpYi5zaGEyNTYoYidzeW1saW5rXDAnICsgb3MuZnNlbmNvZGUob3MucmVhZGxpbmsocGF0aCkpKS5oZXhkaWdlc3QoKQogICAgZWxpZiBwYXRoLmlzX2ZpbGUoKToKICAgICAgICB3aXRoIHBhdGgub3BlbigncmInKSBhcyBoYW5kbGU6CiAgICAgICAgICAgIGRpZ2VzdCA9IGhhc2hsaWIuZmlsZV9kaWdlc3QoaGFuZGxlLCAnc2hhMjU2JykuaGV4ZGlnZXN0KCkKICAgIGVsc2U6CiAgICAgICAgY29udGludWUKICAgIHByaW50KGYne2RpZ2VzdH0gIC4ve25hbWV9JykK | base64 -d | python -I - > /var/lib/catalog-steward/start/workspace.sha256 && find . -printf '%y %m %U %s %p\n' | LC_ALL=C sort -k5 > /var/lib/catalog-steward/start/workspace.stat && tar -C /workspace --exclude=./warehouse.duckdb --exclude=./project/target --exclude=./project/logs -cf - . | tar -C /var/lib/catalog-steward/start/files --no-same-owner --no-same-permissions -xf - && if [ -f project/target/manifest.json ] && [ ! -L project/target/manifest.json ]; then install -D -m 0600 project/target/manifest.json /var/lib/catalog-steward/start/files/project/target/manifest.json; fi && chmod -R u+rwX,go-rwx /var/lib/catalog-steward/start \
 && if [ -f /opt/ade/project.py ]; then python -c 'import sys; sys.path.insert(0, "/opt/ade"); from project import warehouse_content_digest; from pathlib import Path; print(warehouse_content_digest(Path("/workspace/warehouse.duckdb")))' > /var/lib/catalog-steward/start/warehouse.content.sha256; fi
WORKDIR /workspace
USER agent
